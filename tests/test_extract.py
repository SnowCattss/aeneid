import pytest

from aeneid.workbook.extract import (
    assay_from_text,
    assay_matches,
    build_overview_rows,
    find_time,
    genotype_from_title,
    others_that_differ,
    plain_number,
    remove_time,
    study_summary,
    suggest_comparison,
    tidy_cell_line,
    tidy_time,
    tidy_units,
    treatment_from_title,
    why_left_out,
)
from aeneid.workbook.reader import read_tsv_folder


def make_run(srr, title, **fields):
    """A fake run with only the fields a test needs. Everything else is left out."""
    run= {"SRR": srr, "GSM": "GSM" + srr[3:], "title":title, "LibraryStrategy": "ATAC-seq", "organism": "Homo sapiens", "cell.line": "HeLa"}

    run.update(fields)
    return run

# ---------- finding times ----------


@pytest.mark.parametrize("text, expected", [
    ("LPS 24h", ["24h"]),
    ("treated for 24 hours", ["24h"]),
    ("0.5 hr", ["0.5h"]),
    ("30 min", ["30min"]),
    ("2 days", ["2d"]),
    ("LPS-1h", ["1h"]),
    ("24h and 48h", ["24h", "48h"]),
    ("1h pulse, 1h chase", ["1h", "1h"]),   # every time is kept, even repeats
    ("T47D cells", []),                     # cell line name, not 47 days
    ("KIT D816V", []),                      # mutation name, not 816 days
    ("", []),
    (None, []),
])

def test_find_time(text, expected):
    assert find_time(text)== expected

def test_remove_time():
    # remove time cuts joined words
    assert remove_time("20 mM NAG for 24h")== "20 mM NAG"
    assert remove_time("LPS-1h")== "LPS"

@pytest.mark.parametrize("text, expected", [
    ("24 hours", "24h"),    # whole time is tidied
    ("about 24h", ""),      # extra words: not a plain time
])
def test_tidy_time(text, expected):
    assert tidy_time(text)== expected

@pytest.mark.parametrize("text, expected", [("0030", "30"), ("0.50", "0.5"), ("24", "24")])
def test_plain_number(text, expected):
    assert plain_number(text) == expected

# ---------- which runs are kept ----------

def test_atac(settings):
    # Human run is kept
    assert why_left_out(make_run("SRR1", "x"), settings) is None


def test_other_assay(settings):
    # Other assays are left out with reason
    run= make_run("SRR1", "x", LibraryStrategy= "RNA-Seq")
    assert why_left_out(run, settings) == "assay RNA-Seq"


def test_other_organism(settings):
    # Other organisms are left out with reason
    run= make_run("SRR1", "x", organism= "Mus musculus")
    assert why_left_out(run, settings) == "organism Mus musculus"


def test_leftout_counted(settings):
    #Left out runs are counted by reason
    runs= [make_run("SRR1", "a"), make_run("SRR2", "b", LibraryStrategy= "RNA-Seq"),
           make_run("SRR3", "c", LibraryStrategy= "RNA-Seq")]
    rows, left_out= build_overview_rows("GSE1", runs, settings)

    assert [row["SRR"] for row in rows] == ["SRR1"]
    assert left_out == {"assay RNA-Seq": 2}

# ---------- one row ----------

def row_for(settings, *runs):
    """Rows for a fake study made of these runs"""
    rows, _= build_overview_rows("GSE1", list(runs), settings)
    return rows


def test_labelled(settings):
    # Labelled fields are trusted
    run= make_run("SRR1", "x", treatment= "DMSO", time= "24 hours")
    row= row_for(settings, run)[0]

    assert (row["Cell_line"], row["Treatment"], row["Time"]) == ("HeLa", "DMSO", "24h")
    assert row["Review"] == []


def test_vague(settings):
    # Vaugue fields are flagged
    run= make_run("SRR1", "x", **{"cell.line": "", "source_name": "HeLa cells"})
    row= row_for(settings, run)[0]

    assert row["Cell_line"] == "HeLa"
    assert "Cell_line" in row["Review"]


def test_time_move(settings):
    # Time is moved out of treatment and flagged
    run= make_run("SRR1", "x", treatment= "20 mM NAG for 24h")
    row= row_for(settings, run)[0]

    assert (row["Treatment"], row["Time"]) == ("20 mM NAG", "24h")
    assert row["Review"] == ["Treatment", "Time"]


def test_two_times(settings):
    #If two times are found, left for person to decide 
    run= make_run("SRR1", "x", treatment= "50 uM BrdU, 1h pulse, 1h chase")
    row= row_for(settings, run)[0]

    assert row["Treatment"] == "50 uM BrdU, 1h pulse, 1h chase"   # not cut up
    assert row["Time"] == ""
    assert "Time" in row["Review"]


def test_untreated_word(settings):
    # untreated changed to none and left for person to verify
    run= make_run("SRR1", "x", treatment= "untreated")
    row= row_for(settings, run)[0]

    assert row["Treatment"] == "None"
    assert "Treatment" in row["Review"]


def test_vehicle(settings):
    # vehicle is treatment not changed to none
    run= make_run("SRR1", "x", treatment= "DMSO")
    assert row_for(settings, run)[0]["Treatment"] == "DMSO"


def test_untreated(settings): 
    treated= make_run("SRR1", "a", treatment= "LPS", time= "1h")
    plain= make_run("SRR2", "b")
    row= row_for(settings, treated, plain)[1]

    assert (row["Treatment"], row["Time"]) == ("None", "None")
    assert row["Review"] == []

def test_time_in_title(settings):
    # If a time is in the title it should be pulled out
    treated= make_run("SRR1", "ATAC_LPS_1h", treatment= "LPS-1h")
    plain= make_run("SRR2", "ATAC_MDMs_4hours")
    row= row_for(settings, treated, plain)[1]

    assert (row["Treatment"], row["Time"]) == ("None", "4h")
    assert row["Review"] == ["Treatment", "Time"]


def test_other_fields(settings):
    # other fields list goes in others
    run= make_run("SRR1", "x", genotype= "KO")
    assert row_for(settings, run)[0]["Others"] == "genotype: KO"


def test_growth_protocol(settings):
    # growth is left out unless it differs by run
    same= [make_run("SRR1", "a", growth_protocol= "RPMI"), make_run("SRR2", "b", growth_protocol= "RPMI")]
    differ= [make_run("SRR1", "a", growth_protocol= "RPMI"), make_run("SRR2", "b", growth_protocol= "DMEM")]

    assert row_for(settings, *same)[0]["Others"] == "None"
    assert row_for(settings, *differ)[0]["Others"] == "growth_protocol: version 1 of 2 (see Raw)"
    assert row_for(settings, *differ)[1]["Others"] == "growth_protocol: version 2 of 2 (see Raw)"

# ---------- comparing conditions ----------

def test_growth_protocol_compared(settings):
    # Each line has its own medium, but within a line it's the same: not a condition
    thp1= make_run("SRR1", "a", growth_protocol= "RPMI", **{"cell.line": "THP-1"})
    opm2= make_run("SRR2", "b", growth_protocol= "IMDM", **{"cell.line": "OPM2"})

    rows= row_for(settings, thp1, opm2)

    assert [row["Others"] for row in rows]== ["None", "None"]

def rows_like(*rows):
    """Overview rows with only the columns the comparison looks at"""
    return [dict(zip(["Cell_line", "Treatment", "Time", "Others"], row)) for row in rows]

def test_others_that_differ():
    rows= rows_like(("THP-1", "None", "None", "genotype: WT; batch: 1"),
                    ("THP-1", "None", "None", "genotype: KO; batch: 1"))

    assert others_that_differ(rows) == ["genotype"]

def test_comparison_for_one_cell_line():
    rows= rows_like(("THP-1", "None", "None", "genotype: WT"),
                    ("THP-1", "Mtb", "48h", "genotype: KO"))

    assert suggest_comparison(rows) == "Treatment: None vs Mtb; Time: None vs 48h; genotype differs (see Others)"

def test_comparison_is_grouped():
    # Per cell line
    rows= rows_like(("THP1", "DMSO", "6h", "None"), ("THP1", "CCS1477", "6h", "None"),
                    ("OPM2", "DMSO", "6h", "None"), ("OPM2", "DMSO", "48h", "None"))

    assert suggest_comparison(rows)== ("Cell line: THP1 vs OPM2 | THP1: Treatment: DMSO vs CCS1477"
                                        " | OPM2: Time: 6h vs 48h")

def test_cell_line_with_one():
    # Condition is only in the in the cell line list
    rows= rows_like(("THP1", "DMSO", "6h", "None"), ("THP1", "PMA", "6h", "None"),
                    ("Jurkat", "None", "None", "None"))

    assert suggest_comparison(rows)== "Cell line: THP1 vs Jurkat | THP1: Treatment: DMSO vs PMA"

# ---------- tidy units ----------

@pytest.mark.parametrize("text, expected", [
    ("DMSO 0.05percent", "DMSO 0.05%"),
    ("DMSO 0.1 percent", "DMSO 0.1%"),
    ("5 Percent serum", "5% serum"),
    ("percentage of cells", "percentage of cells"),   # no number before it is left alone
])
def test_tidy_units(text, expected):
    assert tidy_units(text)== expected


def test_percent_treatment(settings):
    # does the percent in treatment become %
    run= make_run("SRR1", "x", treatment= "DMSO 0.05percent")

    assert row_for(settings, run)[0]["Treatment"]== "DMSO 0.05%"

# ---------- genotype from title ----------

@pytest.mark.parametrize("title, expected", [
    ("THP1_KO_VSV_6h", "KO"),
    ("THP1_WT_VSV_0h", "WT"),
    ("ERHoxa9_sgSpi1_r1", "sgSpi1"),
    ("shCtrl-rep2", "shCtrl"),
    ("THP1_DMSO_rep1_ATACseq", ""),     # nothing genotype-like
    ("KOREA_samples single", ""),       # only whole words, and sg/sh/si need a capital or number after
    (None, ""),
])
def test_genotype_from_title(title, expected):
    assert genotype_from_title(title)== expected


def test_genotype_only_in_title(settings):
    # Sees it and gets flagged
    run= make_run("SRR1", "THP1_KO_VSV_6h")

    row= row_for(settings, run)[0]

    assert "genotype (from title): KO" in row["Others"]
    assert "Others" in row["Review"]


def test_labelled_genotype(settings):
    # labelled wins over one found in title 
    run= make_run("SRR1", "THP1_KO_VSV_6h", genotype= "PPM1A knockout")

    row= row_for(settings, run)[0]

    assert row["Others"] == "genotype: PPM1A knockout"
    assert "Others" not in row["Review"]

# ---------- treatment only in the title ----------

@pytest.mark.parametrize("title, expected", [
    ("TS169_06_THP1_DMSO_48h", "DMSO"),
    ("TS169_05_THP1_CCS1477_6h_100nM", "CCS1477"),
    ("TS169_07_THP1_6h", ""),                   # no treatment word
    ("DMSO_vs_CCS1477", ""),                    # two treatments: can't tell which
])

def test_treatment_from_title(title, expected):
    assert treatment_from_title(title, ["DMSO", "CCS1477"])== expected


def test_treatment_only_in_title(settings):
    #Should be filled in and flagged
    labelled= make_run("SRR1", "OPM2_CCS1477_6h", treatment= "CCS1477", time= "6h")
    title_only= make_run("SRR2", "THP1_CCS1477_6h")

    row= row_for(settings, labelled, title_only)[1]

    assert row["Treatment"]== "CCS1477"
    assert "Treatment" in row["Review"]


# ---------- 0h baseline ----------

def test_treatment_at_0h(settings):
    # Should be treated as untreated baseline
    run= make_run("SRR1", "x", treatment= "LPS", time= "0 min")
    row= row_for(settings, run)[0]

    assert row["Treatment"] == "None"
    assert row["Time"] == "0min"
    assert row["Others"] == "baseline for: LPS"
    assert "Treatment" in row["Review"]


def test_two_baselines(settings):
    # Stay as two conditions not merged
    brequinar= make_run("SRR1", "a", treatment= "Brequinar", time= "0h")
    estrogen= make_run("SRR2", "b", treatment= "Estrogen withdrawal", time= "0h")

    rows= row_for(settings, brequinar, estrogen)

    assert rows[0]["Others"] != rows[1]["Others"]


# ---------- cell line ----------

@pytest.mark.parametrize("text, expected", [
    ("MV-4-11- cells", "MV-4-11"),
    ("OPM2 cells", "OPM2"),
    ("THP1 human AML cells", "THP1 human AML"),
    ("ROSA Kit WT mast cell line", "ROSA Kit WT mast cell line"),   # only a trailing "cell(s)"
    ("THP-1", "THP-1"),
])

def test_tidy_cell_line(text, expected):
    assert tidy_cell_line(text) == expected


def test_cell_type_is_flagged(settings):
    run= make_run("SRR1", "x", **{"cell.line": "", "cell.type": "macrophage"})
    row= row_for(settings, run)[0]

    assert row["Cell_line"]== "macrophage"
    assert "Cell_line" in row["Review"]

# ---------- a real study ----------

def test_study_gse149106(settings, data_dir):
    """WT and D816V mast cells, with and without NAG: 4 conditions, 2 replicates each"""
    studies, _= read_tsv_folder(data_dir, only_studies= {"GSE149106"})
    runs= studies["GSE149106"]
    rows, left_out= build_overview_rows("GSE149106", runs, settings)
    summary= study_summary("GSE149106", runs, rows, left_out)

    assert summary["Conditions"] == 4
    assert summary["Samples"] == 8
    assert summary["Source"] == "GEO"
    assert summary["Runs (SRR)"] == 8
    assert summary["Library layout"] == "Paired"
    assert summary["Left out"] == ""

    nag= [row for row in rows if "NAG" in row["Title"]]
    assert {row["Treatment"] for row in nag} == {"20 mM NAG (or GlcNAc)"}
    assert {row["Time"] for row in nag} == {"24h"}


def test_study_left_out_text(settings, data_dir):
    """GSE146469 has 2 ATAC runs; the rest are other assays"""
    studies, _= read_tsv_folder(data_dir, only_studies= {"GSE146469"})
    runs= studies["GSE146469"]
    rows, left_out= build_overview_rows("GSE146469", runs, settings)
    summary= study_summary("GSE146469", runs, rows, left_out)

    assert summary["Runs (SRR)"] == 2
    assert summary["Left out"] == "3 assay Hi-C; 16 assay OTHER; 7 assay RNA-Seq"


def test_study_counts_are_numbers(settings, data_dir):
    studies, _= read_tsv_folder(data_dir, only_studies= {"GSE149106"})
    runs= studies["GSE149106"]
    rows, left_out= build_overview_rows("GSE149106", runs, settings)
    summary= study_summary("GSE149106", runs, rows, left_out)

    for column in ("Conditions", "Samples", "Runs (SRR)"):
        assert isinstance(summary[column], int)

# ---------- leftout counted ----------
@pytest.mark.parametrize("strategy, title, expected", [
    ("OTHER", "ATACMe_THP1_0hrPMA_rep1", "ATAC-seq"),   # GSE130096
    ("", "THP1_Omni-ATAC_rep2", "ATAC-seq"),            # no strategy
    ("OTHER", "THP1_IgG_rep1", ""),                     # nothing about ATAC
    ("OTHER", "THP1_scATAC_rep1", ""),                  # single-cell: the word doesn't start with atac
    ("RNA-Seq", "THP1_ATAC_rep1", ""),                  # SRA says another assay: believed
])
def test_assay_from_text(settings, strategy, title, expected):
    run= make_run("SRR1", title, LibraryStrategy= strategy)
    assert assay_from_text(run, settings) == expected


def test_other_labelled_atac_kept_and_flagged(settings):
    run= make_run("SRR1", "ATACMe_THP1_0hrPMA_rep1", LibraryStrategy= "OTHER")
    rows, left_out= build_overview_rows("GSE1", [run], settings)

    assert left_out == {}
    assert "library strategy: OTHER, sample text says ATAC-seq" in rows[0]["Others"]
    assert "Others" in rows[0]["Review"]

# ---------- assay names and single cell ----------

@pytest.mark.parametrize("strategy, expected", [
    ("ATAC-seq", True), ("ATAC_SEQ", True), ("atac-seq", True),   # GEA writes ATAC_SEQ
    ("RNA-Seq", False),
])
def test_assay_matches(settings, strategy, expected):
    assert assay_matches(strategy, settings) == expected


def test_no_assays_keeps_every_one(settings):
    settings["assays"]= []
    assert assay_matches("Hi-C", settings)


def test_single_cell_left_out(settings):
    run= make_run("SRR1", "x", LibrarySource= "GENOMIC SINGLE CELL")
    assert why_left_out(run, settings) == "single cell"


def test_single_cell_kept_and_flagged(settings):
    settings["single_cell"]= True
    run= make_run("SRR1", "x", LibrarySource= "GENOMIC SINGLE CELL")
    row= row_for(settings, run)[0]

    assert "library source: GENOMIC SINGLE CELL" in row["Others"]
    assert "Others" in row["Review"]


def test_single_cell_word_in_title_flagged(settings):
    # Kept: the archive says bulk, but a person should look
    row= row_for(settings, make_run("SRR1", "PBMC_scATAC_rep1"))[0]

    assert "may be single cell (title says scatac)" in row["Others"]


# ---------- studies outside GEO ----------

def test_samples_counted_by_biosample(settings):
    # Two runs of one BioSample are one sample; GEO studies count GSMs instead
    runs= [make_run("DRR1", "a", BioSample= "SAMD1", GSM= ""), make_run("DRR2", "b", BioSample= "SAMD1", GSM= ""),
           make_run("DRR3", "c", BioSample= "SAMD2", GSM= "")]
    rows, left_out= build_overview_rows("DRP1", runs, settings)
    summary= study_summary("DRP1", runs, rows, left_out)

    assert (summary["Source"], summary["Samples"], summary["Runs (SRR)"]) == ("Archive", 2, 3)


def test_biosample_cell_line(settings):
    # BioSample's harmonized cell_line is read like GEO's cell.line
    run= make_run("DRR1", "LTED-NC", **{"cell.line": "", "cell_line": "LTED"})
    row= row_for(settings, run)[0]

    assert row["Cell_line"] == "LTED"
    assert "Cell_line" not in row["Review"]
