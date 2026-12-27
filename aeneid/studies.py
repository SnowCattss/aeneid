"""Study numbers, list files and .tsv file names.  Shared by search, fetch and build

A study is named by its best write-up: a GEO series (GSE), an ArrayExpress experiment
(E-MTAB-), a Genomic Expression Archive experiment (E-GEAD-), or, when it has none,
its archive study (SRP, ERP or DRP)
"""

import datetime
import logging
import re
from pathlib import Path

log= logging.getLogger(__name__)

# ---------- Constants ----------
GEO_LINK= "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={}"
TSV_SUFFIX= "_complete_metadata.tsv"
MESSAGE_FILE= "message.txt"

# Where a study number cames from. What the Source column will say
GEO, ARRAYEXPRESS, GEA, ARCHIVE= "GEO", "ArrayExpress", "GEA", "Archive"

STUDY_PATTERNS= {
    GEO: r"GSE\d+",
    ARRAYEXPRESS: r"E-MTAB-\d+",
    GEA: r"E-GEAD-\d+",
    ARCHIVE: r"[SED]RP\d+", 
}

# A study number anywhere in a file name: GSE123_complete_metadata.tsv, E-MTAB-12595_complete_metadata.tsv
STUDY_IN_NAME= re.compile("|".join(STUDY_PATTERNS.values()), re.IGNORECASE)

# A study_alias like phs000159  is a dbGaP, its reads need an approved application
DBGAP_PREFIX= "phs"

# Runs and archive studies (SRR, ERR, DRR, SRP, ERP, DRP) all have pages here
ENA_LINK= "https://www.ebi.ac.uk/ena/browser/view/{}"

STUDY_LINKS= {
    GEO: GEO_LINK,
    ARRAYEXPRESS: "https://www.ebi.ac.uk/biostudies/arrayexpress/studies/{}",
    GEA: "https://ddbj.nig.ac.jp/search/entry/gea/{}",
    ARCHIVE: ENA_LINK,
}


# ---------- Main functions ----------
def study_list(numbers= (), study_file= None):
    """Study numbers from the command line and/or list file, without repeats
    File can have new lines, spaces, commas, or semicolons"""

    found= []

    for number in numbers:
        study= clean_study(number)

        if not study:
            raise ValueError(f"{number!r} isn't a study number (GSE, E-MTAB-, E-GEAD-, SRP, ERP or DRP)")
        found.append(study)

    if study_file:
        text= Path(study_file).read_text(encoding= "utf-8")

        for part in re.split(r"[;,\s]+", text):
            if not part:
                continue

            study= clean_study(part)

            if study:
                found.append(study)
            
            else: 
                log.warning(f"Skipping {part!r} in {study_file}: not a study number")
    
    #dict keep key order and cant repeat
    return list(dict.fromkeys(found))

def kind_of(study):
    """Which database a study number is from: 'GSE123' -> 'GEO', etc"""
    for kind, pattern in STUDY_PATTERNS.items():
        if re.fullmatch(pattern, study):
            return kind
    
    return ""

def link_for(study):
    """A study's web page; 'GSE123' its GEO page, 'ERP144790' -> its ENA page. None if it isn't a study number"""
    page= STUDY_LINKS.get(kind_of(str(study)))
    return page.format(study) if page else None

# ---------- Helper functions ----------

def clean_study(text):
    """'gse123 ' -> 'GSE123', 123 -> 'GSE123', 'e-mtab-12595' -> 'E-MTAB-12595', anything else -> ''
    A number on its own is still read as a GSE"""
    
    text= str(text).strip().upper()

    if text.isdigit():
        text= "GSE" + text
    
    return text if kind_of(text) else ""

def write_messages(folder, heading, lines):
    """Add notes that aren't failures to a message file in folder, under a dated headding. 
    Appends to the end. Returns the path, or none if there is nothing to write"""
    if not lines:
        return None

    path= Path(folder)/ MESSAGE_FILE
    stamp= datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    with open(path, "a", encoding= "utf-8") as handle:
        handle.write(f"\n# {stamp} {heading}\n")
        handle.write("\n".join(lines) + "\n")

    return path

def tsv_path(folder, study):
    """Where fetch saves a study and where build looks for it"""
    return Path(folder) / f"{study}{TSV_SUFFIX}"