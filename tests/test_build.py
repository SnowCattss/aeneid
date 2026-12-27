from aeneid.workbook import anchises
from aeneid.workbook.build import build_workbook


def test_build_returns_unsaved(tmp_path, data_dir, settings):
    # The caller saves, so a UI can ask about an open file its own way
    path= tmp_path / "out.xlsx"
    result= build_workbook(data_dir, path, settings, wanted= ["GSE149106"])

    assert result.added== {"GSE149106": 8}
    assert result.changed
    assert not path.exists()


def test_nothing_new_nothing_changed(tmp_path, data_dir, settings):
    path= tmp_path / "out.xlsx"
    first= build_workbook(data_dir, path, settings, wanted= ["GSE149106"])
    anchises.save(first.workbook, path)

    second= build_workbook(data_dir, path, settings, wanted= ["GSE149106"])

    assert not second.changed


def test_redo_is_reported(tmp_path, data_dir, settings):
    path= tmp_path / "out.xlsx"
    anchises.save(build_workbook(data_dir, path, settings).workbook, path)

    result= build_workbook(data_dir, path, settings, redo= ["GSE149106"])

    assert result.redone== ["GSE149106"]
    assert result.added== {"GSE149106": 8}