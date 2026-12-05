"""Tests for aeneas, without the internet.

download_text is swapped for a fake that returns saved text, so these tests
check how aeneas reads GEO, SRA and ENA answers
"""

import csv
import ssl
import urllib.error

import pytest

from aeneid import aeneas
from aeneid.reader import read_tsv_folder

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
    if url == aeneas.GEO_URL:
        return SERIES_SOFT if params["targ"] == "self" else SAMPLES_SOFT
    if url == aeneas.RUNINFO_URL:
        return RUNINFO
    if url == aeneas.ENA_URL:
        return ENA
    raise AssertionError(f"unexpected download: {url}")


# ---------- reading GEO's text ----------

def test_parse_soft():
    # Splits records and keeps repeated lines
    records= aeneas.parse_soft(SAMPLES_SOFT)

    assert [record["_id"] for record in records] == ["GSM1", "GSM2"]
    assert records[0]["Sample_characteristics_ch1"] == ["cell line: HeLa", "treatment: DMSO", "female"]


def test_first_and_joined():
    record= {"Sample_treatment_protocol_ch1": ["Cells were treated", "for 24 h."]}

    assert aeneas.first(record, "Sample_treatment_protocol_ch1") == "Cells were treated"
    assert aeneas.joined(record, "Sample_treatment_protocol_ch1") == "Cells were treated for 24 h."
    assert aeneas.first(record, "missing") == ""


def test_column_name():
    # Column name should match dante
    assert aeneas.column_name("cell line") == "cell.line"
    assert aeneas.column_name(" time point (h) ") == "time.point..h."


def test_get_samples(monkeypatch):
    # Samples turns char into columns
    monkeypatch.setattr(aeneas, "download_text", fake_download)
    sample= aeneas.get_samples("GSE1")[0]

    assert sample["cell.line"] == "HeLa"
    assert sample["treatment"] == "DMSO"
    assert sample["characteristic_3"] == "female"   # a line with no "label:"
    assert sample["SRX_from_geo"] == "SRX1"
    assert sample["treatment_protocol"] == "Cells were treated for 24 h."


# ---------- SRA ----------

def test_read():
    # read runinfo drops repeaded header lines
    text= RUNINFO + "Run,Experiment,LibraryStrategy,LibraryLayout,SRAStudy\n"
    assert [row["Run"] for row in aeneas.read_runinfo(text)] == ["SRR1", "SRR2", "SRR3"]


def test_get_runs(monkeypatch):
    # Kepps only this series runs 
    monkeypatch.setattr(aeneas, "download_text", fake_download)
    series= aeneas.get_series("GSE1")
    samples= aeneas.get_samples("GSE1")

    runs= aeneas.get_runs(series, samples)

    assert sorted(run["Run"] for run in runs) == ["SRR1", "SRR2"]   # SRR3 is another series'


# ---------- ENA ----------

def test_links_one(monkeypatch):
    # One request per study_one_request_per_study
    asked= []

    def counting_download(url, params, tries= 3):
        asked.append(params.get("accession"))
        return fake_download(url, params)

    monkeypatch.setattr(aeneas, "download_text", counting_download)
    runs= [{"Run": "SRR1", "SRAStudy": "SRP1"}, {"Run": "SRR2", "SRAStudy": "SRP1"}]
    links= aeneas.get_fastq_links(runs)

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

    monkeypatch.setattr(aeneas, "download_text", study_fails)
    links= aeneas.get_fastq_links([{"Run": "SRR1", "SRAStudy": "SRP1"}, {"Run": "SRR2", "SRAStudy": "SRP1"}])

    assert asked == ["SRP1", "SRR1", "SRR2"]
    assert links["SRR1"]["fastq_ftp"] == "ftp/SRR1"


# ---------- the whole download ----------

def test_pull_one_writes(monkeypatch, tmp_path):
    # A tsv that build can read
    monkeypatch.setattr(aeneas, "download_text", fake_download)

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

    monkeypatch.setattr(aeneas, "download_text", counting_download)
    series= aeneas.parse_soft(SERIES_SOFT)[0]

    aeneas.pull_one("GSE1", tmp_path, series)

    assert "self" not in asked

def test_failed(monkeypatch, tmp_path):
    # Goes into failed.txt
    def nothing(url, params, tries= 3):
        return ""

    monkeypatch.setattr(aeneas, "download_text", nothing)
    aeneas.pull_studies(["GSE1"], tmp_path)

    assert (tmp_path / "failed.txt").read_text(encoding= "utf-8").startswith("GSE1\t")

# ---------- SuperSeries ----------

SUPER_SOFT= """^SERIES = GSE10
!Series_title = The whole paper
!Series_relation = SuperSeries of: GSE1
!Series_relation = SuperSeries of: GSE2
"""


def test_subseries_of_lists_the_parts():
    series= aeneas.parse_soft(SUPER_SOFT)[0]

    assert aeneas.subseries_of(series) == ["GSE1", "GSE2"]
    assert aeneas.subseries_of(aeneas.parse_soft(SERIES_SOFT)[0]) == []


def test_superseries_swapped(monkeypatch, tmp_path):
    # Superseries swapped for its subseries
    def download(url, params, tries= 3):
        if url == aeneas.GEO_URL and params["acc"] == "GSE10" and params["targ"] == "self":
            return SUPER_SOFT
        if url == aeneas.GEO_URL and params["acc"] == "GSE2" and params["targ"] == "self":
            return ""                        # GSE2 fails, to check it's still reported
        return fake_download(url, params)

    monkeypatch.setattr(aeneas, "download_text", download)

    ready= aeneas.pull_studies(["GSE10"], tmp_path)

    assert ready == ["GSE1"]                                      # the SubSeries, not the SuperSeries
    assert not (tmp_path / "GSE10_complete_metadata.tsv").exists()
    assert (tmp_path / "GSE1_complete_metadata.tsv").exists()
    assert "GSE10: not added, SuperSeries of GSE1, GSE2. Pulled GSE1, GSE2" in (tmp_path / "message.txt").read_text(encoding= "utf-8")
    assert (tmp_path / "failed.txt").read_text(encoding= "utf-8").startswith("GSE2\t")


def test_subseries_already(monkeypatch, tmp_path):
    # If a subseres is already on the list it shouldn't be pulled again
    def download(url, params, tries= 3):
        if url == aeneas.GEO_URL and params["acc"] == "GSE10" and params["targ"] == "self":
            return SUPER_SOFT
        return fake_download(url, params)

    monkeypatch.setattr(aeneas, "download_text", download)

    ready= aeneas.pull_studies(["GSE1", "GSE10"], tmp_path)

    assert ready == ["GSE1", "GSE2"]
    assert "Pulled GSE2 (GSE1 was already on the list)" in (tmp_path / "message.txt").read_text(encoding= "utf-8")

def test_connection_problem(monkeypatch, tmp_path):
    # Connection issues go into failed.txt
    def offline(url, params, tries= 3):
        raise urllib.error.URLError("no internet")

    monkeypatch.setattr(aeneas, "download_text", offline)
    aeneas.pull_studies(["GSE1"], tmp_path)

    assert "no internet" in (tmp_path / "failed.txt").read_text(encoding= "utf-8")


def test_bug_notfail(monkeypatch, tmp_path):
    # A bug from the code should not be in failed.txt
    def broken(url, params, tries= 3):
        raise KeyError("Run")               # what a coding mistake looks like

    monkeypatch.setattr(aeneas, "download_text", broken)

    with pytest.raises(KeyError):
        aeneas.pull_studies(["GSE1"], tmp_path)
    
def test_certificate_problem_stops(monkeypatch):
    # A certificate problem would fail every download, so it isn't retried or put in failed.txt
    def bad_certificate(request, timeout):
        raise urllib.error.URLError(ssl.SSLError("certificate verify failed"))

    monkeypatch.setattr(aeneas.urllib.request, "urlopen", bad_certificate)
    monkeypatch.setattr(aeneas, "PAUSE_SECONDS", 0)

    with pytest.raises(aeneas.CertificateError):
        aeneas.download_text(aeneas.GEO_URL, {"acc": "GSE1"})

# ---------- Responces ----------
class FakeResponse:
    """What urlopen gives back: something with read(), used in a with block"""
    def __init__(self, text):
        self.text= text

    def read(self):
        return self.text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return False


def no_wait(seconds):
    """Stand-in for time.sleep, so retry tests don't really wait"""


def test_retries_then_works(monkeypatch):
    # A dropped connection is retried, and the next try's answer is used
    answers= [urllib.error.URLError("connection reset"), FakeResponse("hello")]

    def flaky(request, timeout):
        answer= answers.pop(0)

        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(aeneas.urllib.request, "urlopen", flaky)
    monkeypatch.setattr(aeneas.time, "sleep", no_wait)

    assert aeneas.download_text(aeneas.GEO_URL, {"acc": "GSE1"}) == "hello"


def test_gives_up_after_three_tries(monkeypatch):
    tries= []

    def always_down(request, timeout):
        tries.append(1)
        raise urllib.error.URLError("no internet")

    monkeypatch.setattr(aeneas.urllib.request, "urlopen", always_down)
    monkeypatch.setattr(aeneas.time, "sleep", no_wait)

    with pytest.raises(RuntimeError, match= "gave up after 3 tries"):
        aeneas.download_text(aeneas.GEO_URL, {"acc": "GSE1"})

    assert len(tries) == 3