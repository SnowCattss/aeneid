"""The run search: ENA's runs grouped into studies, merged with GEO's, sorted and written.
ENA, GEA and GEO answer from made-up runs and summaries, so nothing is downloaded"""

import json
import sys

import pytest

from aeneid import cli
from aeneid.search import sibyl

# ---------- Helpers ----------

def fake_archives(monkeypatch, runs= (), docsums= (), gea_entries= ()):
    """ENA answers each run query with the runs it would match, GEA with these entries, GEO with these summaries"""
    def search_runs(query, fields= ()):
        other= 'library_strategy="OTHER"' in query
        return [{name: run.get(name, "") for name in fields} for run in runs
                if (run["library_strategy"]== "OTHER")== other]

    def geo(url, params, tries= 3):
        if url== sibyl.ESEARCH_URL:
            return json.dumps({"esearchresult": {"count": str(len(docsums)), "querykey": "1", "webenv": "W"}})

        return json.dumps({"result": {"uids": [str(n) for n in range(len(docsums))],
                                      **{str(n): docsum for n, docsum in enumerate(docsums)}}})

    monkeypatch.setattr(sibyl.ena, "count", lambda query: len(search_runs(query)))
    monkeypatch.setattr(sibyl.ena, "search_runs", search_runs)
    monkeypatch.setattr(sibyl.gea, "search", lambda keywords: list(gea_entries))
    monkeypatch.setattr(sibyl, "download_text", geo)

def run(accession, study, alias, strategy= "ATAC-seq", **fields):
    """One run as ENA's run search returns it"""
    return {"run_accession": accession, "secondary_study_accession": study, "study_alias": alias,
            "study_title": f"{study} title", "sample_accession": f"SAM{accession}", "library_strategy": strategy,
            "library_source": "GENOMIC", "scientific_name": "Homo sapiens", "first_public": "2020-01-02", **fields}

def search(tmp_path, monkeypatch, *finds):
    """Run 'aeneid search' in an empty folder; returns the results table as a list of dicts"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["aeneid", "search", "--offline", "--find", "cell_line", "THP-1",
                                      "--find", "assay", "ATAC-seq", "--find", "organism", "Homo sapiens", *finds])
    cli.main()
    table= next((tmp_path / "search_results").glob("search_*[!e].tsv"))
    lines= table.read_text(encoding= "utf-8").splitlines()
    names= lines[0].split("\t")
    return {row.split("\t")[0]: dict(zip(names, row.split("\t"))) for row in lines[1:]}

# ---------- Tests ----------

def test_run_queries_split_names_and_translate_filters():
    criteria= [sibyl.Criterion("assay", ["ATAC-seq"], {"ATAC-seq": "official"}),
               sibyl.Criterion("organism", ["Homo sapiens"], net= False, ncbi_field= "ORGN"),
               sibyl.Criterion("published", ["2018:2020/06"], net= False, ncbi_field= "PDAT")]
    (_, labelled), (_, other)= sibyl.run_queries(criteria)

    assert labelled== ('(library_strategy="ATAC-seq") AND (scientific_name="Homo sapiens") '
                       'AND ((first_public>=2018-01-01 AND first_public<=2020-06-30))')
    assert '((experiment_title="*ATAC*" AND experiment_title="*seq*"))' in other

def test_no_run_search_for_a_filter_ena_cant_use():
    criteria= [sibyl.Criterion("assay", ["ATAC-seq"], {"ATAC-seq": "official"}),
               sibyl.Criterion("platform", ["GPL1"], net= False, ncbi_field= "GPL")]

    assert sibyl.run_queries(criteria)== []

def test_runs_become_studies_named_by_their_write_up(tmp_path, monkeypatch):
    fake_archives(monkeypatch,
        runs= [run("SRR1", "SRP1", "GSE1", cell_line= "THP-1"),
               run("ERR1", "ERP1", "E-MTAB-1", sample_title= "THP1_rep1"),
               run("DRR1", "DRP1", "PRJDB1", experiment_title= "ATAC of THP 1"),
               run("DRR2", "DRP2", "DRP2", cell_line= "THP-1"),
               run("DRR3", "DRP2", "DRP2", cell_line= "THP-1"),
               run("SRR2", "SRP2", "phs000159", cell_line= "THP-1"),
               run("SRR3", "SRP3", "PRJNA3", cell_line= "U937"),
               run("SRR4", "SRP4", "PRJNA4", cell_line= "THP-1", library_source= "GENOMIC SINGLE CELL"),
               run("SRR5", "SRP5", "PRJNA5", "OTHER", cell_line= "THP-1", experiment_title= "ATAC-seq")],
        gea_entries= [{"identifier": "E-GEAD-1", "dbXrefs": [{"type": "sra-run", "identifier": "DRR1"}]}])
    table= search(tmp_path, monkeypatch)

    assert {study: row["Source"] for study, row in table.items()}== {
        "GSE1": "GEO", "E-MTAB-1": "ArrayExpress", "E-GEAD-1": "GEA", "DRP2": "Archive", "SRP5": "Archive", "SRP2": "Archive"}
    assert table["DRP2"]["Runs"]== "2" and table["DRP2"]["Confidence"]== "sure"
    assert table["SRP5"]["Confidence"]== "check"           # only labelled OTHER
    assert table["SRP2"]["Confidence"]== "controlled access"
    assert (tmp_path / "search_results" / "search_thp1_atacseq_homosapiens_sure.txt").read_text()== \
        "GSE1\nE-MTAB-1\nE-GEAD-1\nDRP2\n"

def test_runs_add_to_a_geo_study(tmp_path, monkeypatch):
    # GEO's summary doesn't name THP-1 or ATAC, but the archive's runs do
    fake_archives(monkeypatch, runs= [run("SRR1", "SRP1", "GSE1", cell_line= "THP-1")],
                  docsums= [{"accession": "GSE1", "title": "Monocytes", "summary": "", "samples": [], "n_samples": 4}])
    row= search(tmp_path, monkeypatch)["GSE1"]

    assert (row["Confidence"], row["Samples"], row["Archive study"])== ("sure", "4", "SRP1")
    assert row["Found by"]== "GEO; runs labelled"

def test_record_lists_every_query(tmp_path, monkeypatch):
    fake_archives(monkeypatch, runs= [run("DRR2", "DRP2", "DRP2", cell_line= "THP-1")])
    search(tmp_path, monkeypatch)
    record= (tmp_path / "search_results" / "search_thp1_atacseq_homosapiens_record.txt").read_text()

    assert record.count("query:")== 5                      # 2 GEO nets, GEA, 2 run queries
    assert "1 studies match: 1 sure, 0 to check, 0 controlled access" in record

def test_search_returns_what_it_wrote(tmp_path, monkeypatch, settings):
    monkeypatch.chdir(tmp_path)
    settings["tsv_dir"]= str(tmp_path / "tsvs")
    fake_archives(monkeypatch, runs= [run("SRR1", "SRP1", "GSE1", cell_line= "THP-1")])
    plan= {"cell_line": ["THP-1"], "assay": ["ATAC-seq"]}
    found= sibyl.search(plan, settings, tmp_path / "out", lambda question: True, offline= True)

    assert [result.study for result in found.new(sibyl.SURE)]== ["GSE1"]
    assert found.table.exists() and found.record_file.exists()
    assert found.sure_list.read_text().split()== ["GSE1"]

def test_a_no_stops_the_search(tmp_path, monkeypatch, settings):
    monkeypatch.chdir(tmp_path)
    settings["run_search_limit"]= 1
    fake_archives(monkeypatch, runs= [run("SRR1", "SRP1", "GSE1"), run("SRR2", "SRP1", "GSE1")])
    asked= []

    def say_no(question):
        asked.append(question)
        return False

    with pytest.raises(sibyl.SearchStopped, match= "run_search_limit"):
        sibyl.search({"assay": ["ATAC-seq"]}, settings, tmp_path / "out", say_no, offline= True)

    assert asked== ["Download all 2 runs anyway (can take a long time)?"]

def test_already_pulled(tmp_path):
    for name in ("GSE1_complete_metadata.tsv", "e-mtab-5_complete_metadata.tsv", "notes.txt"):
        (tmp_path / name).write_text("")

    assert sibyl.already_pulled(tmp_path)== {"GSE1", "E-MTAB-5"}
    assert sibyl.already_pulled(tmp_path / "missing")== set()

def test_summary_is_plain_data_that_matches_the_table(tmp_path, monkeypatch, settings):
    monkeypatch.chdir(tmp_path)
    settings["tsv_dir"]= str(tmp_path / "tsvs")
    fake_archives(monkeypatch, runs= [run("SRR1", "SRP1", "GSE1", cell_line= "THP-1"),
                                      run("SRR2", "SRP1", "GSE1", cell_line= "THP-1"),
                                      run("SRR3", "SRP2", "SRP2", cell_line= "THP1 cells")])
    plan= {"cell_line": ["THP-1"], "assay": ["ATAC-seq"]}
    summary= sibyl.search(plan, settings, tmp_path / "out", lambda question: True, offline= True).summary()

    assert json.loads(json.dumps(summary))== summary          # nothing JSON can't carry
    assert summary["counts"]["studies"]== 2
    assert summary["counts"]["runs"]== 3

    lines= (tmp_path / "out" / "search_thp1_atacseq.tsv").read_text(encoding= "utf-8").splitlines()
    table= [dict(zip(lines[0].split("\t"), line.split("\t"))) for line in lines[1:]]

    assert [row["study"] for row in summary["rows"]]== [row["Study"] for row in table]
    assert [row["runs"] for row in summary["rows"]]== [int(row["Runs"]) for row in table]
    assert [row["confidence"] for row in summary["rows"]]== [row["Confidence"] for row in table]