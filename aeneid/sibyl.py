"""Search GEO for studies, without missing ones that spell things differently.

A search is a set of criteria from settings (search:), one per category: cell line, assay,
keyword, organism, published date, or any category added under search_categories.
    - A category with net: true gets its own wide net: every GEO series that mentions any name
      of any of its values, with only the exact filters added. Spellings are matched later,
      on your computer, where they can be forgiven.
    - A category with net: false is an exact NCBI filter (organism, date) added to every net.
Only GEO's short summaries are downloaded (title, summary, sample titles), 500 at a time,
and saved, so a search can be run again without downloading again
"""

import datetime
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .names import get_names
from .net import EUTILS_URL, download_text

log= logging.getLogger(__name__)

# -------- Constants --------

ESEARCH_URL= EUTILS_URL + "esearch.fcgi"
ESUMMARY_URL= EUTILS_URL + "esummary.fcgi"

# Summaries asked for per request
BATCH= 500

# Every net only looks at GEO series (GSE), not samples or platforms
SERIES_ONLY= "gse[ETYP]"

FILTERS_ONLY= "filters"

# -------- Classes --------

class TooManyStudies(Exception):
    """A net is bigger than search_limit. caller asks first"""
    def __init__(self, category, count, limit):
        super().__init__(f"The {category} net has {count} studies, more than search_limit ({limit})")
        self.count= count

@dataclass
class Criterion:
    """One cat of a search, with every name its values go by"""
    category: str
    values: list
    names: dict= field(default_factory= dict)
    net: bool= True
    ncbi_field: str= ""

@dataclass
class Candidate:
    """One GEO study a search found, from summary"""
    gse: str
    title: str= ""
    summary: str= ""
    sample_titles: list= field(default_factory= list)
    samples: int= 0
    organism: str= ""
    date: str= ""
    nets: list= field(default_factory= list)

# ---------- Main Functions ----------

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

def find_candidates(criteria, cache_dir, limit, refresh= False):
    """{GSE: Candidate} for every study any net finds. Saved answers are used unless refresh. Raises TooManyStudies if a net is bigger than limit"""
    filters= [criterion for criterion in criteria if not criterion.net]
    nets= [(criterion.category, net_query(criterion, filters)) for criterion in criteria if criterion.net]

    # No category casts a net: one search with just the filters
    if not nets:
        nets= [(FILTERS_ONLY, net_query(None, filters))]

    candidates= {}

    for category, query in nets:
        docsums= cached_search(query, cache_dir, category, limit, refresh)
        log.info(f"Net by {category}: {len(docsums)} studies")

        for docsum in docsums:
            found= to_candidate(docsum)

            if not found.gse.startswith("GSE"):
                continue

            # A study more than one net found is kept once, with every net listed
            candidate= candidates.setdefault(found.gse, found)
            candidate.nets.append(category)

    return candidates

def net_query(criterion, filters):
    """'("THP-1" OR "THP1") AND gse[ETYP] AND ("Homo sapiens"[ORGN])'. criterion None: filters only"""
    parts= [any_of(criterion.names)] if criterion else []
    parts.append(SERIES_ONLY)
    parts.extend(filter_query(each) for each in filters)
    return " AND ".join(parts)


# ---------- Helper Functions ----------

def cached_search(query, cache_dir, category, limit, refresh= False):
    """Every summary GEO has for the query. Saved per query; used again unless refresh"""
    cache= Path(cache_dir) / f"gds_{cache_name(query)}.json"

    if cache.exists() and not refresh:
        saved= json.loads(cache.read_text(encoding= "utf-8"))
        log.info(f"    {category}: using GEO's answer saved on {saved['date']} (--refresh to download again)")
        return saved["docsums"]

    docsums= search_gds(query, category, limit)
    cache.parent.mkdir(parents= True, exist_ok= True)
    cache.write_text(json.dumps({"query": query, "date": datetime.date.today().isoformat(),
                                 "docsums": docsums}), encoding= "utf-8")
    return docsums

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

def to_candidate(docsum):
    """A GEO summary as a Candidate"""
    return Candidate(
        gse= docsum.get("accession", ""),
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

def cache_name(query):
    """A file name for a query: its start, to read, and a code made from all of it, so two
    queries that start the same (human and mouse) never share a file"""
    start= re.sub(r"[^A-Za-z0-9]+", "_", query).strip("_")[:30]
    code= hashlib.sha1(query.encode("utf-8")).hexdigest()[:10]
    return f"{start}_{code}"