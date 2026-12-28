import shutil

import pytest

from aeneid.workbook.reader import read_tsv_folder


def test_reads_study(data_dir):
    studies, problems= read_tsv_folder(data_dir)

    assert sorted(studies)== ["GSE146469", "GSE149106", "GSE190721"]
    assert len(studies["GSE149106"])== 8
    assert problems== []

def test_srr_row(data_dir):
    #tests each row is one run with it's srr
    studies, _= read_tsv_folder(data_dir)
    run= studies["GSE149106"][0]

    assert run["SRR"].startswith("SRR")
    assert run["GSM"].startswith("GSM")

def test_studies_skipped(data_dir):
    # Studies in workbook are skipped
    studies, _= read_tsv_folder(data_dir, skip_studies= {"GSE149106"})

    assert "GSE149106" not in studies
    assert len(studies)== 2

def test_only_listed(data_dir):
    # Only the studies listed are read
    studies, _= read_tsv_folder(data_dir, only_studies= {"GSE149106"})

    assert list(studies)== ["GSE149106"]

def test_every_kind_of_study(tmp_path):
    # Any study number in the file name is read
    for study in ("E-MTAB-1", "E-GEAD-2", "DRP3"):
        (tmp_path/ f"{study}_complete_metadata.tsv").write_text("SRR\tBioSample\nERR1\tSAMEA1\n", encoding= "utf-8")

    studies, problems= read_tsv_folder(tmp_path)

    assert sorted(studies)== ["DRP3", "E-GEAD-2", "E-MTAB-1"]
    assert problems== []

def test_missing_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_tsv_folder(tmp_path/ "nope")

def test_file_without_study(tmp_path):
    #file without a study number in its name is noted
    (tmp_path/ "notes.tsv").write_text("SRR\tGSM\nSRR1\tGSM1\n", encoding= "utf-8")
    studies, problems= read_tsv_folder(tmp_path)

    assert studies== {}
    assert "no study number in the file name" in problems[0]

def test_two_files(tmp_path, data_dir):
    original= data_dir/ "GSE149106_complete_metadata.tsv"
    shutil.copy(original, tmp_path/ original.name)
    shutil.copy(original, tmp_path/ "GSE149106_copy.tsv")

    studies, problems= read_tsv_folder(tmp_path)

    assert len(studies["GSE149106"])== 8
    assert "another file for GSE149106, 0 new runs" in problems[0]
