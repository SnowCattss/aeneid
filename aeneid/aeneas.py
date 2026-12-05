"""Download run-level metadata for GEO series, following the R package dante.

For each GSE, GSExxxxx_complete_metadata.tsv has one row per sequencing run (SRR) with:
    - The SRA run table (layout, platform, read counts, ...)
    - The GEO sample fields (GSM, title, source, organism, characteristics)
    - A few GEO fields (treatment and growth protocol, description, the series PubMed ID)
    - FASTQ download links from ENA

Used by 'aeneid fetch' and 'aeneid build --fetch'
"""

import csv
import io
import logging
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from .gse import tsv_path, write_messages

log= logging.getLogger(__name__)

# ---------- Constants ----------

GEO_URL= "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi"
RUNINFO_URL= "https://trace.ncbi.nlm.nih.gov/Traces/sra-db-be/runinfo"
EUTILS_URL= "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
ENA_URL= "https://www.ebi.ac.uk/ena/portal/api/filereport"
FASTQ_FIELDS= ("fastq_ftp", "fastq_aspera", "fastq_md5")
ENA_FIELDS= ",".join(("run_accession",) + FASTQ_FIELDS)

# NCBI allows 3 requests per second without an API key
PAUSE_SECONDS= 0.4

# ---------- Classes ----------
class CertificateError(Exception):
    """Python can't check the server's certificate. Every download would fail, so the run stops"""


# ---------- Main Functions ----------

def pull_studies(gses, out_dir):
    """Pull every GSE in list into out_dir andreturn the ones saved.
    A superseries has no samples of its own, so it's not saved: its subseries are added to
    the end of the list instead. message.txt says this"""
    out_dir.mkdir(parents= True, exist_ok= True)
    queue= list(gses)
    ready= []
    failed= []
    messages= []

    # queue can grow while looping
    for number, gse in enumerate(queue, start= 1):
        log.info(f"\n[{number}/{len(queue)}] {gse}")

        try:
            series= get_series(gse)
            parts= subseries_of(series)

            if parts:
                new= [part for part in parts if part not in queue]
                queue.extend(new)
                messages.append(superseries_message(gse, parts, new))
                log.info(f"   SuperSeries: pulling its SubSeries instead ({', '.join(parts)})")
                continue
        
            pull_one(gse, out_dir, series)
            ready.append(gse)
    
        except (OSError, RuntimeError, csv.Error) as error:
            log.info(f"    FAILED: {error}")
            failed.append(f"{gse}\t{error}")

    log.info(f"\nDone: {len(ready)} studies saved in {out_dir}")

    if failed:
        (out_dir/ "failed.txt").write_text("\n".join(failed) + "\n", encoding= "utf-8")
        log.info("GSE's that failed are in failed.txt")

    if write_messages(out_dir, "fetch", messages):
        log.info(f"Notes (not failures) are in {out_dir/ 'message.txt'}")

    return ready

def pull_one(gse, out_dir, series= None):
    """Download everything for one GSE adn write it to GSExxxxx_complete_metadata.tsv
    series can be passed in when it's already been downloaded"""
    series= series or get_series(gse)
    samples= get_samples(gse)
    log.info(f"    {len(samples)} samlpes in GEO")

    runs= get_runs(series, samples)
    log.info(f"    {len(runs)} runs in SRA")

    if not runs:
        raise RuntimeError("No SRA runs found")

    sample_by_srx= {sample["SRX_from_geo"]: sample for sample in samples}
    fastq= get_fastq_links(runs)
    extra= {"series_title": first(series, "Series_title"),
            "series_pubmed_id": ";".join(series.get("Series_pubmed_id", []))}
    rows= []

    for run in runs:
        row= {"SRR": run["Run"], "SRX": run.get("Experiment", "")}
        row.update({key: value for key, value in run.items() if key != "Run"})
        row.update(sample_by_srx.get(row["SRX"], {}))
        row.update(extra)
        links= fastq.get(row["SRR"], {})
        row.update({field: links.get(field, "") for field in FASTQ_FIELDS})
        rows.append(row)

    # Every column any row has, in the order first seen
    columns= list(dict.fromkeys(key for row in rows for key in row))
    out_file= tsv_path(out_dir, gse)

    # newline="" lets the csv module control line endings (without it Windows gets blank lines)
    with open(out_file, "w", newline= "", encoding= "utf-8") as handle:
        # restval fills in columns a row doesn't have
        writer= csv.DictWriter(handle, fieldnames= columns, delimiter= "\t", restval= "")
        writer.writeheader()
        writer.writerows(rows)

    log.info(f"    saved {out_file.name}")
    return len(rows)

# ---------- Main Functions ----------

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

def superseries_message(gse, parts, new):
    """'GSE10: not added, SuperSeries of GSE1, GSE2. Pulled GSE2 (GSE1 was already on the list)'"""
    message= f"{gse}: not added, SuperSeries of {', '.join(parts)}."

    if new:
        message+= f" Pulled {', '.join(new)}"

    already= [part for part in parts if part not in new]

    if already:
        message+= f" ({', '.join(already)} {'was' if len(already)== 1 else 'were'} already on the list)"

    return message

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

def first(record, field):
    """First value of a field or ''"""
    values= record.get(field, [])
    return values[0] if values else ""

def joined(record, field):
    """Join values of a field into one string"""
    return " ".join(record.get(field, []))

def column_name(key):
    """Turn a characteristic label into a column name: 'cell line' -> 'cell.line'"""
    return re.sub(r"[^A-Za-z0-9_.]", ".", key.strip())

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

def get_runs_for(accession): 
    """SRA run table for an SRP or SRX. Falls back to E-utilities if the direct lookup fails"""
    try:
        runs= read_runinfo(download_text(RUNINFO_URL, {"acc": accession}))

        if runs:
            return runs
        
    except (urllib.error.URLError, RuntimeError) as error:
        log.info(f"     Direct SRA lookup field for {accession} ({error}), trying E-utilities")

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

def get_fastq_links(runs):
    """{SRR: {fastq_ftp, fastq_aspera, fastq_md5}} from ENA.
    One request per SRA study, then one per run only for runs still missing"""    
    links= {}
    
    for study in sorted({run.get("SRAStudy", "") for run in runs} - {""}):
        add_ena_links(links,study)

    for run in runs:
        if run["Run"] not in links:
            add_ena_links(links, run["Run"])
    
    return links

def add_ena_links(links, accession):
    """Ask ENA for the FASTQ links of a study or run and add them to links"""
    try:
        text= download_text(ENA_URL, {"accession": accession, "result": "read_run", "format": "tsv", "fields": ENA_FIELDS})
    except (OSError, RuntimeError) as error:
        log.info(f"  no ENA links for {accession} ({error})")
        return
    for row in csv.DictReader(io.StringIO(text), delimiter= "\t"):
        links[row.get("run_accession") or accession]= row

def download_text(url, params, tries= 3):
    """Download a page as text. Busy servers, dropped connections and timeouts are retried"""
    full_url= url + "?" + urllib.parse.urlencode(params)
    request= urllib.request.Request(full_url, headers= {"User-Agent": "aeneid"})
    problem= ""

    for attempt in range(1, tries + 1):
        time.sleep(PAUSE_SECONDS)

        try:
            # with closes the connection at the end of the block
            with urllib.request.urlopen(request, timeout= 30) as response:
                return response.read().decode("utf-8", errors= "replace")

        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise                       # 404 and the like won't change on a retry
            problem= f"server busy ({error.code})"

        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise CertificateError("Certificate error. See the README") from error
            problem= f"connection problem ({error.reason})"

        except socket.timeout:
            # Server connected but stopped answering
            problem= "timed out"

        if attempt < tries:
            log.info(f"    {problem}, retrying...")
            time.sleep(2 * attempt)

    raise RuntimeError(f"gave up after {tries} tries, {problem}: {full_url}")