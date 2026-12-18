"""Genomic Expression Archive (DDBJ, Japan): write-ups and the runs they describe.

ENA gives a Japanese run its BioProject as study_alias, not its E-GEAD, so a run can't name
its write-up. Instead every GEA write-up for the assay is pulled (13 for ATAC-seq in Dec 2026)
and each run it lists is mapped to it
"""

import json
import urllib.error

from .net import download_text

# -------- Constants ---------

SEARCH_URL= "https://ddbj.nig.ac.jp/search/api/entries/gea"
ENTRY_URL= "https://ddbj.nig.ac.jp/search/entry/gea/{}.json"

# ---------- Main Functions -----------

def search(keywords):
    """Every GEA write-up whose title or description has these words, all pages (10 a page)"""
    entries= []
    page= 1

    while True:
        answer= json.loads(download_text(SEARCH_URL, {"keywords": keywords, "page": page}))
        entries.extend(answer.get("items", []))

        if not answer.get("pagination", {}).get("hasNext"):
            return entries

        page += 1

def run_map(entries):
    """{run: E-GEAD} from each write ups run links: {'DRR629079': 'E-GEAD-893', ...}"""
    runs= {}

    for entry in entries:
        for link in entry.get("dbXrefs", []):
            if link.get("type")== "sra-run":
                runs.setdefault(link["identifier"], entry["identifier"])

    return runs

def get_study(accession):
    """{title, description, pubmed_id, runs} for one write-up: 'E-GEAD-893' -> {'runs': ['DRR629079', ...], ...}"""
    try:
        entry= json.loads(download_text(ENTRY_URL.format(accession), {}))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"GEA has no study {accession} ({error.code})") from error

    return details(entry)

# --------- Helper functions ---------

def details(entry):
    """The parts of a GEA entry that fetch uses"""
    properties= entry.get("properties", {})


    return {
        "title": entry.get("title") or "",
        "description": entry.get("description") or "",
        "pubmed_id": ";".join(properties.get("PubMed ID", [])),
        "runs": [link["identifier"] for link in entry.get("dbXrefs", []) if link.get("type")== "sra-run"],
    }