"""Tests for fetch (aeneas) and GEO reader (sources/geo.py), without the internet.

download_text is swapped for a fake that returns saved text, so these tests
check how GEO, SRA, and ENA answers are read and which route studies take
"""

import csv
import urllib.error

import pytest

from aeneid import aeneas
from aeneid.sources import ena, geo
from aeneid.workbook.reader import read_tsv_folder

# What GEO sends back
SERIES_SOFT= """^SERIES = GSE1
!Series_title = A small test study
!Series_pubmed_id = 12345
!Series_relation = SRA: https://www.ncbi.nlm.nih.gov/sra?term=SRP1
"""

SAMPLES_SOFT= """^SAMPLE = GSM1
!Sample_title = WT_rep1
!Sample_source_name_ch1 = HeLa cells
!Sample_organism_ch1 = Homo sapiens
!Sample_characteristics_ch1 = cell line: HeLa
!Sample_characteristics_ch1 = treatment: DMSO
!Sample_characteristics_ch1 = female
!Sample_treatment_protocol_ch1 = Cells were treated
!Sample_treatment_protocol_ch1 = for 24 h.
!Sample_relation = SRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX1
^SAMPLE = GSM2
!Sample_title = KO_rep1
!Sample_organism_ch1 = Homo sapiens
!Sample_characteristics_ch1 = cell line: HeLa
!Sample_relation = SRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX2
"""

# SRA run table
RUNINFO= """Run,Experiment,LibraryStrategy,LibraryLayout,SRAStudy
SRR1,SRX1,ATAC-seq,PAIRED,SRP1
SRR2,SRX2,ATAC-seq,PAIRED,SRP1
SRR3,SRX3,RNA-Seq,SINGLE,SRP1
"""

ENA= """run_accession\tfastq_ftp\tfastq_aspera\tfastq_md5
SRR1\tftp/SRR1_1.fastq.gz;ftp/SRR1_2.fastq.gz\taspera/SRR1\tmd5a;md5b
SRR2\tftp/SRR2_1.fastq.gz\taspera/SRR2\tmd5c
"""


def fake_download(url, params, tries= 3):
    """Stand-in for download_text: answer from the saved text above"""
    if url == geo.GEO_URL:
        return SERIES_SOFT if params["targ"] == "self" else SAMPLES_SOFT
    if url == geo.RUNINFO_URL:
        return RUNINFO
    if url.startswith(ena.PORTAL_URL):
        return ENA
    raise AssertionError(f"unexpected download: {url}")


def answer_with(monkeypatch, download):
    """GEO and ENA both answer with this download function"""
    monkeypatch.setattr(geo, "download_text", download)
    monkeypatch.setattr(ena, "download_text", download)


# ---------- reading GEO's text ----------

def test_parse_soft():
    # Splits records and keeps repeated lines
    records= geo.parse_soft(SAMPLES_SOFT)

    assert [record["_id"] for record in records] == ["GSM1", "GSM2"]
    assert records[0]["Sample_characteristics_ch1"] == ["cell line: HeLa", "treatment: DMSO", "female"]


def test_first_and_joined():
    record= {"Sample_treatment_protocol_ch1": ["Cells were treated", "for 24 h."]}

    assert geo.first(record, "Sample_treatment_protocol_ch1") == "Cells were treated"
    assert geo.joined(record, "Sample_treatment_protocol_ch1") == "Cells were treated for 24 h."
    assert geo.first(record, "missing") == ""


def test_column_name():
    # Column name should match dante
    assert geo.column_name("cell line") == "cell.line"
    assert geo.column_name(" time point (h) ") == "time.point..h."


def test_get_samples(monkeypatch):
    # Samples turns char into columns
    answer_with(monkeypatch, fake_download)
    sample= geo.get_samples("GSE1")[0]

    assert sample["cell.line"] == "HeLa"
    assert sample["treatment"] == "DMSO"
    assert sample["characteristic_3"] == "female"   # a line with no "label:"
    assert sample["SRX_from_geo"] == "SRX1"
    assert sample["treatment_protocol"] == "Cells were treated for 24 h."


# ---------- SRA ----------

def test_read():
    # read runinfo drops repeaded header lines
    text= RUNINFO + "Run,Experiment,LibraryStrategy,LibraryLayout,SRAStudy\n"
    assert [row["Run"] for row in geo.read_runinfo(text)] == ["SRR1", "SRR2", "SRR3"]


def test_get_runs(monkeypatch):
    # Kepps only this series runs
    answer_with(monkeypatch, fake_download)
    series= geo.get_series("GSE1")
    samples= geo.get_samples("GSE1")

    runs= geo.get_runs(series, samples)

    assert sorted(run["Run"] for run in runs) == ["SRR1", "SRR2"]   # SRR3 is another series'


# ---------- ENA ----------

def test_links_one(monkeypatch):
    # One request per study
    asked= []

    def counting_download(url, params, tries= 3):
        asked.append(params.get("accession"))
        return fake_download(url, params)

    answer_with(monkeypatch, counting_download)
    runs= [{"Run": "SRR1", "SRAStudy": "SRP1"}, {"Run": "SRR2", "SRAStudy": "SRP1"}]
    links= ena.get_fastq_links(runs)

    assert asked == ["SRP1"]
    assert links["SRR2"]["fastq_ftp"] == "ftp/SRR2_1.fastq.gz"


def test_fastq_fallback(monkeypatch):
    # Falls backs to one per run
    asked= []

    def study_fails(url, params, tries= 3):
        asked.append(params["accession"])
        if params["accession"].startswith("SRP"):
            raise OSError("ENA is down")
        return "run_accession\tfastq_ftp\n" + f"{params['accession']}\tftp/{params['accession']}\n"

    answer_with(monkeypatch, study_fails)
    links= ena.get_fastq_links([{"Run": "SRR1", "SRAStudy": "SRP1"}, {"Run": "SRR2", "SRAStudy": "SRP1"}])

    assert asked == ["SRP1", "SRR1", "SRR2"]
    assert links["SRR1"]["fastq_ftp"] == "ftp/SRR1"


def test_as_run():
    # ENA's names become the run table's; the rest keep ENA's
    assert ena.as_run({"run_accession": "DRR1", "library_strategy": "ATAC-seq", "cell_line": "K562"}) == \
        {"Run": "DRR1", "LibraryStrategy": "ATAC-seq", "cell_line": "K562"}


# ---------- the whole download, GEO ----------

def test_pull_one_writes(monkeypatch, tmp_path):
    # A tsv that build can read
    answer_with(monkeypatch, fake_download)

    count= aeneas.pull_one("GSE1", tmp_path)

    assert count == 2
    with open(tmp_path / "GSE1_complete_metadata.tsv", encoding= "utf-8") as handle:
        rows= list(csv.DictReader(handle, delimiter= "\t"))

    first= rows[0]
    assert (first["SRR"], first["GSM"], first["series_pubmed_id"]) == ("SRR1", "GSM1", "12345")
    assert first["fastq_md5"] == "md5a;md5b"

    # The between fetch and build: reader understands the file
    studies, problems= read_tsv_folder(tmp_path)
    assert len(studies["GSE1"]) == 2
    assert problems == []

def test_pull_one_uses_given(monkeypatch, tmp_path):
    # A series already downloaded isn't downloaded again
    asked= []

    def counting_download(url, params, tries= 3):
        asked.append(params.get("targ"))
        return fake_download(url, params)

    answer_with(monkeypatch, counting_download)
    series= geo.parse_soft(SERIES_SOFT)[0]

    aeneas.pull_one("GSE1", tmp_path, series)

    assert "self" not in asked

def test_failed(monkeypatch, tmp_path):
    # Goes into failed.txt
    def nothing(url, params, tries= 3):
        return ""

    answer_with(monkeypatch, nothing)
    aeneas.pull_studies(["GSE1"], tmp_path)

    assert (tmp_path / "failed.txt").read_text(encoding= "utf-8").startswith("GSE1\t")

# ---------- SuperSeries ----------

SUPER_SOFT= """^SERIES = GSE10
!Series_title = The whole paper
!Series_relation = SuperSeries of: GSE1
!Series_relation = SuperSeries of: GSE2
"""


def test_subseries_of_lists_the_parts():
    series= geo.parse_soft(SUPER_SOFT)[0]

    assert geo.subseries_of(series) == ["GSE1", "GSE2"]
    assert geo.subseries_of(geo.parse_soft(SERIES_SOFT)[0]) == []


def test_superseries_swapped(monkeypatch, tmp_path):
    # Superseries swapped for its subseries
    def download(url, params, tries= 3):
        if url == geo.GEO_URL and params["acc"] == "GSE10" and params["targ"] == "self":
            return SUPER_SOFT
        if url == geo.GEO_URL and params["acc"] == "GSE2" and params["targ"] == "self":
            return ""                        # GSE2 fails, to check it's still reported
        return fake_download(url, params)

    answer_with(monkeypatch, download)

    ready= aeneas.pull_studies(["GSE10"], tmp_path)

    assert ready == ["GSE1"]                                      # the SubSeries, not the SuperSeries
    assert not (tmp_path / "GSE10_complete_metadata.tsv").exists()
    assert (tmp_path / "GSE1_complete_metadata.tsv").exists()
    assert "GSE10: not added, SuperSeries of GSE1, GSE2. Pulled GSE1, GSE2" in (tmp_path / "message.txt").read_text(encoding= "utf-8")
    assert (tmp_path / "failed.txt").read_text(encoding= "utf-8").startswith("GSE2\t")


def test_subseries_already(monkeypatch, tmp_path):
    # If a subseres is already on the list it shouldn't be pulled again
    def download(url, params, tries= 3):
        if url == geo.GEO_URL and params["acc"] == "GSE10" and params["targ"] == "self":
            return SUPER_SOFT
        return fake_download(url, params)

    answer_with(monkeypatch, download)

    ready= aeneas.pull_studies(["GSE1", "GSE10"], tmp_path)

    assert ready == ["GSE1", "GSE2"]
    assert "Pulled GSE2 (GSE1 was already on the list)" in (tmp_path / "message.txt").read_text(encoding= "utf-8")

def test_connection_problem(monkeypatch, tmp_path):
    # Connection issues go into failed.txt
    def offline(url, params, tries= 3):
        raise urllib.error.URLError("no internet")

    answer_with(monkeypatch, offline)
    aeneas.pull_studies(["GSE1"], tmp_path)

    assert "no internet" in (tmp_path / "failed.txt").read_text(encoding= "utf-8")


def test_bug_notfail(monkeypatch, tmp_path):
    # A bug from the code should not be in failed.txt
    def broken(url, params, tries= 3):
        raise KeyError("Run")               # what a coding mistake looks like

    answer_with(monkeypatch, broken)

    with pytest.raises(KeyError):
        aeneas.pull_studies(["GSE1"], tmp_path)


# ---------- studies outside GEO ----------

def ena_run(accession, study, alias, **fields):
    """One run as ENA's run search returns it"""
    run= {name: "" for name in ena.RUN_FIELDS}
    run.update({"run_accession": accession, "experiment_accession": "X" + accession, "secondary_study_accession": study,
                "study_alias": alias, "study_title": f"{study} title", "sample_accession": "SAM" + accession,
                "library_strategy": "ATAC-seq", "scientific_name": "Homo sapiens",
                "fastq_ftp": f"ftp/{accession}_1.fastq.gz"})
    run.update(fields)
    return run


@pytest.fixture
def archive(monkeypatch):
    """ENA answers with the runs put in archive['runs']; BioSample says each sample is K562 from pleural effusion"""
    state= {"runs": [], "asked": []}

    def search_runs(query, fields= ena.RUN_FIELDS):
        state["asked"].append(query)
        return state["runs"]

    def biosamples(accessions):
        return {accession: {"biosample_title": "K562 knockout", "organism": "Homo sapiens", "cell_line": "K562",
                            "tissue": "pleural effusion", "organism part": "blood"} for accession in accessions}

    monkeypatch.setattr(aeneas, "search_runs", search_runs)
    monkeypatch.setattr(aeneas, "runs_by_accession", lambda accessions: search_runs(" OR ".join(accessions)))
    monkeypatch.setattr(aeneas, "get_biosamples", biosamples)
    return state


def read_rows(path):
    with open(path, encoding= "utf-8") as handle:
        return list(csv.DictReader(handle, delimiter= "\t"))


def test_archive_study(archive, tmp_path):
    # SRP/ERP/DRP: runs by the archive study, title from the runs, samples from BioSample
    archive["runs"]= [ena_run("DRR1", "DRP1", "DRP1", cell_line= ""), ena_run("DRR2", "DRP1", "DRP1", sample_title= "NT1")]

    assert aeneas.pull_one("DRP1", tmp_path) == 2

    first, second= read_rows(tmp_path / "DRP1_complete_metadata.tsv")
    assert archive["asked"] == ['secondary_study_accession="DRP1"']
    assert (first["SRR"], first["SRX"], first["SRAStudy"], first["BioSample"]) == ("DRR1", "XDRR1", "DRP1", "SAMDRR1")
    assert first["cell_line"] == "K562"                    # BioSample fills the run's blank
    assert first["organism.part"] == "blood"               # named like a GEO characteristic
    assert (first["title"], second["title"]) == ("K562 knockout", "NT1")
    assert (first["series_title"], first["series_pubmed_id"]) == ("DRP1 title", "")


def test_run_value_isnt_replaced(archive, tmp_path):
    # A BioSample value only fills a blank, it never replaces what the run says
    archive["runs"]= [ena_run("DRR1", "DRP1", "DRP1", cell_line= "LTED")]
    aeneas.pull_one("DRP1", tmp_path)

    assert read_rows(tmp_path / "DRP1_complete_metadata.tsv")[0]["cell_line"] == "LTED"


def test_arrayexpress_study(archive, monkeypatch, tmp_path):
    # E-MTAB: runs by the archive study its record links to, title and paper from the record
    monkeypatch.setattr(aeneas.arrayexpress, "get_study", lambda accession: {
        "title": "Placenta multiome", "description": "", "organism": "Homo sapiens", "pubmed_id": "111",
        "archive_studies": ["ERP1"]})
    archive["runs"]= [ena_run("ERR1", "ERP1", "E-MTAB-1", fastq_ftp= "")]

    aeneas.pull_one("E-MTAB-1", tmp_path)
    row= read_rows(tmp_path / "E-MTAB-1_complete_metadata.tsv")[0]

    assert archive["asked"] == ['secondary_study_accession="ERP1"']
    assert (row["series_title"], row["series_pubmed_id"]) == ("Placenta multiome", "111")
    assert row["fastq_ftp"] == ""                          # 10x runs have none, and that's fine


def test_gea_study(archive, monkeypatch, tmp_path):
    # E-GEAD: runs by the runs its entry lists
    monkeypatch.setattr(aeneas.gea, "get_study", lambda accession: {
        "title": "ZFP91 knockout", "description": "", "pubmed_id": "222", "runs": ["DRR1", "DRR2"]})
    archive["runs"]= [ena_run("DRR1", "DRP9", "PRJDB9"), ena_run("DRR2", "DRP9", "PRJDB9")]

    assert aeneas.pull_one("E-GEAD-1", tmp_path) == 2
    assert archive["asked"] == ["DRR1 OR DRR2"]
    assert read_rows(tmp_path / "E-GEAD-1_complete_metadata.tsv")[0]["series_title"] == "ZFP91 knockout"


def test_dbgap_left_out(archive, tmp_path):
    archive["runs"]= [ena_run("SRR1", "SRP1", "phs000159")]
    aeneas.pull_studies(["SRP1"], tmp_path)

    assert (tmp_path / "failed.txt").read_text(encoding= "utf-8") == "SRP1\tcontrolled access (dbGaP phs000159), left out\n"
    assert not (tmp_path / "SRP1_complete_metadata.tsv").exists()


def test_no_runs_in_failed(archive, tmp_path):
    # An archive study with no runs goes to failed.txt, and the other studies still run
    archive["runs"]= []
    aeneas.pull_studies(["SRP1"], tmp_path)

    assert (tmp_path / "failed.txt").read_text(encoding= "utf-8") == "SRP1\tNo archive runs found\n"


def test_gea_with_no_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(aeneas.gea, "get_study", lambda accession: {"title": "", "description": "", "pubmed_id": "", "runs": []})
    aeneas.pull_studies(["E-GEAD-1"], tmp_path)

    assert "GEA lists no public runs" in (tmp_path / "failed.txt").read_text(encoding= "utf-8")
