"""ArrayExpress (part of BioStudies at EBI): a study's title, description, organism, paper and
archive study, for studies the run search names E-MTAB-.

Samples aren't read here: each ArrayExpress sample has a BioSample with the same details
(biosample.py), and the runs come from ENA (ena.py)
"""

import json
import urllib.error

from ..studies import ARCHIVE, kind_of
from .net import download_text

# --------- Constants ---------

STUDY_URL= "https://www.ebi.ac.uk/biostudies/api/v1/studies/{}"

# --------- Main Functions ---------

def get_study(accession):
    """{title, description, organism, pubmed_id, archive_studies} for one E-MTAB study.
    'E-MTAB-12595' -> {'title': 'multiomic snRNAseq/snATACseq of ...', 'archive_studies': ['ERP144790'], ...}"""
    try:
        record= json.loads(download_text(STUDY_URL.format(accession), {}))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"ArrayExpress has no study {accession} ({error.code})") from error

    study= record.get("section", {})
    about= attributes(study)

    return {
        "title": about.get("Title") or attributes(record).get("Title", ""),
        "description": about.get("Description", ""),
        "organism": about.get("Organism", ""),
        "pubmed_id": ";".join(pubmed_ids(study)),
        # The study's links include its ENA archive study (ERP144790) and related BioStudies records
        "archive_studies": [link.get("url", "") for link in flatten(study.get("links", []))
                            if kind_of(link.get("url", ""))== ARCHIVE],
    }

# --------- Helper ----------

def attributes(node):
    """A BioStudies node's attributes as {name: value}. The first value for a name is kept"""
    found= {}

    for attribute in node.get("attributes", []):
        found.setdefault(attribute.get("name", ""), attribute.get("value", ""))

    return found

def flatten(items):
    """BioStudies nests lists inside lists ([a, [b, c]]); this gives a, b, c"""
    for item in items:
        if isinstance(item, list):
            yield from flatten(item)
        else:
            yield item

def all_sections(section):
    """A section and every section under it"""
    yield section

    for subsection in flatten(section.get("subsections", [])):
        yield from all_sections(subsection)

def pubmed_ids(study):
    """PubMed IDs of the study's papers. ArrayExpress keeps each paper as a Publication
    section whose own number is its PubMed ID: {'type': 'Publication', 'accno': '30429548'}"""
    return list(dict.fromkeys(section.get("accno", "") for section in all_sections(study)
                              if section.get("type")== "Publication" and section.get("accno", "").isdigit()))