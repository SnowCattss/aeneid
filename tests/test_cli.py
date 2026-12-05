import shutil
import sys

import openpyxl
import pytest

from aeneid import anchises, build, cli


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

    def fake_pull(gses, folder):
        """Stand-in for pull_studies"""
        downloaded.extend(gses)
        return []                       # nothing pulled in place of a super

    monkeypatch.setattr(build, "pull_studies", fake_pull)

    run(monkeypatch, *BUILD, "--fetch", "GSE149106", "GSE999")

    assert downloaded == ["GSE999"]   # GSE149106 already has a .tsv


def test_second_build_skips(project, monkeypatch, capsys):
    # Build skips studies already done
    run(monkeypatch, *BUILD)
    run(monkeypatch, *BUILD)
    
    assert "Nothing new to add" in capsys.readouterr().out


def test_verbose_lists_runs_to_check(project, monkeypatch, capsys):
    run(monkeypatch, *BUILD, "--fetch", "GSE149106", "-v")
    assert "check SRR11587960 (WT+NAG-1): Cell_line, Treatment, Time" in capsys.readouterr().out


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

def test_no_runs(project, monkeypatch):
    # a study with no runs kept is left out of the workbook
    (project / "tsvs" / "GSE5_complete_metadata.tsv").write_text(
        "SRR\tGSM\tLibraryStrategy\torganism\nSRR9\tGSM9\tHi-C\tHomo sapiens\n", encoding= "utf-8")

    run(monkeypatch, *BUILD)

    assert "GSE5" not in gses_in(project / "out.xlsx")
    notes= (project / "tsvs" / "message.txt").read_text(encoding= "utf-8")
    assert "GSE5: not added, no runs kept (1 assay Hi-C)" in notes

def test_subseries_pulled(project, monkeypatch):
    """Asking for a SuperSeries: pull_studies swaps in its SubSeries, and build adds those"""
    asked= []

    def fake_pull(gses, folder):
        """Stand-in for pull_studies"""
        asked.extend(gses)
        return ["GSE149106"]

    monkeypatch.setattr(build, "pull_studies", fake_pull)

    run(monkeypatch, *BUILD, "--fetch", "GSE999")

    assert asked == ["GSE999"]
    assert gses_in(project / "out.xlsx") == ["GSE149106"]

def test_checked_rows_are_not_counted(project, monkeypatch):
    run(monkeypatch, *BUILD, "--fetch", "GSE149106")
    book= anchises.open_or_create(project / "out.xlsx")
    sheet= book[anchises.RUNS]
    review= anchises.RUN_COLUMNS.index("Review") + 1
    before= anchises.count_needing_review(book)

    sheet.cell(2, review, "checked, Treatment is fine")    # a person checked this row

    assert anchises.count_needing_review(book) == before - 1

def test_version(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        run(monkeypatch, "--version")

    assert "aeneid 0." in capsys.readouterr().out

def test_messages_reach_terminal(project, monkeypatch, capsys):
    # Messages logged by the other modules still print when aeneid runs
    run(monkeypatch, *BUILD)
    assert "No settings.yaml found, using the default settings" in capsys.readouterr().out

def test_broken_settings_message(project, monkeypatch):
    # A broken settings file stops with a message, not a traceback
    (project / "bad.yaml").write_text("assays: [ATAC-seq\n", encoding= "utf-8")

    with pytest.raises(SystemExit) as stop:
        run(monkeypatch, *BUILD, "--settings", "bad.yaml")

    assert "bad.yaml has an error" in str(stop.value)

def test_make_parser_reads_options():
# The options can be read without running anything, which the docs step relies on
    args= cli.make_parser().parse_args(["build", "--redo", "GSE1", "-v"])

    assert args.command== "build"
    assert args.redo== ["GSE1"]
    assert args.verbose