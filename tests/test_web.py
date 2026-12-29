"""The pages' server: /api/status, the built pages, and a clear stop when they haven't been built"""

import pytest
from starlette.testclient import TestClient

from aeneid import __version__, web
from aeneid.cli import make_parser

# ---------- Tests ----------

def test_status_says_version_and_files(settings):
    client= TestClient(web.make_app(settings, "settings.yaml"))
    status= client.get("/api/status").json()

    assert status["version"]== __version__
    assert status["settings"]== "settings.yaml"
    assert status["tsv_dir"]== str(settings["tsv_dir"])

def test_built_pages_are_served(tmp_path, monkeypatch, settings):
    (tmp_path / "index.html").write_text("<p>aeneid</p>", encoding= "utf-8")
    monkeypatch.setattr(web, "STATIC", tmp_path)
    client= TestClient(web.make_app(settings, "settings.yaml"))

    assert client.get("/").text== "<p>aeneid</p>"

def test_unbuilt_pages_stop_with_what_to_run(tmp_path, monkeypatch, settings):
    monkeypatch.setattr(web, "STATIC", tmp_path / "static")

    with pytest.raises(FileNotFoundError, match= "npm run build"):
        web.serve(settings, "settings.yaml", open_browser= False)

def test_ui_command_options():
    args= make_parser().parse_args(["ui", "--dev", "--no-browser"])

    assert (args.command, args.dev, args.no_browser)== ("ui", True, True)

def test_search_form_fills_in_from_settings(settings):
    settings["search"]["cell_line"]= ["THP-1"]
    settings["search"]["assay"]= []
    settings["assays"]= ["ATAC-seq"]
    form= TestClient(web.make_app(settings, "settings.yaml")).get("/api/search/form").json()

    assert form["categories"]== list(settings["search_categories"])
    assert form["values"]["cell_line"]== ["THP-1"]
    assert form["values"]["assay"]== ["ATAC-seq"]          # from assays:, as a search would use it
    assert form["single_cell"]== settings["single_cell"]

def test_settings_save_through_the_server(tmp_path, settings):
    path= tmp_path / "settings.yaml"
    path.write_text("# keep me\nsearch_limit: 20000\n", encoding= "utf-8")
    client= TestClient(web.make_app(settings, path))
    saved= client.post("/api/settings", json= {"search_limit": 500, "search": {"cell_line": ["THP-1"]}}).json()

    assert saved["values"]["search_limit"]== 500
    assert saved["search"]["cell_line"]== ["THP-1"]
    assert "# keep me" in path.read_text(encoding= "utf-8")
    assert client.get("/api/search/form").json()["values"]["cell_line"]== ["THP-1"]     # the server uses it now

def test_settings_save_says_what_is_wrong(tmp_path, settings):
    client= TestClient(web.make_app(settings, tmp_path / "settings.yaml"))
    answer= client.post("/api/settings", json= {"run_search_limit": "-3"})

    assert answer.status_code== 400
    assert "whole number" in answer.json()["error"]