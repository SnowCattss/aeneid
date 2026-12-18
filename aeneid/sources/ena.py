"""The European Nucleotide Archive's Portal API: run searches, counts, and FASTQ links

ENA holds every run from all three archives (SRA, ENA, DDBJ), so one search here finds runs whereever they were submitted.
Runs come back with ENA's field names; as_run gives them the SRA run table's column names, so every source reads the same way
"""

import csv
import io
import logging
import urllib.error

from .net import download_text

log= logging.getLogger(__name__)

# --------- Constants ---------

PORTAL_URL= "https://www.ebi.ac.uk/ena/portal/api/"

FASTQ_FIELDS= ("fastq_ftp", "fastq_aspera", "fastq_md5")

# Runs asked for per request in runs_by_accession
BATCH= 100

# What run search asks for. Each name is in ENA's returnFields list for read_run
RUN_FIELDS= ("run_accession", "experiment_accession", "secondary_study_accession", "study_accession",
             "study_alias", "study_title", "secondary_sample_accession", "sample_accession",
             "sample_title", "scientific_name", "tax_id", "library_name", "library_strategy",
             "library_source", "library_layout", "instrument_platform", "instrument_model",
             "read_count", "base_count", "first_public", "experiment_title", "cell_line",
             "cell_type") + FASTQ_FIELDS

# ENA field -> the SRA run table column the .tsv files already use
SRA_COLUMNS= {
    "run_accession": "Run",
    "experiment_accession": "Experiment",
    "secondary_study_accession": "SRAStudy",     # SRP / ERP / DRP
    "study_accession": "BioProject",             # PRJNA / PRJEB / PRJDB
    "secondary_sample_accession": "Sample",      # SRS / ERS / DRS
    "sample_accession": "BioSample",             # SAMN / SAMEA / SAMD
    "scientific_name": "ScientificName",
    "tax_id": "TaxID",
    "library_name": "LibraryName",
    "library_strategy": "LibraryStrategy",
    "library_source": "LibrarySource",
    "library_layout": "LibraryLayout",
    "instrument_platform": "Platform",
    "instrument_model": "Model",
    "read_count": "spots",
    "base_count": "bases",
    "first_public": "ReleaseDate",
}

# --------- Main Functions ---------

def count(query):
    """How many runs match a query, without downloading them"""
    text= portal("count", {"result": "read_run", "query": query})

    # the answer is a header line then the number; 'count\n129927'
    return int(text.strip().splitlines()[-1])

def search_runs(query, fields= RUN_FIELDS):
    """Every run matching a query, one dict per run with ENA's fild names.
    'library_strategy="ATAC-seq" AND scientific_name="Homo sapiens"' -> [{'run_accession': 'SRR...', ...}, ...]"""
    text= portal("search", {"result": "read_run", "query": query, "fields": ",".join(fields),
                            "limit": 0, "format": "tsv"})   # limit 0 is every match

    return list(csv.DictReader(io.StringIO(text), delimiter= "\t"))

def runs_by_accession(accessions, fields= RUN_FIELDS):
    """The runs with these accessions, 100 per reuqest"""
    runs= []

    for start in range(0, len(accessions), BATCH):
        batch= accessions[start:start + BATCH]
        runs.extend(search_runs(" OR ".join(f'run_accession="{run}"' for run in batch), fields))

    return runs

def as_run(row):
    """One ENA run with the SRA run table's column names:
    {'run_accession': 'DRR1', 'library_strategy': 'ATAC-seq'} -> {'Run': 'DRR1', 'LibraryStrategy': 'ATAC-seq'}.
    Fields the run table doesn't have (study_alias, cell_line, fastq_ftp) keep ENA's name"""
    return {SRA_COLUMNS.get(name, name): value for name, value in row.items()}

def get_fastq_links(runs):
    """{SRR: {fastq_ftp, fastq_aspera, fastq_md5}} from ENA.
    One request per SRA study, then one per run only for runs still missing"""
    links= {}

    for study in sorted({run.get("SRAStudy", "") for run in runs} - {""}):
        add_ena_links(links, study)

    for run in runs:
        if run["Run"] not in links:
            add_ena_links(links, run["Run"])

    return links

# -------- Help Function ---------

def portal(endpoint, params):
    """Text from one Portal API endpoint. A request ENA turns down raises RuntimeError with ENA's reason"""
    try:
        return download_text(PORTAL_URL + endpoint, params)
 
    except urllib.error.HTTPError as error:
        reason= error.read().decode("utf-8", errors= "replace").strip()
        raise RuntimeError(f"ENA didn't accept the request ({error.code}): {reason[:300]}") from error

def add_ena_links(links, accession):
    """Ask ENA for FASTQ links of a study or run and add them to links"""
    try:
        text= portal("filereport", {"accession": accession, "result": "read_run", "format": "tsv",
                                            "fields": ",".join(("run_accession",) + FASTQ_FIELDS)})
    except (OSError, RuntimeError) as error:
        log.info(f"  no ENA links for {accession} ({error})")
        return
 
    for row in csv.DictReader(io.StringIO(text), delimiter= "\t"):
        links[row.get("run_accession") or accession]= row