"""Turn each run into a Runs overview row and each study into a Studies overview row
Rules:
- A value copied straight from a labelled GEO field is trusted
- A value the tool had to work out (a time read out of free text, "untreated" turned into None,
  a vague field like source_name) is still written, but its column name goes in Review,
  which turns the cell red in the workbook.
- empty_value ("None") is only written when the data shows nothing is there. If the tool
  can't tell, the cell is left blank and marked for review.
"""

import re

from ..search.names import normalize, yours
from ..studies import GEO, kind_of

# ---------- Constants ----------

#Finds times like "24 h", "24h", "0.5 hr", "30 min", "2 days", "LPS-1h".
TIME= r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|min|mins|minutes|d|day|days)(?![A-Za-z])"
TIME_PATTERN= re.compile(TIME, re.IGNORECASE)
TIME_WITH_JOINER= re.compile(r"[\s,;:_-]*(?:for\s+)?" + TIME, re.IGNORECASE)
BASELINE_TIMES= ("0h", "0min", "0d")

# The the raw unit -> the short form used in the sheet.
UNIT_NAMES= {
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "min": "min", "mins": "min", "minutes": "min",
    "d": "d", "day": "d", "days": "d",
}
# Genotype words that show up in sample titles, like "THP1_KO_VSV_6h"
GENOTYPE_WORDS= {"wt", "ko", "kd", "oe", "het", "mut"}
# Guides and hairpins: sgSpi1, sgNTC, shCtrl, siNT
GUIDE_PATTERN= re.compile(r"(?:sg|sh|si)[A-Z0-9][A-Za-z0-9]*")

CONDITION_COLUMNS= ["Cell_line", "Treatment", "Time", "Others"]
# Library strategies that don't say what the assay was. A run with one of these is kept
# if its title, library name or description names an assay in settings
UNLABELLED= ("OTHER", "")
# Where an unlabelled run's assay is looked for
ASSAY_TEXT_FIELDS= ("title", "LibraryName", "description")

# What the archives put in LibrarySource for single-cell libraries (GENOMIC SINGLE CELL)
SINGLE_CELL_SOURCE= "SINGLE CELL"
# Words that suggest single-cell data the archive didn't lable, looked for in title and library name only
SINGLE_CELL_WORDS= ("singlecell", "singlenucle", "scatac", "snatac", "multiome", "10x")
SINGLE_CELL_FIELDS= ("title", "LibraryName")

# # ---------- Main Functions ----------

def build_overview_rows(gse, runs, settings):
    """Returns (Runs overview rows for the runs kept, {reason left out: count})"""
    kept= []
    left_out= {}

    for run in runs:
        reason= why_left_out(run, settings)

        if reason:
            left_out[reason]= left_out.get(reason, 0) + 1
        
        else:
            kept.append(run)

    # Treatments named in the study's own fields, used to spot one that's only in a title
    named= (first_value(run, settings["fields"]["Treatment"], settings)[0] for run in kept)
    study_treatments= distinct(name for name in named if name.lower() not in settings["untreated_values"])

    # varying_fields are compared within each cell line, so a field that only differs
    # because the cell lines differ (GSE207355: AML vs myeloma media) isn't a condition
    by_cell_line= {}

    for run in kept:
        by_cell_line.setdefault(pick_cell_line(run, settings)[0], []).append(run)

    # {cell line: {column: {text: version number}}}, only for the fields that differ
    varying= {}

    for cell_line, group in by_cell_line.items():
        varying[cell_line]= {}

        for column in settings["varying_fields"]:
            texts= distinct(clean(get_field(run, column), settings) for run in group)

            if len(texts)> 1:
                varying[cell_line][column]= {text: number for number, text in enumerate(texts, start= 1)}

    rows= [overview_row(gse, run, study_treatments, varying, settings) for run in kept]
    return rows, left_out

def study_summary(study, runs, rows, left_out):
    """Studies overview row for one study"""
    kept_srrs= {row["SRR"] for row in rows}
    kept_runs= [run for run in runs if run["SRR"] in kept_srrs]

    layouts= sorted({run.get("LibraryLayout", "").title() for run in kept_runs} - {""})
    conditions= {tuple(row[column] for column in CONDITION_COLUMNS) for row in rows}

    # A GEO sample is a GSM. Other studies' samples are counted by BioSample
    sample_column= "GSM" if kind_of(study)== GEO else "BioSample"
 
    flagged= {name for row in rows for name in row["Review"]}
    review= []

    if "Cell_line" in flagged:
        review.append("Cell line(s)")
    if flagged & {"Treatment", "Time", "Others"}:
        review.append("Conditions")
    review.append("What the experiment compares")

    first= runs[0]
    return {
        "Study": study,
        "Source": kind_of(study),
        "Cell line(s)": ", ".join(distinct(row["Cell_line"] for row in rows)),
        "Conditions": len(conditions),
        "Samples": len({run.get(sample_column) for run in kept_runs}),
        "Runs (SRR)": len(rows),
        "Library layout": " / ".join(layouts),
        "What the experiment compares": suggest_comparison(rows),
        "Review": review,
        "Series title": first.get("series_title", ""),
        "PMID": first.get("series_pubmed_id", ""),
        "Archive study": ", ".join(distinct(run.get("SRAStudy") for run in kept_runs)),
        "Left out": "; ".join(f"{count} {reason}" for reason, count in sorted(left_out.items())),
    }

# ---------- Helper Functions ----------

def why_left_out(run, settings):
    """The reason a run isn't on Runs overview, or None if it's kept"""
    strategy= run.get("LibraryStrategy") or ""

    # A run SRA labels OTHER is kept if its title names an assay in settings (assay_from_text)
    if not assay_matches(strategy, settings) and not assay_from_text(run, settings):
        return f"assay {strategy or 'unknown'}"

    if settings["organisms"] and run.get("organism") not in settings["organisms"]:
        return f"organism {run.get('organism') or 'unknown'}"

    if is_single_cell(run) and not settings["single_cell"]:
        return "single cell"

    return None

def assay_matches(strategy, settings):
    """True if the library strategy is one of the assays in settings, however it's written:
    'ATAC_SEQ' and 'atac-seq' match 'ATAC-seq'. An empty assays list matches every one"""
    if not settings["assays"]:
        return True
    
    return normalize(strategy) in {normalize(assay) for assay in settings["assays"]}

def is_single_cell(run):
    """True if the archive labels the run single cell (GENOMIC SINGLE CELL, TRANSCRIPTOMIC SINGLE CELL)"""
    return SINGLE_CELL_SOURCE in (run.get("LibrarySource") or "").upper()

def single_cell_words(run):
    """Single-cell words in a run's title or library name: 'PBMC_scATAC_rep1' -> ['scatac']"""
    text= normalize(" ".join(run.get(field) or "" for field in SINGLE_CELL_FIELDS))
    return [word for word in SINGLE_CELL_WORDS if word in text]

def overview_row(gse, run, study_treatments, varying, settings):
    """Runs overview values for one run"""
    empty= settings["empty_value"]
    review= []

    cell_line, check_cell_line= pick_cell_line(run, settings)
    treatment, check_treatment= pick_treatment(run, study_treatments, settings)
    time, check_time= pick_time(run, treatment, settings)
    others= build_others(run, varying.get(cell_line, {}), settings)
    check_others= False

    if check_time and treatment== empty:
        check_treatment= True

    if treatment and treatment!= empty and len(find_time(treatment))== 1:
        without_time= remove_time(treatment)

        if without_time:
            treatment= without_time
            check_treatment= True

    # A treatment at 0h hasn't happened yet, so it's the untreated baseline.
    # Others keeps which treatment it's the baseline for, so two time courses
    # (GSE172299: brequinar and estrogen withdrawal) don't merge into one condition
    if treatment and treatment!= empty and time in BASELINE_TIMES:
        others= join_parts(f"baseline for: {treatment}", others)
        treatment= empty
        check_treatment= True

    # Some studies only put the genotype in the title (GSE199827: THP1_KO_VSV_6h).
    # It's worked out and flagged
    if not clean(get_field(run, "genotype"), settings):
        genotype= genotype_from_title(run.get("title", ""))

        if genotype:
            others= join_parts(others, f"genotype (from title): {genotype}")
            check_others= True

    # Kept because the samples text names the assay, not SRA
    strategy= run.get("LibraryStrategy") or "unknown"

    if not assay_matches(strategy, settings):
        others= join_parts(others, f"library strategy: {strategy}, sample text says {assay_from_text(run, settings)}")
        check_others= True

    # A single-cell run is only here when single_cell is on; either way a person checks it
    if is_single_cell(run):
        others= join_parts(others, f"library source: {run.get('LibrarySource')}")
        check_others= True
    elif single_cell_words(run):
        others= join_parts(others, f"may be single cell (title says {', '.join(single_cell_words(run))})")
        check_others= True

    for column, check in (("Cell_line", check_cell_line), ("Treatment", check_treatment), ("Time", check_time), ("Others", check_others)):
        if check:
            review.append(column)

    return {
                "SRR": run["SRR"],
        "Study": gse,
        "Title": run.get("title", ""),
        "Cell_line": cell_line,
        "Treatment": treatment,
        "Time": time,
        "Others": others or empty,
        "Review": review,   # a list of column names; anchises writes it as text
    }

def assay_from_text(run, settings):
    """For a run SRA labels OTHER (or nothing): the first assay in settings whose name starts
    a word in its title, library name, or description, or ''. 'ATACMe_THP1_rep1' -> 'ATAC-seq'.
    A run SRA labels with another assay (RNA-Seq) isn't moved"""
    if (run.get("LibraryStrategy") or "") not in UNLABELLED:
        return ""

    words= {normalize(word) for field in ASSAY_TEXT_FIELDS for word in title_words(run.get(field, ""))}

    for assay in settings["assays"]:
        # One-word names only ('ATAC', 'ATACseq'): a phrase like 'ATAC seq' can't start a single word
        starts= {normalize(name) for name in [assay] + yours("assay", assay, settings) if " " not in name}

        if any(word.startswith(start) for word in words for start in starts if start):
            return assay

    return ""
    
def pick_cell_line(run, settings):
    """(cell_line, needs review). Vague fields are flagged"""
    cell_line, source= first_value(run, settings["fields"]["Cell_line"], settings)
    return tidy_cell_line(cell_line), (not cell_line or source in settings["weak_fields"])

def tidy_cell_line(text):
    """only drops a trailing 'cell'/'cells' and loose punctuation
    'MV-4-11- cells' -> 'MV-4-11', 'OPM2 cells' -> 'OPM2'"""
    text= re.sub(r"\s+cells?$", "", text.strip(), flags= re.IGNORECASE)
    return text.strip(" -_,;:")

def pick_treatment(run, study_treatments, settings):
    """(treatment, needs review)"""
    empty= settings["empty_value"]
    treatment, _= first_value(run, settings["fields"]["Treatment"], settings)
    treatment= tidy_units(treatment)

    if treatment:
    # "NT", "untreated", "control" -> None but should be confirmed.
        if treatment.lower() in settings["untreated_values"]:
            return empty, True
        return treatment, False

    if study_treatments:
        # Some runs only name their treatment in the title, using a word other runs have in their treatment field (GSE207355: TS169_05_THP1_CCS1477_6h_100nM)
        from_title= treatment_from_title(run.get("title", ""), study_treatments)

        if from_title:
            return from_title, True
        return empty, False

    if run.get("treatment_protocol"):
        return "", True

    return empty, True

def treatment_from_title(title, study_treatments):
    """One study treatment that's a whole word in the title, or "" if none or more than one.
    'TS169_06_THP1_DMSO_48h' with ['DMSO', 'CCS1477'] -> 'DMSO'"""
    words= {word.lower() for word in title_words(title)}
    found= [treatment for treatment in study_treatments if treatment.lower() in words]

    return found[0] if len(found)== 1 else ""

def tidy_units(text):
    """'DMSO 0.05percent' -> 'DMSO 0.05%'"""
    return re.sub(r"(\d)\s*percent\b", r"\1%", text, flags= re.IGNORECASE)

def pick_time(run, treatment, settings):
    """(time, needs review). Looks at the time fields, then treatment, then title"""
    empty= settings["empty_value"]
    time, _= first_value(run, settings["fields"]["Time"], settings)
    
    if time:
        return tidy_time(time) or time, False

    texts= [run.get("title", "")] if treatment== empty else [treatment, run.get("title", "")]

    # Look for a time in the treatment text, then in the title
    for text in texts:
        times= find_time(text)
        
        if len(times)> 1:  
            return "", True   #won't pick if more than one time
        if times:
            return times[0], True

    # Untreated runs have no treatment time
    if treatment== empty:
        return empty, False
    return "", True

def find_time(text):
    """Every time in the text, tidied, repeats kept:'1h pulse, 1h chase' -> ['1h', '1h']"""
    return [f"{plain_number(number)}{UNIT_NAMES[unit.lower()]}"
            for number, unit in TIME_PATTERN.findall(text or "")]

def tidy_time(text):
    """'24 hours' -> '24h'. '' if the text is more than just a time"""
    match= TIME_PATTERN.fullmatch(text.strip())

    if not match:
        return ""
    
    return f"{plain_number(match.group(1))}{UNIT_NAMES[match.group(2).lower()]}"

def remove_time(text):
    """'20 mM NAG for 24h' -> '20 mM NAG'"""
    return TIME_WITH_JOINER.sub("", text).strip(" ,;:_-")

def plain_number(text):
    """'0030' -> '30', '0.50' -> '0.5', '24' -> '24'"""
    number= float(text)
    return str(int(number)) if number.is_integer() else str(number)

def build_others(run, varying, settings):
    """other_fields as 'name: value'. varying fields are too long to copy,
    so shown as a version number: 'growth_protocol: version 2 of 2 (see Raw)'"""
    parts= []

    for column in settings["other_fields"]:
        value= clean(get_field(run, column), settings)

        if value:
            parts.append(f"{column}: {value}")

    for column, versions in varying.items():
        text= clean(get_field(run, column), settings)

        if text:
            parts.append(f"{column}: version {versions[text]} of {len(versions)} (see Raw)")

    return join_parts(*parts)

def genotype_from_title(title):
    """'THP1_KO_VSV_6h' -> 'KO'. Only whole words count"""
    return ", ".join(word for word in title_words(title)
                     if word.lower() in GENOTYPE_WORDS or GUIDE_PATTERN.fullmatch(word))

def suggest_comparison(rows):
    """What changes between runs, one cell line at a time, so one line's treatments aren't read as another's"""
    groups= {}

    for row in rows:
        groups.setdefault(row["Cell_line"], []).append(row)

    parts= []

    if len(groups)> 1:
        parts.append(f"Cell line: {' vs '.join(groups)}")

    for cell_line, group in groups.items():
        changes= []

        for column in ("Treatment", "Time"):
            values= distinct(row[column] for row in group)

            if len(values)> 1:
                changes.append(f"{column}: {' vs '.join(values)}")

        differing= others_that_differ(group)

        if differing:
            verb= "differs" if len(differing)== 1 else "differ"
            changes.append(f"{', '.join(differing)} {verb} (see Others)")

        if changes and len(groups)== 1:
            parts.append("; ".join(changes))
        elif changes:
            parts.append(f"{cell_line}: " + "; ".join(changes))

    return " | ".join(parts)

def others_that_differ(rows):
    """Names of the Others fields that aren't the same in every run: 'genotype: WT; batch: 1' vs 'genotype: KO; batch: 1' -> ['genotype']"""
    split= []

    for row in rows:
        fields= {}

        for part in row["Others"].split("; "):
            if ": " in part:
                name, value= part.split(": ", 1)
                fields[name]= value

        split.append(fields)

    names= distinct(name for fields in split for name in fields)

    # "baseline for" is already shown by Treatment: None vs the treatment
    return [name for name in names
            if name != "baseline for" and len({fields.get(name) for fields in split})> 1]

def first_value(run, columns, settings):
    """(value, column it came from) for the first of these columns with a value, or ('', None)"""
    for column in columns:
        value= clean(get_field(run, column), settings)

        if value:
            return value, column
    
    return "", None

def get_field(run, column):
    """A run's value for a column, ignoring capitals in the column name"""
    if column in run:
        return run[column]
    
    wanted= column.lower()

    for name, value in run.items():
        if name.lower()== wanted:
            return value
    
    return ""

def clean(value, settings):
    """Value without outer spaces, or '' if it's one of ignore_values"""

    value= (value or "").strip()
    
    if value.lower() in settings["ignore_values"]:
        return ""
    
    return value

def distinct(values):
    """Values in order, without repeats or blanks"""
    return list(dict.fromkeys(value for value in values if value))
    
def title_words(title):
    """Title split at _ - and apaces 'THP1_KO_VSV_6h' -> ['THP1', 'KO', 'VSV', '6h']"""
    return [word for word in re.split(r"[_\-\s]+", title or "") if word]

def join_parts(*parts):
    """Join the parts that aren't empty with '; '"""
    return "; ".join(part for part in parts if part)
