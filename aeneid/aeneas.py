"""Download run-level metadata for any study

For each study, <study>_complete_metadata.tsv has one row per sequencing run with:
    - The run's archive details (layout, platform, read counts, etc..)
    - What each sample is: the GEO sample fields for a GSE, its BioSample attributes otherwise
    - The study's title and PubMed ID (series_title, series_pubmed_id)
    - FASTQ download links from ENA

Each kind of study has its own route:
    GSE          runs from the SRA run table, samples and title from GEO
    E-MTAB-      runs from ENA by the archive study its ArrayExpress record links to
    E-GEAD-      runs from ENA by the runs its GEA entry lists
    SRP/ERP/DRP  runs from ENA by the archive study, also gives the title

Used by 'aeneid fetch' and 'aeneid build --fetch'
"""

import csv
import logging

from .sources import arrayexpress, gea, geo
from .sources.biosample import get_biosamples
from .sources.ena import (
    FASTQ_FIELDS,
    as_run,
    get_fastq_links,
    runs_by_accession,
    search_runs,
)
from .studies import (
    ARRAYEXPRESS,
    DBGAP_PREFIX,
    GEA,
    GEO,
    kind_of,
    tsv_path,
    write_messages,
)

log= logging.getLogger(__name__)

# ----------  Main Functions  -----------

def pull_studies(studies, out_dir):
    """Pull every study in the list into out_dir and return the ones saved.
    A GEO superseries has no samples of its own, so it's not saved: its subseries are added to
    the end of the list instead. message.txt says this"""
    out_dir.mkdir(parents= True, exist_ok= True)
    queue= list(studies)
    ready= []
    failed= []
    messages= []

    try:
        # A queue can grow while looping
        for number, study in enumerate(queue, start= 1):
            log.info(f"\n[{number}/{len(queue)}] {study}")

            try:
                series= None

                if kind_of(study)== GEO:
                    series= geo.get_series(study)
                    parts= geo.subseries_of(series)

                    if parts:
                        new= [part for part in parts if part not in queue]
                        queue.extend(new)
                        messages.append(superseries_message(study, parts, new))
                        log.info(f"   SuperSeries: pulling its SubSeries instead ({', '.join(parts)})")
                        continue

                pull_one(study, out_dir, series)
                ready.append(study)

            except (OSError, RuntimeError, csv.Error) as error:
                log.info(f"    FAILED: {error}")
                failed.append(f"{study}\t{error}")

    finally:
        # Also when Stop is pressed partway: what failed so far, and the notes, are still written
        log.info(f"\nDone: {len(ready)} studies saved in {out_dir}")

        if failed:
            (out_dir/ "failed.txt").write_text("\n".join(failed) + "\n", encoding= "utf-8")
            log.info("Studies that failed are in failed.txt")

        if write_messages(out_dir, "fetch", messages):
            log.info(f"Notes (not failures) are in {out_dir/ 'message.txt'}")

    return ready

def pull_one(study, out_dir, series= None):
    """Download everything for one study adn write it to <study>_complete_metadata.tsv
    sReturns the number of runs. series: a GSE's series record, when it's already been downloaded"""
    kind= kind_of(study)

    if kind== GEO:
        rows= geo_rows(study, series or geo.get_series(study))
    elif kind== ARRAYEXPRESS:
        rows= arrayexpress_rows(study)
    elif kind== GEA:
        rows= gea_rows(study)
    else:
        rows= archive_rows(study)

    out_file= tsv_path(out_dir, study)
    write_rows(rows, out_file)
    log.info(f"    saved {out_file.name}")
    return len(rows)

# ----------      Routes      -----------

def geo_rows(gse, series):
    """A GSE's runs from the SRA run table, each with tis GEO sample's fields"""
    samples= geo.get_samples(gse)
    log.info(f"     {len(samples)} samples in GEO")

    runs= geo.get_runs(series, samples)
    log.info(f"    {len(runs)} runs in SRA")

    if not runs:
        raise RuntimeError("No SRA runs found")

    sample_by_srx= {sample["SRX_from_geo"]: sample for sample in samples}
    fastq= get_fastq_links(runs)
    extra= {"series_title": geo.first(series, "Series_title"),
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

    return rows

def arrayexpress_rows(study):
    """An E-MTAB study's runs, found by the archive study its record links to (ERP144790)"""
    record= arrayexpress.get_study(study)

    if not record["archive_studies"]:
        raise RuntimeError("ArrayExpress links no archive study, so there are no runs to fetch")

    runs= []

    for archive in record["archive_studies"]:
        runs.extend(search_runs(f'secondary_study_accession="{archive}"'))

    return archive_run_rows(runs, record["title"], record["pubmed_id"])

def gea_rows(study):
    """An E-GEAD study's runs, found by the runs its entry lists (a Japanese run dosent name its E-GEAD)"""
    record= gea.get_study(study)

    if not record["runs"]:
        raise RuntimeError("GEA lists no public runs for this study")

    return archive_run_rows(runs_by_accession(record["runs"]), record["title"], record["pubmed_id"])

def archive_rows(study):
    """An archive study's runs (SRP, ERP, OR DRP). With no write-up, the archive study's own title is used"""
    runs= search_runs(f'secondary_study_accession="{study}"')
    title= runs[0]["study_title"] if runs else ""
    return archive_run_rows(runs, title, "")
 
# ---------- Helper Functions -----------

def archive_run_rows(runs, title, pubmed_id):
    """Rows for runs from ENA, with the SRA run table's column names and each sample's BioSample attributes. 
    Title and pubmed_id are the write-up's, written as series_title and series_pubmed_id"""
    log.info(f"    {len(runs)} runs in ENA")
 
    if not runs:
        raise RuntimeError("No archive runs found")
 
    controlled= sorted({run["study_alias"] for run in runs if run["study_alias"].lower().startswith(DBGAP_PREFIX)})
 
    if controlled:
        raise RuntimeError(f"controlled access (dbGaP {', '.join(controlled)}), left out")
 
    runs= [as_run(run) for run in runs]
    samples= get_biosamples(run["BioSample"] for run in runs)
    log.info(f"    {len(samples)} samples in BioSample")
    extra= {"series_title": title, "series_pubmed_id": pubmed_id}
    rows= []
 
    for run in runs:
        sample= samples.get(run["BioSample"], {})
        row= {"SRR": run["Run"], "SRX": run["Experiment"]}
        row.update({key: value for key, value in run.items() if key != "Run" and key not in FASTQ_FIELDS})
        row["title"]= run["sample_title"] or sample.get("biosample_title", "")
        row["organism"]= sample.get("organism") or run["ScientificName"]
 
        # Named the way GEO characteristics are ('organism part' -> 'organism.part'). A BioSample
        # value fills a column the run left blank (cell_line), but never replaces one
        for name, value in sample.items():
            name= geo.column_name(name)
 
            if not row.get(name):
                row[name]= value
 
        row.update(extra)
        # Blank when ENA made no FASTQ files (10x runs)
        row.update({field: run.get(field, "") for field in FASTQ_FIELDS})
        rows.append(row)
 
    return rows

def write_rows(rows, out_file):
    """Write the rows as a .tsv, with every column any row has, in the order first seen"""
    columns= list(dict.fromkeys(key for row in rows for key in row))

    # \n lets the csv module control line ending (without it windows gets blank lines)
    with open(out_file, "w", newline= "", encoding= "utf-8") as handle:
        # restval fills in columns a row dosen't have
        writer= csv.DictWriter(handle, fieldnames= columns, delimiter= "\t", restval= "")
        writer.writeheader()
        writer.writerows(rows)

def superseries_message(gse, parts, new):
    message= f"{gse}: not added, SuperSeries of {', '.join(parts)}."

    if new:
        message += f" Pulled {', '.join(new)}"

    already= [part for part in parts if part not in new]

    if already:
        message += f" ({', '.join(already)} {'was' if len(already)== 1 else 'were'} already on the list)"

    return message