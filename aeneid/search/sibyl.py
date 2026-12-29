"""Search GEO and the run archives for studies, without missing ones that spell things differently.
 
A search is a set of criteria from settings (search:), one per category: cell line, assay,
keyword, organism, published date, or any category added under search_categories.
    - A category with net: true gets its own wide net: every GEO series that mentions any name
      of any of its values, with only the exact filters added. Spellings are matched later,
      on your computer, where they can be forgiven.
    - A category with net: false is an exact NCBI filter (organism, date) added to every net.
Only GEO's short summaries are downloaded (title, summary, sample titles), 500 at a time.

The run search finds the studies GEO dosen't have. ENA holds every run from the three archives, so 
two queries per search cover ArrayExpress, GEA, and studies with no write up:
    - Runs labelled with assay
    - Runs labelled OTHER whoes experiment title names the assay
Each run is given its study (GSE or E-MTAB from study_alias, else E-GEAD from GEAs run list,
else its archive study) and the studeis are merged with GEO's by study number
Every anser is saved, so searches can be run again without downloading again
"""

import calendar
import csv
import datetime
import hashlib
import json
import logging
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .. import __version__
from ..sources import ena, gea
from ..sources.net import EUTILS_URL, download_text
from ..studies import (
    ARRAYEXPRESS,
    DBGAP_PREFIX,
    GEO,
    STUDY_IN_NAME,
    STUDY_PATTERNS,
    kind_of,
    link_for,
)
from ..workbook.extract import SINGLE_CELL_SOURCE
from .names import MISSPELLING, CellosaurusUnavailable, get_names, normalize

log= logging.getLogger(__name__)

# ----------      Constants   -----------

ESEARCH_URL = EUTILS_URL + "esearch.fcgi"
ESUMMARY_URL = EUTILS_URL + "esummary.fcgi"

# Summaries asked for per request
BATCH = 500

# Every net only looks at GEO series (GSE), not samples or platforms
SERIES_ONLY = "gse[ETYP]"

FILTERS_ONLY = "filters"

# Where a search saves GEO's, ENA's, and GEA's answers and Cellosaurus names. Used to run without redownloading
SEARCH_CACHE = "search_cache"

#Where a search writes its table and lists, unless otherwise
SEARCH_RESULTS = "search_results"

# How sure a study is: sure ones can be pulled straight away, check ones need verfied
# Controlled-access studies are listed in the table but never in the lists
SURE, CHECK, CONTROLLED = "sure", "check", "controlled access"

# What can sit between the parts of a name: 'THP-1', 'THP 1', 'THP_1', 'THP.1', 'THP1'
SEPARATOR = r"[\s_.\-/]*"

# The cat whose values are library strategies. It casts the run search
RUN_NET = "assay"

# The filters the run search can use: NCBI field -> ENA field
RUN_FILTERS = {"ORGN": "scientific_name", "PDAT": "first_public"}

# What the run search asks ENA for: enough to name each run's study and match names on its text
RUN_SEARCH_FIELDS = ("run_accession", "secondary_study_accession", "study_alias", "study_title",
                    "sample_accession", "sample_title", "experiment_title", "cell_line", "cell_type",
                    "library_strategy", "library_source", "scientific_name", "first_public")

# The run text that names are matched on
RUN_TEXT_FIELDS = ("cell_line", "cell_type", "sample_title", "experiment_title", "study_title")
 
# Which search found a study, as the results table says it
FOUND_GEO, FOUND_LABEL, FOUND_OTHER = "GEO", "runs labelled", "runs labelled OTHER"

# ----------      Classes     -----------

class TooManyStudies(Exception):
    """A net is bigger than search_limit. caller asks first"""
    def __init__(self, category, count, limit):
        super().__init__(f"The {category} net has {count} studies, more than search_limit ({limit})")
        self.count= count

class TooManyRuns(Exception):
    """A run search matches more runs than run_search_limit. caller asks first"""
    def __init__(self, label, count, limit):
        super().__init__(f"The run serach for {label} matches {count} runs, more than run_search_limit ({limit})")
        self.count= count

class SearchStopped(RuntimeError):
    """A question was answered no. The message says what to change"""

@dataclass
class Search:
    """What one search found and the files it wrote"""
    results: list
    pulled: set
    table: Path
    sure_list: Path
    check_list: Path
    record_file: Path

    def new(self, confidence):
        """The results with this confidence that have no tsv yet"""
        return [result for result in self.results if result.confidence == confidence and result.study not in self.pulled]
    
    def summary(self):
        """The search as plain data (text, numbers, lists, True or False), ready to send to the pages as JSON.
        Example: search(...).summary()["counts"]
                -> {"studies": 96, "sure": 71, "check": 25, "controlled": 0, "pulled": 44, "runs": 1284}
        """
        rows= [result_row(result, self.pulled) for result in self.results]
        counts= {"studies": len(rows), "sure": len(self.new(SURE)), "check": len(self.new(CHECK)),
                "controlled": sum(1 for row in rows if row["confidence"]== CONTROLLED),
                "pulled": sum(1 for row in rows if row["pulled"]), "runs": sum(row["runs"] for row in rows)}
        files= {"table": str(self.table), "sure_list": str(self.sure_list), "check_list": str(self.check_list),
                "record": str(self.record_file)}

        return {"counts": counts, "files": files, "rows": rows}

@dataclass
class Criterion:
    """One cat of a search, with every name its values go by"""
    category: str
    values: list
    names: dict= field(default_factory= dict)
    net: bool= True
    ncbi_field: str= ""

@dataclass
class RunHits:
    """What the run search found for one study"""
    runs: set= field(default_factory= set)
    samples: set= field(default_factory= set)
    text: set= field(default_factory= set)               # its runs' cell line, sample and experiment titles
    strategies: set= field(default_factory= set)         # library strategies of the runs labelled with the assay
    archive_studies: set= field(default_factory= set)
    controlled: str= ""                                  # dbGaP study (phs000159), if it's one

@dataclass
class Candidate:
    """One study a search found, from GEO's summary or from its runs"""
    study: str
    source: str= ""
    title: str= ""
    summary: str= ""
    sample_titles: list= field(default_factory= list)
    samples: int= 0
    organism: str= ""
    date: str= ""
    nets: list= field(default_factory= list)
    found_by: list= field(default_factory= list)
    hits: RunHits= None
    confidence: str= ""
    reasons: list= field(default_factory= list)
    matched: dict= field(default_factory= dict)

# ----------  Main Functions  -----------

def search(plan, settings, out_dir, ask, refresh = False, offline = False, cache_dir= SEARCH_CACHE):
    """Search GEO and run archives, sort what they find into sure and check, and write the table,
    the two lists, and the record into out_dir. ask(question) answers the questions on the way with
    True or False; a False stops the search with SearchStopped.

    Example: search({"cell_line": ["THP-1"], "assay": ["ATAC-seq"]}, settings, "search_results", ask).table
             -> search_results/search_thp1_atacseq.tsv
    """
    criteria= criteria_or_ask(plan, settings, cache_dir, offline, ask)

    if not criteria:
        raise ValueError("Nothing to search for. Fill in serach in settings or give a category and values")

    log.info("Searching GEO for:")

    for criterion in criteria:
        kind= "net" if criterion.net else f"filter on [{criterion.ncbi_field}]"
        log.info(f"  {criterion.category}: {' or '.join(criterion.values)} ({len(criterion.names)} names, {kind})")

    # Each database asked and what it answered, for search_<name>_record.txt
    record = []
    candidates= candidates_or_ask(criteria, settings, cache_dir, refresh, record, ask)
    run_studies= runs_or_ask(criteria, settings, cache_dir, refresh, record, ask)
    results= sort_candidates(merge_runs(candidates, run_studies, criteria), criteria)
    pulled= already_pulled(settings["tsv_dir"])
    name= search_name(criteria)
    table, sure_list, check_list= write_results(results, out_dir, name, pulled)
    record_file= write_record(out_dir, name, criteria, record, results, pulled)

    return Search(results, pulled, table, sure_list, check_list, record_file)

def make_criteria(search, settings, cache_dir, offline= False):
    """One Criterion for each category in search that has values"""
    criteria= []

    for category, values in search.items():
        if category not in settings["search_categories"]:
            raise ValueError(f"'{category}' isn't a search category; add it under search_categories in settings")

        how= settings["search_categories"][category]

        # Left empty: use the setting it defaults from (assay -> assays), if it has one
        if not values and how.get("default_from"):
            values= settings.get(how["default_from"])

        values= [values] if isinstance(values, (str, int)) else list(values or [])

        if not values:
            continue

        if not how.get("net", True) and not how.get("ncbi_field"):
            raise ValueError(f"search_categories: {category} has net: false, so ncbi_field is needed (like ORGN)")

        criterion= Criterion(category, [str(value) for value in values], net= bool(how.get("net", True)), ncbi_field= how.get("ncbi_field", ""))

        for value in criterion.values:
            for name, kind in get_names(category, value, cache_dir, settings, offline).names.items():
                criterion.names.setdefault(name, kind)

        criteria.append(criterion)

    return criteria

def find_candidates(criteria, cache_dir, limit, refresh= False, record= None):
    """{GSE: Candidate} for every study any net finds. Saved answers are used unless refresh. Raises TooManyStudies if a net is bigger than limit"""
    filters= [criterion for criterion in criteria if not criterion.net]
    nets= [(criterion.category, net_query(criterion, filters)) for criterion in criteria if criterion.net]

    # No category casts a net: one search with just the filters
    if not nets:
        nets= [(FILTERS_ONLY, net_query(None, filters))]

    candidates= {}

    for category, query in nets:
        saved= cached_search(query, cache_dir, category, limit, refresh)
        log.info(f"Net by {category}: {len(saved['docsums'])} studies")
        note(record, "GEO DataSets (NCBI E-utilities, db=gds)", f"net by {category}", query,
             f"{len(saved['docsums'])} series", saved["date"])

        for docsum in saved["docsums"]:
            found= to_candidate(docsum)

            if not found.study.startswith("GSE"):
                continue

            # A study more than one net found is kept once, with every net listed
            candidate= candidates.setdefault(found.study, found)
            candidate.nets.append(category)

    for candidate in candidates.values():
        candidate.found_by.append(FOUND_GEO)

    return candidates

def find_run_studies(criteria, settings, cache_dir, limit, refresh= False, record= None):
    """{study: Candidate} for every study the run search finds, named by its best write-up. Single-cell runs
    are left out unless single_cell is on. Raises Toomanyruns if a query matches more runs than limit"""
    queries= run_queries(criteria)

    if not queries:
        return {}
    
    assay= next(criterion for criterion in criteria if criterion.category == RUN_NET)
    gea_map= gea_runs(assay.values, cache_dir, refresh, record)
    studies= {}

    for found_by, query in queries:
        label= f"{found_by} {' or '.join(assay.values)}" if found_by== FOUND_LABEL else found_by
        saved= cached_runs(query, cache_dir, label, limit, refresh)
        single_cell= 0

        for run in saved["runs"]:
            if SINGLE_CELL_SOURCE in run["library_source"].upper() and not settings["single_cell"]:
                single_cell += 1
                continue
            
            study= write_up(run, gea_map)

            if study:
                add_run(studies, study, run, found_by)

        
        kept= len(saved["runs"]) - single_cell
        log.info(f"Run search, {label}: {kept} runs" + (f" ({single_cell} single-cell runs left out)" if single_cell else ""))
        note(record, "ENA Portal API (result=read_run)", label, query,
            f"{len(saved['runs'])} runs; {single_cell} single-cell runs left out", saved["date"])

    return studies

def merge_runs(candidates, run_studies, criteria):
    """GEO's candidates with the run search's studies added, by study number. A study the run search
    found passes the assay net, and any other net with a name in its runs' text"""
    nets= [criterion for criterion in criteria if criterion.net]

    for study, found in run_studies.items():
        candidate= candidates.setdefault(study, found)

        if candidate is not found:
            candidate.hits= found.hits
            candidate.found_by.extend(found.found_by)

        text= " ".join(sorted(candidate.hits.text))
 
        for criterion in nets:
            if criterion.category not in candidate.nets and (criterion.category== RUN_NET or names_in(text, criterion.names)):
                candidate.nets.append(criterion.category)

    return candidates

def net_query(criterion, filters):
    """'("THP-1" OR "THP1") AND gse[ETYP] AND ("Homo sapiens"[ORGN])'. criterion None: filters only"""
    parts= [any_of(criterion.names)] if criterion else []
    parts.append(SERIES_ONLY)
    parts.extend(filter_query(each) for each in filters)
    return " AND ".join(parts)
 
def run_queries(criteria):
    """[(found_by, query)] for the run search: runs labelled with the assay, and runs labelled OTHER that
    name it in their experiment title. [] when there's no assay, or a filter ENA has no field for"""
    assay= next((criterion for criterion in criteria if criterion.category== RUN_NET), None)

    if assay is None:
        log.info("No run search: it's cast by the assay, and the search has none")
        return []

    filters= [criterion for criterion in criteria if not criterion.net]

    for criterion in filters:
        if criterion.ncbi_field not in RUN_FILTERS:
            log.warning(f"No run search: ENA has no field for {criterion.category} ([{criterion.ncbi_field}]), "
                        f"so studies outside GEO aren't searched")
            return []

    added= "".join(" AND " + run_filter(criterion) for criterion in filters)
    labelled= " OR ".join(f'library_strategy="{value}"' for value in assay.values)
    named= " OR ".join(dict.fromkeys(title_has(name) for name in assay.names))

    return [(FOUND_LABEL, f"({labelled}){added}"),
            (FOUND_OTHER, f'library_strategy="OTHER" AND ({named}){added}')]

def sort_candidates(candidates, criteria):
    """The studies that every net found, sure first, then check, then controlled access, each sorted by study number.
    A study is check, with the reason, when for one of the categories:
        - no name is in its title, summary, sample titles or run text (GEO found it in text not downloaded)
        - the only names found are misspellings
        - it's only in the run search for runs labelled OTHER
    A study some net didn't find is left out: GEO looked for every name and it wasn't there"""
    nets= [criterion for criterion in criteria if criterion.net]
    sure, check, controlled= [], [], []

    for candidate in candidates.values():
        if any(criterion.category not in candidate.nets for criterion in nets):
            continue

        run_text= sorted(candidate.hits.text) if candidate.hits else []
        text= " ".join([candidate.title, candidate.summary] + candidate.sample_titles + run_text)

        for criterion in nets:
            found= names_in(text, criterion.names)
            labels= []

            if criterion.category== RUN_NET and candidate.hits:
                labels= [f"labelled {strategy}" for strategy in sorted(candidate.hits.strategies)]

            candidate.matched[criterion.category]= found + labels

            # The archive's own label is enough for the assay
            if labels:
                continue

            if criterion.category== RUN_NET and candidate.found_by== [FOUND_OTHER]:
                candidate.reasons.append(f"{criterion.category}: only runs labelled OTHER, named in the experiment title")
            elif not found:
                candidate.reasons.append(f"{criterion.category}: GEO found a name in text outside the summary")
            elif all(criterion.names[name]== MISSPELLING for name in found):
                candidate.reasons.append(f"{criterion.category}: only a misspelling ({', '.join(found)})")

        if candidate.hits and candidate.hits.controlled:
            candidate.confidence= CONTROLLED
            candidate.reasons.append(f"dbGaP {candidate.hits.controlled}: reads need an approved application")
            controlled.append(candidate)
        else:
            candidate.confidence= CHECK if candidate.reasons else SURE
            (check if candidate.reasons else sure).append(candidate)

    return sorted(sure, key= study_order) + sorted(check, key= study_order) + sorted(controlled, key= study_order)

def write_results(results, out_dir, name, pulled= ()):
    """search_<name>.tsv with every study, and search_<name>_sure.txt and _check.txt with the studies
    not pulled yet, one per line, for aeneid build --study-file. Returns the three paths"""
    out_dir= Path(out_dir)
    out_dir.mkdir(parents= True, exist_ok= True)
    table= out_dir / f"search_{name}.tsv"
    categories= list(dict.fromkeys(category for result in results for category in result.matched))

    with table.open("w", newline= "", encoding= "utf-8") as file:
        writer= csv.writer(file, delimiter= "\t")
        writer.writerow(["Study", "Source", "Confidence", "Reasons", "Pulled", "Title", "Organism", "Samples",
                         "Runs", "Published", "Archive study", "Found by"]
                        + [f"Found ({category})" for category in categories])

        for result in results:
            hits= result.hits or RunHits()
            writer.writerow([result.study, result.source, result.confidence, "; ".join(result.reasons),
                             "yes" if result.study in pulled else "", result.title, result.organism,
                             result.samples or len(hits.samples), len(hits.runs) or "", result.date,
                             ", ".join(sorted(hits.archive_studies)), "; ".join(result.found_by)]
                            + [", ".join(result.matched.get(category, [])) for category in categories])

    lists= []

    for confidence in (SURE, CHECK):
        path= out_dir / f"search_{name}_{confidence}.txt"
        studies= [result.study for result in results if result.confidence== confidence and result.study not in pulled]
        path.write_text("".join(f"{study}\n" for study in studies), encoding= "utf-8")
        lists.append(path)

    return [table] + lists

def result_row(result, pulled= ()):
    """One study of the results as plain data: what a row of search_<name>.tsv says, with lists kept as lists.

    Example: result_row(candidate)["runs"] -> 12
    """
    hits= result.hits or RunHits()

    return {"study": result.study, "link": link_for(result.study), "source": result.source, "confidence": result.confidence,
            "reasons": list(result.reasons), "pulled": result.study in pulled, "title": result.title,
            "organism": result.organism, "samples": result.samples or len(hits.samples), "runs": len(hits.runs),
            "published": result.date, "archive_studies": sorted(hits.archive_studies),
            "found_by": list(result.found_by), "found": {category: list(names) for category, names in result.matched.items()}}

def write_record(out_dir, name, criteria, record, results, pulled= ()):
    """search_<name>_record.txt: when the search ran, what each database was asked, and what came
    back, for a methods section. Returns its path"""
    path= Path(out_dir) / f"search_{name}_record.txt"
    lines= [f"aeneid {__version__} search, run {datetime.datetime.now():%Y-%m-%d %H:%M}", "", "Searched for:"]

    for criterion in criteria:
        how= "net" if criterion.net else f"filter on [{criterion.ncbi_field}]"
        lines.append(f"  {criterion.category} ({how}): {' or '.join(criterion.values)}")

        if criterion.net:
            lines.append(f"    names matched: {', '.join(criterion.names)}")

    lines+= ["", "Asked:"]

    for entry in record:
        lines.append(f"  {entry['database']}, {entry['what']} (answer from {entry['date']})")
        lines.append(f"    query: {entry['query']}")
        lines.append(f"    found: {entry['found']}")

    counts= {confidence: sum(1 for result in results if result.confidence== confidence) for confidence in (SURE, CHECK, CONTROLLED)}
    sources= {}

    for result in results:
        sources[result.source]= sources.get(result.source, 0) + 1

    lines+= ["", "Result:",
             (f"  {len(results)} studies match: {counts[SURE]} sure, {counts[CHECK]} to check, "
             f"{counts[CONTROLLED]} controlled access (left out)"),
             "  by source: " + ", ".join(f"{source} {count}" for source, count in sources.items()),
             f"  {sum(1 for result in results if result.study in pulled)} were already pulled"]

    path.write_text("\n".join(lines) + "\n", encoding= "utf-8")
    
    return path
    
def search_name(criteria):
    """A short name for a search, from its values: 'thp1_atacseq_homosapiens'"""
    return "_".join(normalize(value) for criterion in criteria for value in criterion.values)[:60] or "all"


# ---------- Helper Functions -----------

def criteria_or_ask(plan, settings, cache_dir, offline, ask):
    """The search's criteria. If Cellosaurus can't be reached, ask whether to go on without it"""
    try:
        return make_criteria(plan, settings, cache_dir, offline)
    except CellosaurusUnavailable as error:
        fallback= "its answer saved earlier" if error.cached else "only synonyms from settings and spelling variants"
        log.warning(str(error))

        if not ask(f"Go on with {fallback}?"):
            raise SearchStopped("Stopped. Try again later, or search offline")

        return make_criteria(plan, settings, cache_dir, offline= True)

def candidates_or_ask(criteria, settings, cache_dir, refresh, record, ask):
    """Every study the nets find. If a net is bigger than search_limit, ask before downloading"""
    try:
        return find_candidates(criteria, cache_dir, settings["search_limit"], refresh, record)
    except TooManyStudies as error:
        log.warning(str(error))
        requests= math.ceil(error.count / BATCH)

        if not ask(f"Download all {error.count} summaries anyway ({requests} requests)?"):
            raise SearchStopped("Stopped. Narrow the search, or raise search_limit in settings")

        record.clear()
        return find_candidates(criteria, cache_dir, None, refresh, record)

def runs_or_ask(criteria, settings, cache_dir, refresh, record, ask):
    """Every study the run search finds. If a query matches more runs than run_search_limit, ask before downloading"""
    kept= len(record)

    try:
        return find_run_studies(criteria, settings, cache_dir, settings["run_search_limit"], refresh, record)
    except TooManyRuns as error:
        log.warning(str(error))

        if not ask(f"Download all {error.count} runs anyway (can take a long time)?"):
            raise SearchStopped("Stopped. Narrow the search, or raise run_search_limit in settings")

        del record[kept:]
        return find_run_studies(criteria, settings, cache_dir, None, refresh, record)

def already_pulled(tsv_dir):
    """Study numbers that already have a .tsv in tsv_dir.
    """
    folder= Path(tsv_dir)

    if not folder.is_dir():
        return set()

    pulled= set()

    for path in folder.glob("*.tsv"):
        match= STUDY_IN_NAME.search(path.name)

        if match:
            pulled.add(match.group(0).upper())

    return pulled

def cached_search(query, cache_dir, category, limit, refresh= False):
    """{query, date, docsums}: every summary GEO has for the query. Saved per query; used again unless refresh"""
    cache= Path(cache_dir) / f"gds_{cache_name(query)}.json"

    if cache.exists() and not refresh:
        saved= json.loads(cache.read_text(encoding= "utf-8"))
        log.info(f"    {category}: using GEO's answer saved on {saved['date']} (--refresh to download again)")
        return saved

    saved= {"query": query, "date": datetime.date.today().isoformat(), "docsums": search_gds(query, category, limit)}
    cache.parent.mkdir(parents= True, exist_ok= True)
    cache.write_text(json.dumps(saved), encoding= "utf-8")

    return saved

def search_gds(query, category= "", limit= None):
    """Every summary for a GEO DataSets query, 500 at a time.
    NCBI keeps the search results on its side (usehistory), so each batch only asks for the next 500"""
    answer= json.loads(download_text(ESEARCH_URL, {"db": "gds", "term": query, "usehistory": "y",
                                                   "retmax": 0, "retmode": "json"}))
    result= answer.get("esearchresult", {})

    if "ERROR" in result:
        raise RuntimeError(f"GEO didn't understand the search: {result['ERROR']}")

    count= int(result.get("count", 0))

    if limit and count > limit:
        raise TooManyStudies(category, count, limit)

    docsums= []

    for start in range(0, count, BATCH):
        log.info(f"    {category}: summaries {start + 1}-{min(start + BATCH, count)} of {count}")
        batch= json.loads(download_text(ESUMMARY_URL, {"db": "gds", "query_key": result["querykey"],
                                                       "WebEnv": result["webenv"], "retstart": start,
                                                       "retmax": BATCH, "retmode": "json"}))
        summary= batch.get("result", {})
        docsums.extend(summary[uid] for uid in summary.get("uids", []) if uid in summary)

    return docsums

def cached_runs(query, cache_dir, label, limit, refresh= False):
    """{query, date, runs}: every run ENA has for the query, counted first. Saved per query as
    rows of values (one copy of the field names), so 130,000 runs stay about 40 MB"""
    cache= Path(cache_dir) / f"ena_{cache_name(query)}.json"

    if cache.exists() and not refresh:
        saved= json.loads(cache.read_text(encoding= "utf-8"))
        log.info(f"    {label}: using ENA's answer saved on {saved['date']} (--refresh to download again)")
    else:
        count= ena.count(query)

        if limit and count > limit:
            raise TooManyRuns(label, count, limit)

        log.info(f"    {label}: downloading {count} runs from ENA (a big search can take several minutes)")
        runs= ena.search_runs(query, RUN_SEARCH_FIELDS)
        saved= {"query": query, "date": datetime.date.today().isoformat(), "fields": list(RUN_SEARCH_FIELDS),
                "rows": [[run.get(name, "") for name in RUN_SEARCH_FIELDS] for run in runs]}
        cache.parent.mkdir(parents= True, exist_ok= True)
        cache.write_text(json.dumps(saved), encoding= "utf-8")

    return {**saved, "runs": [dict(zip(saved["fields"], row)) for row in saved["rows"]]}

def gea_runs(values, cache_dir, refresh, record= None):
    """{run: E-GEAD} from every GEA entry that names one of the values. A Japanese run doesn't name
    its E-GEAD, so it has to come from GEA's side. If GEA can't be reached, those runs keep their archive study"""
    cache= Path(cache_dir) / f"gea_{cache_name(' '.join(values))}.json"
    query= " | ".join(f"keywords={value}" for value in values)

    if cache.exists() and not refresh:
        saved= json.loads(cache.read_text(encoding= "utf-8"))
        log.info(f"    GEA: using its answer saved on {saved['date']}")
    else:
        try:
            entries= [entry for value in values for entry in gea.search(value)]
        except (OSError, RuntimeError, ValueError) as error:
            log.warning(f"GEA couldn't be reached ({error}). Its studies are named by their archive study (DRP) this time")
            note(record, "GEA (DDBJ Search)", "write-ups and the runs they list", query, f"not reached ({error})",
                 datetime.date.today().isoformat())
            return {}

        saved= {"query": query, "date": datetime.date.today().isoformat(), "entries": len(entries), "runs": gea.run_map(entries)}
        cache.parent.mkdir(parents= True, exist_ok= True)
        cache.write_text(json.dumps(saved), encoding= "utf-8")

    note(record, "GEA (DDBJ Search)", "write-ups and the runs they list", query,
         f"{saved['entries']} entries listing {len(saved['runs'])} runs", saved["date"])
    return saved["runs"]

def write_up(run, gea_map):
    """The study a run belongs to, named by its best write-up: GSE or E-MTAB from study_alias, else
    E-GEAD from GEA's run lists, else the archive study. 'SRR21228698' -> 'GSE211976'"""
    alias= run["study_alias"].upper()
 
    if kind_of(alias) in (GEO, ARRAYEXPRESS):
        return alias
 
    return gea_map.get(run["run_accession"]) or run["secondary_study_accession"]

def add_run(studies, study, run, found_by):
    """Add one run to its study's RunHits, making the Candidate the first time.
    found_by: which run query found it (FOUND_LABEL or FOUND_OTHER)"""
    candidate= studies.get(study)

    if candidate is None:
        candidate= Candidate(study, source= kind_of(study), title= run["study_title"],
                             organism= run["scientific_name"], date= run["first_public"].replace("-", "/"), hits= RunHits())
        studies[study]= candidate

    hits= candidate.hits
    hits.runs.add(run["run_accession"])
    hits.samples.add(run["sample_accession"])
    hits.text.update(run[name] for name in RUN_TEXT_FIELDS if run[name])
    hits.archive_studies.add(run["secondary_study_accession"])

    if found_by== FOUND_LABEL:
        hits.strategies.add(run["library_strategy"])

    if found_by not in candidate.found_by:
        candidate.found_by.append(found_by)

    if run["study_alias"].lower().startswith(DBGAP_PREFIX):
        hits.controlled= run["study_alias"]

    # The first run published dates the study
    if run["first_public"]:
        candidate.date= min(candidate.date or "9999", run["first_public"].replace("-", "/"))

def note(record, database, what, query, found, date):
    """Add one search to the record, if there is one"""
    if record is not None:
        record.append({"database": database, "what": what, "query": query, "found": found, "date": date})

def to_candidate(docsum):
    """A GEO summary as a Candidate"""
    return Candidate(
        study= docsum.get("accession", ""),
        source= GEO,
        title= docsum.get("title", ""),
        summary= docsum.get("summary", ""),
        sample_titles= [sample.get("title", "") for sample in docsum.get("samples", [])],
        samples= int(docsum.get("n_samples") or 0),
        organism= docsum.get("taxon", ""),
        date= docsum.get("pdat", ""),
    )

def any_of(names):
    """'("THP-1" OR "THP1")'. Quoted, so NCBI searches each as one phrase"""
    return "(" + " OR ".join(f'"{name}"' for name in names) + ")"

def filter_query(criterion):
    """'("Homo sapiens"[ORGN] OR "Mus musculus"[ORGN])', '(2018:3000[PDAT])'.
    Values with a space are quoted; a date range can't be"""
    values= (f'"{value}"' if " " in value else value for value in criterion.values)
    return "(" + " OR ".join(f"{value}[{criterion.ncbi_field}]" for value in values) + ")"

def run_filter(criterion):
    """A filter as ENA writes it: '(scientific_name="Homo sapiens")', '(first_public>=2018-01-01)'"""
    ena_field= RUN_FILTERS[criterion.ncbi_field]

    if ena_field== "first_public":
        return "(" + " OR ".join(date_range(value) for value in criterion.values) + ")"

    return "(" + " OR ".join(f'{ena_field}="{value}"' for value in criterion.values) + ")"

def date_range(value):
    """GEO's date range as ENA's: '2018:3000' -> 'first_public>=2018-01-01 AND first_public<=3000-12-31',
    '2020/06' -> that month"""
    start, _, end= value.partition(":")
    return f"(first_public>={ena_date(start, last= False)} AND first_public<={ena_date(end or start, last= True)})"

def ena_date(text, last):
    """'2018' -> '2018-01-01' (or '2018-12-31' when last), '2020/06' -> '2020-06-01' (or '2020-06-30')"""
    year, month, day= (text.strip().split("/") + ["", ""])[:3]
    month= int(month or (12 if last else 1))
    day= int(day or (calendar.monthrange(int(year), month)[1] if last else 1))
    return f"{int(year):04d}-{month:02d}-{day:02d}"

def title_has(name):
    """'ATAC-seq' -> '(experiment_title="*ATAC*" AND experiment_title="*seq*")'. ENA can't match
    punctuation or spaces inside a wildcard ('*ATAC-seq*' finds nothing), so each part is matched alone"""
    chunks= re.findall(r"[A-Za-z0-9]+", name)
    return "(" + " AND ".join(f'experiment_title="*{chunk}*"' for chunk in chunks) + ")"

def cache_name(query):
    """A file name for a query: its start, to read, and a code made from all of it, so two
    queries that start the same (human and mouse) never share a file"""
    start= re.sub(r"[^A-Za-z0-9]+", "_", query).strip("_")[:30]
    code= hashlib.sha1(query.encode("utf-8")).hexdigest()[:10]
    return f"{start}_{code}"

def names_in(text, names):
    """The names found in the text, in the order they're listed"""
    return [name for name in names if name_pattern(name) and name_pattern(name).search(text)]

@lru_cache(maxsize= None)  # noqa: UP033
def name_pattern(name):
    """A pattern that finds a name however it's spaced or punctuated"""
    chunks= re.findall(r"[a-z]+|\d+", name.lower())

    if not chunks:
        return None

    end= r"(?!\d)" if chunks[-1].isdigit() else ""
    return re.compile(r"(?<![a-z0-9])" + SEPARATOR.join(re.escape(chunk) for chunk in chunks) + end, re.IGNORECASE)

def study_order(candidate):
    """GEO first, then ArrayExpress, GEA and archive studies, each by number, so GSE99 sorts before GSE100"""
    return (list(STUDY_PATTERNS).index(candidate.source) if candidate.source in STUDY_PATTERNS else len(STUDY_PATTERNS),
            re.sub(r"[\d-]", "", candidate.study), int(re.sub(r"\D", "", candidate.study) or 0))