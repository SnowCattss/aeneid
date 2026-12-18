import openpyxl
import pytest

from aeneid import anchises
from aeneid.workbook.extract import build_overview_rows, study_summary
from aeneid.workbook.reader import read_tsv_folder


def build(path, data_dir, settings, redo= ()):
    """'aeneid build' without the command line: open, add, format, save"""
    book= anchises.open_or_create(path)
    done= anchises.gses_already_done(book)

    for gse in redo:
        anchises.remove_study(book, gse)
        done.discard(gse)

    studies, _= read_tsv_folder(data_dir, skip_gses= done)

    for gse, runs in studies.items():
        rows, left_out= build_overview_rows(gse, runs, settings)
        anchises.add_runs(book, gse, rows, runs)
        anchises.update_study(book, study_summary(gse, runs, rows, left_out))

    anchises.format_sheets(book)
    anchises.save(book, path)
    return openpyxl.load_workbook(path)

@pytest.fixture
def workbook(tmp_path, data_dir, settings):
    """workbook built once from the test data, saved in a tmp folder"""
    path= tmp_path / "test.xlsx"
    return build(path, data_dir, settings), path

def column(sheet, name):
    """Every value under one header"""
    header= [cell.value for cell in sheet[1]]
    index= header.index(name)
    return [row[index] for row in sheet.iter_rows(min_row= 2, values_only= True)]

def test_three(workbook):
    # Tests three sheets with the right headers
    book, _= workbook

    assert book.sheetnames == [anchises.STUDIES, anchises.RUNS, anchises.RAW]
    assert [cell.value for cell in book[anchises.RUNS][1]] == anchises.RUN_COLUMNS
    assert [cell.value for cell in book[anchises.STUDIES][1]] == anchises.STUDY_COLUMNS

def test_every_kept_run(workbook):
    # Every run should be on overview once
    book, _= workbook
    srrs= column(book[anchises.RUNS], "SRR")

    assert len(srrs) == 2 + 8 + 22
    assert len(set(srrs)) == len(srrs)

def test_raw(workbook):
    # Keeps all runs, even if left out
    book, _= workbook
    assert len(column(book[anchises.RAW], "SRR")) == 28 + 8 + 22

def test_study_counts(workbook):
    # Study counts are saved as numbers not anything else
    book, _= workbook
    assert all(isinstance(value, int) for value in column(book[anchises.STUDIES], "Runs (SRR)"))

def test_rebuilding(workbook, data_dir, settings):
    # Rebuild should keep edits and not add anything else
    book, path= workbook
    count= book[anchises.RUNS].max_row
    book[anchises.RUNS]["D2"]= "edited by hand"
    book.save(path)

    book= build(path, data_dir, settings)

    assert book[anchises.RUNS].max_row == count
    assert book[anchises.RUNS]["D2"].value == "edited by hand"

def test_redo_replace(workbook, data_dir, settings):
    # Redo should only replace one study
    book, path= workbook

    # Mark every Cell_line cell (column D) as edited by hand
    for row in book[anchises.RUNS].iter_rows(min_row= 2):
        row[3].value= "edited"
    book.save(path)

    book= build(path, data_dir, settings, redo= ["GSE149106"])
    sheet= book[anchises.RUNS]

    for srr, gse, title, cell_line, *rest in sheet.iter_rows(min_row= 2, values_only= True):
        if gse == "GSE149106":
            assert cell_line != "edited"    # redone, fresh values from the .tsv
        else:
            assert cell_line == "edited"    # other studies untouched

    assert sheet.max_row - 1 == 32          # no runs lost or doubled

def test_backup(workbook, data_dir, settings):
    # Backup is made before overwriting
    _, path= workbook
    build(path, data_dir, settings)

    assert len(list((path.parent / "backups").glob("test_*.xlsx"))) == 1

def test_red_rules(workbook):
    # Red should cover every reviewable columns
    book, _= workbook
    rules= book[anchises.RUNS].conditional_formatting
    formulas= " ".join(rule.formula[0] for cf in rules for rule in cf.rules)

    for name in anchises.REVIEWABLE[anchises.RUNS]:
        assert f'", {name},"' in formulas

def test_linked(workbook):
    # SRR and GSE should be linked
    book, _= workbook
    srr, gse= book[anchises.RUNS]["A2"], book[anchises.RUNS]["B2"]

    assert srr.hyperlink.target.endswith(srr.value)
    assert gse.hyperlink.target.endswith(gse.value)

def test_updating_date(tmp_path):
    # A study keeps it's first added on date
    book= anchises.open_or_create(tmp_path / "test.xlsx")
    anchises.update_study(book, {"GSE": "GSE1", "Conditions": 1})

    sheet= book[anchises.STUDIES]
    added_on= anchises.STUDY_COLUMNS.index("Added on") + 1
    sheet.cell(2, added_on, "2020-01-01")

    anchises.update_study(book, {"GSE": "GSE1", "Conditions": 2})

    assert sheet.max_row == 2                                  # updated, not added again
    assert sheet.cell(2, anchises.STUDY_COLUMNS.index("Conditions") + 1).value == 2
    assert sheet.cell(2, added_on).value == "2020-01-01"

def test_redo_keeps(workbook, data_dir, settings):
    # Redo keeps added on date
    book, path= workbook
    sheet= book[anchises.STUDIES]
    added_on= anchises.STUDY_COLUMNS.index("Added on") + 1
    count= sheet.max_row

    for number in range(2, sheet.max_row + 1):
        sheet.cell(number, added_on, "2020-01-01")
    book.save(path)

    book= build(path, data_dir, settings, redo= ["GSE149106"])
    sheet= book[anchises.STUDIES]

    assert sheet.max_row == count                       # same studies, none added again
    assert set(column(sheet, "Added on")) == {"2020-01-01"}

@pytest.mark.parametrize("review, expected", [
    (["Treatment", "Time"], "NEEDS REVIEW: Treatment, Time"),
    ([], ""),
])

def test_review_text(review, expected):
    assert anchises.review_text(review) == expected

def test_save_open_file(tmp_path, monkeypatch):
    # A file open in Excel raises PermissionError and leaves no temporary file behind
    path= tmp_path / "test.xlsx"
    book= anchises.open_or_create(path)

    def locked(source, target):
        raise PermissionError("file is open")

    monkeypatch.setattr(anchises.os, "replace", locked)

    with pytest.raises(PermissionError):
        anchises.save(book, path)

    assert list(tmp_path.iterdir())== []