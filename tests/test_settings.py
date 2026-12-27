import logging
from pathlib import Path

import pytest
import yaml

from aeneid.settings import DEFAULTS, load_settings


def write(tmp_path, text):
    path= tmp_path/ "settings.yaml"
    path.write_text(text, encoding= "utf-8")
    return path

def test_missing(tmp_path, caplog):
    #missing settings file give defaults
    caplog.set_level(logging.INFO, logger= "aeneid")
    settings= load_settings(tmp_path/ "nope.yaml")

    assert settings["assays"]== DEFAULTS["assays"]
    assert "using the default settings" in caplog.text

def test_setting_win(tmp_path):
    #A settings file setting wins over defaults
    settings= load_settings(write(tmp_path, "organisms: [Homo sapiens]"))

    assert settings["organisms"] == ["Homo sapiens"]
    assert settings["assays"]== DEFAULTS["assays"]

def test_field_merged(tmp_path):
    # fields are merged not replaced
    settings= load_settings(write(tmp_path, "fields:\n Time: [hours]\n"))

    assert settings["fields"]["Time"]== ["hours"]
    assert settings["fields"]["Cell_line"]== DEFAULTS["fields"]["Cell_line"]

def test_unknown_setting(tmp_path, caplog):
    # Unknown settings are ignored with note
    settings= load_settings(write(tmp_path, "others_fields: [genotype]\n"))

    assert "others_fields" not in settings
    assert "Ignoring unknown setting 'others_fields'" in caplog.text

def test_values_lowercase(tmp_path):
    #values compared later are lowercase
    settings= load_settings(write(tmp_path, "untreated_values: [Mock, NT]\n"))

    assert settings["untreated_values"]== ["mock", "nt"]

def test_defaults_unchanged(tmp_path):
    # Loading dosen't change defaults
    before= DEFAULTS["organisms"].copy()
    settings= load_settings(tmp_path/ "nope.yaml")
    settings["organisms"].append("Mus muscules")

    assert DEFAULTS["organisms"]== before

def test_one_word_list(tmp_path):
    # One word becomes list
    settings= load_settings(write(tmp_path, "assays: ATAC-seq\n"))

    assert settings["assays"] == ["ATAC-seq"]

def test_example_lists_every_setting():
    # settings.example.yaml has every setting (its assays and organisms can be the lab's own)
    example= Path(__file__).parent.parent / "settings.example.yaml"
    values= yaml.safe_load(example.read_text(encoding= "utf-8"))

    assert set(values)== set(DEFAULTS)

def test_tables_merged(tmp_path):
    # Adding one search category keeps the built-in ones
    settings= load_settings(write(tmp_path, "search_categories:\n  disease: {names_from: synonyms}\n"))

    assert {"cell_line", "assay", "disease"} <= set(settings["search_categories"])

def test_broken_file(tmp_path):
    # A settings file YAML can't read stops with the file's name
    with pytest.raises(ValueError, match= "settings.yaml has an error"):
        load_settings(write(tmp_path, "assays: [ATAC-seq\n"))