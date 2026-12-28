"""GEO (NCBI): a series, its samples, and teh SRA runs they point to. 

GEO pages are read as SOFT text. the runs come from the SRA run table, with E-utilites as the fallback"""

import csv
import io
import logging
import re
import urllib.error

from .net import EUTILS_URL, download_text

log= logging.getLogger(__name__)

# --------- Constants ---------

GEO_URL= "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi"
RUNINFO_URL= "https://trace.ncbi.nlm.nih.gov/Traces/sra-db-be/runinfo"

# --------- Main Functions ----------


def get_series(gse):
    """Series record: title, pubmed ID, links to SRA"""
    text= download_text(GEO_URL, {"acc": gse, "targ": "self", "form": "text", "view": "brief"})
    records= parse_soft(text)
 
    if not records:
        raise RuntimeError("GEO returned nothing; check GSE number")
 
    return records[0]

def subseries_of(series):
    """The subseries a superseries is made of, or [] for a normal series"""
    parts= []

    for relation in series.get("Series_relation", []):
        parts.extend(re.findall(r"SuperSeries of:\s*(GSE\d+)", relation, flags= re.IGNORECASE))

    return parts

def get_samples(gse):
    """ One ditc per sample in series"""

    text= download_text(GEO_URL, {"acc": gse, "targ": "gsm", "form": "text", "view": "brief"})
    samples= []
 
    for record in parse_soft(text):
        sample= {
            "GSM": record["_id"],
            "title": first(record, "Sample_title"),
            "source_name": first(record, "Sample_source_name_ch1"),
            "organism": first(record, "Sample_organism_ch1"),
            "library_strategy_geo": first(record, "Sample_library_strategy"),
            "treatment_protocol": joined(record, "Sample_treatment_protocol_ch1"),
            "growth_protocol": joined(record, "Sample_growth_protocol_ch1"),
            "description": joined(record, "Sample_description"),
        }
 
        for number, line in enumerate(record.get("Sample_characteristics_ch1", []), start= 1):
 
            if ":" in line:
                key, value= line.split(":", 1)
                sample[column_name(key)]= value.strip()
 
            else:
                sample[f"characteristic_{number}"]= line.strip()
 
        sample["SRX_from_geo"]= ""
 
        for relation in record.get("Sample_relation", []):
            match= re.search(r"SRX\d+", relation)
 
            if match:
                sample["SRX_from_geo"]= match.group(0)
 
        samples.append(sample)
 
    return samples

def get_runs(series, samples):
    """Each SRR that belongs to this series (an SRA study can be shared by several series)"""
    wanted_srx= {s["SRX_from_geo"] for s in samples if s["SRX_from_geo"]}
    study_ids= set()
 
    for relation in series.get("Series_relation", []):
        study_ids.update(re.findall(r"SRP\d+", relation))
 
    runs= []
 
    for srp in sorted(study_ids):
        runs.extend(get_runs_for(srp))
 
    # Any of this series' samples the SRP lookup missed get looked up one by one
    have= {r.get("Experiment") for r in runs}
 
    for srx in sorted(wanted_srx - have):
        runs.extend(get_runs_for(srx))
 
    # Keep this series' runs, each once
    unique= {}
 
    for run in runs:
 
        if run.get("Experiment") in wanted_srx and run["Run"] not in unique:
            unique[run["Run"]]= run
 
    return list(unique.values())

def first(record, field):
    """First value of a field or ''"""
    values= record.get(field, [])
    return values[0] if values else ""

def column_name(key):
    """Turn a characteristic label into a column name: 'cell line' -> 'cell.line'"""
    return re.sub(r"[^A-Za-z0-9_.]", ".", key.strip())

# --------- Helper Functions --------

def parse_soft(text):
    """Split's GEO's SOFT text into records, one dict per series or sample.
    Lines that repeat (characteristics) are kept as a list """
    records= []
    current= None
 
    for line in text.splitlines():
 
        if line.startswith("^"):
            current= {"_id": line.split("=", 1)[-1].strip()}
            records.append(current)
 
        elif line.startswith("!") and current is not None and "=" in line:
            key, value= line[1:].split("=", 1)
            current.setdefault(key.strip(), []).append(value.strip())
 
    return records

def joined(record, field):
    """Join values of a field into one string"""
    return " ".join(record.get(field, []))

def get_runs_for(accession):
    """SRA run table for an SRP or SRX. Falls back to E-utilities if the direct lookup fails"""
    try:
        runs= read_runinfo(download_text(RUNINFO_URL, {"acc": accession}))
 
        if runs:
            return runs
 
    except (urllib.error.URLError, RuntimeError) as error:
        log.info(f"     Direct SRA lookup failed for {accession} ({error}), trying E-utilities")
 
    found= download_text(EUTILS_URL + "esearch.fcgi",
                          {"db": "sra", "term": accession, "retmax": 10000})
 
    ids= re.findall(r"<Id>(\d+)</Id>", found)
 
    if not ids:
        return []
 
    text= download_text(EUTILS_URL + "efetch.fcgi",
                        {"db": "sra", "id": ",".join(ids), "rettype": "runinfo", "retmode": "text"})
    return read_runinfo(text)

def read_runinfo(text):
    """The SRA run table comes back as CSV, sometimes with the header repeated. Returns a list of dicts"""
    rows= list(csv.DictReader(io.StringIO(text)))
 
    return [row for row in rows if row.get("Run") and row.get("Run") != "Run"]
