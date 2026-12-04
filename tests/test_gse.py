import pytest

from aeneid.gse import clean_gse, gse_list, tsv_path, write_messages


@pytest.mark.parametrize("text, expected", [
    ("GSE172299", "GSE172299"),   # already clean
    ("172299", "GSE172299"),      # bare get GSE added
    (" gse123", "GSE123"),        # space & lower fixed
    (172299, "GSE172299"),        # number changed to string
    ("GSM123", ""),               # sample number, not series
    ("GSE12a", ""),               # letters after number
    ("",""),                      # nothing
])

def test_clean_gse(text, expected):
    assert clean_gse(text)== expected

def test_gse_order():
    #keeps order and drops repeats
    assert gse_list(["GSE3", "1", "GSE3", "2"])== ["GSE3", "GSE1", "GSE2"]

def test_gse_bad():
    #sops on a bad number
    with pytest.raises(ValueError, match= "isn't a GSE number"):
        gse_list(["GSE1", "GSM2"])

def test_gse_separator(tmp_path):
    #reads every separator in a file
    list_file= tmp_path/ "list.txt"
    list_file.write_text("GSE172299;172335\nGSE1, GSE2, GSE3\n\n", encoding= "utf-8")

    assert gse_list(gse_file= list_file)== ["GSE172299", "GSE172335", "GSE1", "GSE2", "GSE3"]

def test_gse_skip_bad(tmp_path, capsys):
    #skips bad lines and says so
    list_file= tmp_path/ "list.txt"
    list_file.write_text("GSE1\nGSM2\n", encoding= "utf-8")

    assert gse_list(gse_file= list_file)== ["GSE1"]
    assert "Skipping 'GSM2'" in capsys.readouterr().out

def test_gse_joins(tmp_path):
    #Joining typed numbers and a file
    list_file= tmp_path/ "list.txt"
    list_file.write_text("GSE2\nGSE1\n", encoding= "utf-8")

    assert gse_list(["GSE1"], list_file)== ["GSE1", "GSE2"]

def test_gse_missing(tmp_path):
    # missing file error
    with pytest.raises(FileNotFoundError):
        gse_list(gse_file= tmp_path/ "nope.txt")

def test_tsv_name(tmp_path):
    #tsv file name, fetch & build share
    assert tsv_path(tmp_path, "GSE1")== tmp_path/ "GSE1_complete_metadata.tsv"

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