import shutil
import sys

import openpyxl
import pytest

from aeneid import anchises, cli


@pytest.fixture
def project(tmp_path, data_dir, monkeypatch):
    """A temporary folder with a copy of the test .tsv files, set as the current folder"""
    shutil.copytree(data_dir, tmp_path / "tsvs")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(monkeypatch, *words):
    """Run aeneid as if these words were typed after 'aeneid' in the terminal"""
    monkeypatch.setattr(sys, "argv", ["aeneid", *words])
    cli.main()


def gses_in(path):
    sheet= openpyxl.load_workbook(path)[anchises.STUDIES]
    return [row[0] for row in sheet.iter_rows(min_row= 2, values_only= True)]


BUILD= ["build", "--tsv-dir", "tsvs", "--workbook", "out.xlsx", "--no-links"]


def test_build_no_list(project, monkeypatch):
    # No given build adds all studies in the folder
    run(monkeypatch, *BUILD)
    assert sorted(gses_in(project / "out.xlsx")) == ["GSE146469", "GSE149106", "GSE190721"]


def test_build_list(project, monkeypatch):
    # If given list, should only add those, leaves out others
    (project / "list.txt").write_text("GSE149106\n", encoding= "utf-8")

    run(monkeypatch, *BUILD, "--gse-file", "list.txt")

    assert gses_in(project / "out.xlsx") == ["GSE149106"]


def test_build_missing(project, monkeypatch):
    # Build only downloads what is missing
    downloaded= []
    monkeypatch.setattr(cli, "pull_studies", lambda gses, folder: downloaded.extend(gses))

    run(monkeypatch, *BUILD, "--fetch", "GSE149106", "GSE999")

    assert downloaded == ["GSE999"]   # GSE149106 already has a .tsv


def test_second_build_skips(project, monkeypatch, capsys):
    # Build skips studies already done
    run(monkeypatch, *BUILD)
    run(monkeypatch, *BUILD)

    assert "No new .tsv files to add" in capsys.readouterr().out


def test_verbose_lists_runs_to_check(project, monkeypatch, capsys):
    run(monkeypatch, *BUILD, "--fetch", "GSE149106", "-v")
    assert "check SRR11587960 (WT+NAG-1): Treatment, Time" in capsys.readouterr().out


def test_bad_gse(project, monkeypatch):
    # Bad gse number stops with message
    with pytest.raises(SystemExit) as stop:
        run(monkeypatch, "fetch", "GSX1")

    assert "'GSX1' isn't a GSE number" in str(stop.value)


def test_fetch_nothing(project, monkeypatch):
    # fetch with nothing to do will say how to use it
    with pytest.raises(SystemExit) as stop:
        run(monkeypatch, "fetch")

    assert "Give at least one GSE number" in str(stop.value)


def test_missing_list_message(project, monkeypatch):
    # missing list file stops with a message
    with pytest.raises(SystemExit) as stop:
        run(monkeypatch, *BUILD, "--gse-file", "nope.txt")

    assert "nope.txt" in str(stop.value)