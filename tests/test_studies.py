import pytest

from aeneid.studies import (
    clean_study,
    kind_of,
    link_for,
    study_list,
    tsv_path,
    write_messages,
)


@pytest.mark.parametrize("text, expected", [
    ("GSE172299", "GSE172299"),   # already clean
    ("172299", "GSE172299"),      # a bare number is a GSE
    (" gse123", "GSE123"),        # space & lower fixed
    (172299, "GSE172299"),        # number changed to string
    ("e-mtab-12595", "E-MTAB-12595"),
    ("E-GEAD-893", "E-GEAD-893"),
    ("drp005677", "DRP005677"),
    ("GSM123", ""),               # sample number, not a study
    ("SRR123", ""),               # run number, not a study
    ("GSE12a", ""),               # letters after number
    ("",""),                      # nothing
])
def test_clean_study(text, expected):
    assert clean_study(text)== expected

@pytest.mark.parametrize("study, kind", [
    ("GSE1", "GEO"), ("E-MTAB-1", "ArrayExpress"), ("E-GEAD-1", "GEA"),
    ("SRP1", "Archive"), ("ERP1", "Archive"), ("DRP1", "Archive"), ("PRJNA1", ""),
])
def test_kind_of(study, kind):
    assert kind_of(study)== kind

def test_link_for():
    assert link_for("GSE1").endswith("acc=GSE1")
    assert link_for("ERP144790")== "https://www.ebi.ac.uk/ena/browser/view/ERP144790"
    assert link_for("SRR1") is None

def test_study_order():
    #keeps order and drops repeats
    assert study_list(["GSE3", "1", "GSE3", "E-MTAB-2"])== ["GSE3", "GSE1", "E-MTAB-2"]

def test_study_bad():
    #stops on a bad number
    with pytest.raises(ValueError, match= "isn't a study number"):
        study_list(["GSE1", "GSM2"])

def test_study_separator(tmp_path):
    #reads every separator in a file
    list_file= tmp_path/ "list.txt"
    list_file.write_text("GSE172299;172335\nGSE1, E-GEAD-893, DRP005677\n\n", encoding= "utf-8")

    assert study_list(study_file= list_file)== ["GSE172299", "GSE172335", "GSE1", "E-GEAD-893", "DRP005677"]

def test_study_skip_bad(tmp_path, caplog):
    #skips bad lines and says so
    list_file= tmp_path/ "list.txt"
    list_file.write_text("GSE1\nGSM2\n", encoding= "utf-8")

    assert study_list(study_file= list_file)== ["GSE1"]
    assert "Skipping 'GSM2'" in caplog.text

def test_study_joins(tmp_path):
    #Joining typed numbers and a file
    list_file= tmp_path/ "list.txt"
    list_file.write_text("GSE2\nGSE1\n", encoding= "utf-8")

    assert study_list(["GSE1"], list_file)== ["GSE1", "GSE2"]

def test_study_missing(tmp_path):
    # missing file error
    with pytest.raises(FileNotFoundError):
        study_list(study_file= tmp_path/ "nope.txt")

def test_tsv_name(tmp_path):
    #tsv file name, fetch & build share
    assert tsv_path(tmp_path, "E-MTAB-1")== tmp_path/ "E-MTAB-1_complete_metadata.tsv"

def test_messages(tmp_path):
    #Messages are added under a heading
    write_messages(tmp_path, "fetch", ["GSE1: first"])
    write_messages(tmp_path, "build", ["GSE2: second"])
    text= (tmp_path / "message.txt").read_text(encoding= "utf-8")

    assert "fetch\nGSE1: first" in text
    assert "build\nGSE2: second" in text          # the first run's note is still there


def test_no_messages(tmp_path):
    # No messages means no file
    assert write_messages(tmp_path, "build", []) is None
    assert not (tmp_path / "message.txt").exists()
