"""BioSample: what each sample is (cell line, cell type, treatment, tissue), for studies with no GEO samples.

Every sample in the three archives has a BioSample (SAMN, SAMEA, SAMD) and NCBI serves all of them.
A BioSample is looked up in two steps; esearch turns accessions into NCBI's record numbers, then
efetch returns the records. efetch can't take the accessions: it reads the digits as a record
number (SAMD00858625 -> record 858625, someone else's sample)
"""

import logging
import re
import xml.etree.ElementTree as ET

from .net import EUTILS_URL, download_text

log= logging.getLogger(__name__)

# ---------- Constants -----------

ESEARCH_URL= EUTILS_URL + "esearch.fcgi"
EFETCH_URL= EUTILS_URL + "efetch.fcgi"

# Accessions per request
BATCH= 100

# ---------- Main Function ----------

def get_biosamples(accessions):
    """{accession: {attribute: value}} for each BioSample found. An attribute uses NCBI's harmonized
    name when it has one and its own name if not.
    Each also has biosample_title, organism and description. Accessions not found are left out"""
    wanted= list(dict.fromkeys(accession for accession in accessions if accession))
    samples= {}

    for start in range(0, len(wanted), BATCH):
        batch= wanted[start:start + BATCH]
        ids= record_numbers(batch)

        if not ids:
            continue
    
        text= download_text(EFETCH_URL, {"db": "biosample", "id": ",".join(ids)})

        # A search for an accession can also find samples that mention it, so only wanted ones are kept
        for accession, sample in read_biosamples(text).items():
            if accession in batch:
                samples[accession]= sample
        
    missing= [accession for accession in wanted if accession not in samples]

    if missing:
        more= "..." if len(missing)> 5 else ""
        log.info(f"    no BioSample record for {len(missing)} samples ({', '.join(missing[:5])}{more})")

    return samples

# ---------- Helper Functions ------------

def record_numbers(accessions):
    """NCBI's record numbers for BioSample accessions: ['SAMD00858625'] -> ['57486554']"""
    text= download_text(ESEARCH_URL, {"db": "biosample", "term": " OR ".join(accessions), "retmax": 10000})
    return re.findall(r"<Id>(\d+)</Id>", text)

def read_biosamples(text):
    """{accession: {attribute: value}} from efetch's BioSampleSet XML"""
    try:
        root= ET.fromstring(text)
    except ET.ParseError as error:
        raise RuntimeError(f"NCBI's BioSample anser couldn't be read ({error})") from error

    samples= {}

    for record in root.iter("BioSample"):
        organism= record.find("Description/Organism")
        sample= {
            "biosample_title": record.findtext("Description/Title", ""),
            "organism": organism.get("taxonomy_name", "") if organism is not None else "",
            "description": " ".join(record.findtext("Description/Comment/Paragraph", "").split()),
        }

        for attribute in record.iter("Attribute"):
            name= attribute.get("harmonized_name") or attribute.get("attribute_name", "")
            value= (attribute.text or "").strip()

            # The frist value for a name is kept
            if name and value:
                sample.setdefault(name, value)

        samples[record.get("accession", "")]= sample
    
    return samples