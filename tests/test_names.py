"""Tests for names.py, without the internet. The Cellosaurus answer is a saved copy
of THP-1 and two of its derived lines"""

import json

import pytest

from aeneid.search import names


@pytest.fixture
def cellosaurus(data_dir):
    """The saved Cellosaurus answer"""
    return json.loads((data_dir / "search" / "cellosaurus_THP-1.json").read_text(encoding= "utf-8"))


@pytest.fixture
def online(monkeypatch, cellosaurus):
    """Cellosaurus answers with the saved copy"""
    def answer(url, params, tries= 3):
        return json.dumps(cellosaurus)

    monkeypatch.setattr(names, "download_text", answer)


@pytest.fixture
def unreachable(monkeypatch):
    """Cellosaurus can't be reached"""
    def down(url, params, tries= 3):
        raise RuntimeError("gave up after 3 tries")

    monkeypatch.setattr(names, "download_text", down)


@pytest.mark.parametrize("name, expected", [
    ("THP-1", "thp1"), ("thp1", "thp1"), ("THP 1", "thp1"), ("MV-4-11", "mv411"),
])
def test_normalize(name, expected):
    assert names.normalize(name) == expected

# ---------- reading Cellosaurus ----------

def test_finds_line(cellosaurus):
    # Finds by offical name
    found= names.from_cellosaurus(cellosaurus, "cell_line", "THP-1")

    assert found.accession == "CVCL_0006"
    assert found.names["THP-1"] == names.OFFICIAL
    assert found.names["THP1"] == names.SYNONYM
    assert "Tohoku Hospital Pediatrics-1" in found.names


def test_official_name_wins(cellosaurus):
    # THP-1(NCI) is its own line, even though THP-1's entry is listed first
    assert names.from_cellosaurus(cellosaurus, "cell_line", "THP-1(NCI)").accession == "CVCL_0R25"


def test_any_spelling(cellosaurus):
    # Any spelling of the name finds
    assert names.from_cellosaurus(cellosaurus, "cell_line", "thp1").accession == "CVCL_0006"


def test_unknown_line_is_none(cellosaurus):
    assert names.from_cellosaurus(cellosaurus, "cell_line", "K-562") is None


def test_derived_lines_are_kept_apart(cellosaurus):
    found= names.from_cellosaurus(cellosaurus, "cell_line", "THP-1")

    assert "A-THP-1" in found.related
    assert "A-THP-1" not in found.names


def test_misspellings_are_their_own_kind():
    entry= {"name-list": [{"type": "identifier", "value": "HL-60"}],
            "accession-list": [{"value": "CVCL_0002"}],
            "comment-list": [{"category": "Misspelling", "value": "HL-6O; Note=Occasionally used"}]}

    found= names.from_cellosaurus({"Cellosaurus": {"cell-line-list": [entry]}}, "cell_line", "HL-60")

    assert found.names["HL-6O"] == names.MISSPELLING


# ---------- spelling variants ----------

def test_variants():
    found= names.Names("cell_line", "MV-4-11", names= {"MV-4-11": names.OFFICIAL})
    names.add_variants(found)

    assert {"MV411", "MV 4 11"} <= set(found.names)


def test_no_variants():
    # No variants for long names or misspellings
    found= names.Names("cell_line", "x", names= {"Tohoku Hospital Pediatrics-1": names.SYNONYM,
                                                 "HL-6O": names.MISSPELLING})
    names.add_variants(found)

    assert set(found.names) == {"Tohoku Hospital Pediatrics-1", "HL-6O"}


# ---------- get_names ----------

def test_get_names_saves_cellosaurus(online, tmp_path, settings):
    found= names.get_names("cell_line", "THP-1", tmp_path, settings)

    assert found.source == "Cellosaurus"
    assert {"THP1", "THP 1", "THPI"} <= set(found.names)
    assert (tmp_path / "names_cell_line_thp1.json").exists()


def test_settings_synonyms_are_added(online, tmp_path, settings):
    settings["synonyms"]= {"cell_line": {"THP-1": ["THP1 monocytes"]}}

    assert names.get_names("cell_line", "THP-1", tmp_path, settings).names["THP1 monocytes"] == names.YOURS


def test_unreachable_says_if_saved_copy(unreachable, tmp_path, settings):
    with pytest.raises(names.CellosaurusUnavailable) as error:
        names.get_names("cell_line", "THP-1", tmp_path, settings)

    assert error.value.cached is False


def test_offline_uses_saved_copy(online, tmp_path, settings, monkeypatch):
    names.get_names("cell_line", "THP-1", tmp_path, settings)       # saves it

    def down(url, params, tries= 3):
        raise RuntimeError("gave up after 3 tries")

    monkeypatch.setattr(names, "download_text", down)
    found= names.get_names("cell_line", "THP-1", tmp_path, settings, offline= True)

    assert found.source.startswith("saved Cellosaurus answer")
    assert "THPI" in found.names


def test_offline_without_saved_copy(tmp_path, settings):
    settings["synonyms"]= {"cell_line": {"THP-1": "THP1 monocytes"}}
    found= names.get_names("cell_line", "THP-1", tmp_path, settings, offline= True)

    assert {"THP-1", "THP1", "THP 1", "THP1 monocytes"} <= set(found.names)


def test_not_in_cellosaurus(online, tmp_path, settings):
    with pytest.raises(ValueError, match= "isn't in Cellosaurus"):
        names.get_names("cell_line", "K-562", tmp_path, settings)


def test_not_in_cellosaurus_but_yours(online, tmp_path, settings):
    # A line Cellosaurus doesn't know is searched by the names in settings
    settings["synonyms"]= {"cell_line": {"K-562": ["K562 cells"]}}
    found= names.get_names("cell_line", "K-562", tmp_path, settings)

    assert {"K-562", "K562", "K562 cells"} <= set(found.names)


def test_assay_names_come_from_settings(tmp_path, settings):
    # names_from: synonyms. Nothing is downloaded
    found= names.get_names("assay", "ATAC-seq", tmp_path, settings)

    assert list(found.names)[:4] == ["ATAC-seq", "ATAC", "ATACseq", "Omni-ATAC"]


def test_none_means_the_value_alone(tmp_path, settings):
    # names_from: none, as for organism: no synonyms, no variants
    assert names.get_names("organism", "Homo sapiens", tmp_path, settings).names == {"Homo sapiens": names.OFFICIAL}
