# Changelog

## 0.4.0 - Portitor

Searches every archive, not only GEO: search and fetch now cover ArrayExpress, the Genomic Expression
Archive (GEA), and studies that are only in the run archives (SRA, ENA, DDBJ).

### Upgrading from 0.3.x

- Reinstall from the aeneid folder: `pip install .`
- New settings: `single_cell` and `run_search_limit`. Copy them from `settings.example.yaml`.
- A 0.3.0 workbook is updated the first time `build` opens it: `GSE` becomes `Study`,
  `Samples (GSM)` becomes `Samples`, and `Source` and `Archive study` are added at the end.
  Nothing already there is changed; `--redo` a study to fill in its `Archive study`.
- `--gse-file` still works; its new name is `--study-file`.

### Search

- New run search: two ENA queries per search, runs labelled with the assay and runs labelled
  `OTHER` whose experiment title names it, with the organism and date filters. It finds studies GEO
  doesn't have, and GEO studies GEO's search missed.
- Each run is named by its best write-up: GSE or E-MTAB from its study alias, else the E-GEAD whose
  entry lists it, else its archive study (SRP, ERP, DRP). Studies are merged with GEO's by number.
- A study passes the assay when the archive labels its runs with it, and another category when a
  name is in its runs' cell line, sample, experiment or study title. Only runs labelled `OTHER`: check.
- dbGaP studies are listed as `controlled access` in the table, not in the lists.
- The table gains `Source`, `Runs`, `Archive study` and `Found by`; `GSE` is now `Study`.
- New `search_NAME_record.txt`: the date, every query to each database and the counts.
- Each run query is counted first and asks before downloading more than `run_search_limit` runs.
  ENA's and GEA's answers are saved in `search_cache/` like GEO's.
- THP-1 ATAC-seq in human: 96 studies instead of 94, none of 0.3.0's lost, 8 check studies now sure.

### Fetch

- Any study number: `GSE`, `E-MTAB-`, `E-GEAD-`, `SRP`, `ERP` or `DRP`. Each has its own route,
  and every route writes the same `STUDY_complete_metadata.tsv`:
  - E-MTAB: runs from ENA by the archive study its ArrayExpress record links to
  - E-GEAD: runs from ENA by the runs its GEA entry lists
  - SRP, ERP, DRP: runs from ENA by the archive study, which also gives the title
  - Outside GEO, sample details come from BioSample, named the way GEO characteristics are
    (`organism part` → `organism.part`). A BioSample value fills a blank column but never replaces one.
- dbGaP studies go to failed.txt as controlled access.
- A run with no FASTQ files in ENA (10x runs) is still written, with the links blank.
- GSE output is unchanged.

### Build and workbook

- Single-cell runs (the archive labels them `SINGLE CELL`) are left out unless `single_cell: true`,
  and are marked for review when kept. A title that only suggests single cell (scATAC, multiome, 10x)
  is always kept and marked.
- Assay names match however they're written: `ATAC_SEQ` (GEA) matches `ATAC-seq`.
- Studies overview: new `Source` (GEO, ArrayExpress, GEA, Archive) and `Archive study` columns.
  `Samples` counts GSMs for GEO studies and BioSamples for the rest.
- Every study links to its own database; runs and archive studies link to ENA.
- Rows are written by column name, so an older workbook's columns can be in any order.

### Code

- New folders: `sources/` (every outside service: `net.py`, `geo.py`, `ena.py`, `arrayexpress.py`,
  `gea.py`, `biosample.py`), `search/` (`sibyl.py`, `names.py`), and `workbook/` (`build.py`, `reader.py`,
  `extract.py`, `anchises.py`). `gse.py` is now `studies.py`.
- `aeneas.py` only picks each study's route and writes the file; the GEO code moved to `sources/geo.py`.
- A server's reason for an error (ENA answers a bad query with 500) is kept in failed.txt.

### Tests

- 242 tests. They cover every fetch route, the run search, old workbooks, BioSample, and single cell,
  without the internet. Run `python -m pytest`; install with `pip install -e ".[dev]"` so the tests
  use the code in the folder.

## 0.3.0 - Aureus ramus

- New `aeneid search` (sibyl.py): finds GEO studies for any mix of categories in the settings
  (cell line, assay, keyword, organism, date, or one you add), including studies that spell a
  name differently: names, synonyms and misspellings from Cellosaurus, synonyms from the
  settings, and spelling variants (THP-1, THP1, THP 1).
  - Sorts studies into sure and check (with the reason), and writes a table and two GSE lists
    for `aeneid build --gse-file`.
  - `--find` to change a category for one search, `--refresh`, `--offline`, `--out`.
  - Saves GEO's answers and Cellosaurus' names in `search_cache/`.
  - Asks before downloading a net bigger than `search_limit`, and when Cellosaurus can't be reached.
- NCBI API key and email in the settings (`ncbi_api_key`, `ncbi_email`): 10 requests a second instead of 3.
- Settings
  - New: `search`, `search_categories`, `synonyms`, `search_limit`. `synonyms` replaces `cell_line_synonyms`.
  - Nothing lab-specific is built in: empty `assays` / `organisms` keep every assay / organism;
    the example settings have ATAC-seq and Homo sapiens.
  - A table in `settings.yaml` (like `fields`) is merged with the defaults instead of replacing them.
- Build keeps runs SRA labels `OTHER` when their title, library name or description names an assay
  from the settings (`ATACMe_THP1` → ATAC-seq), and flags them for review.
- Code reorganised: `build.py` (the build steps), `net.py` (downloads and retries) and `gse.py`
  (GSE lists and file names); `links.py` moved into `cli.py` and `deps.py` removed.
  No change to what fetch and build write.

## 0.2.0 - Facilis descensus

The project is now **aeneid** (was virgil). The commands are the same: `aeneid fetch` and `aeneid build`.

### Upgrading from 0.1.x

- The GitHub repository is now SnowCattss/aeneid. Old links redirect, but update your copy:
  `git remote set-url origin https://github.com/SnowCattss/aeneid.git`
- Reinstall from the aeneid folder: `pip install .` If you renamed the folder, rebuild
  the virtual environment first; it can't be moved.
- If your settings.yaml has its own `weak_fields` or `untreated_values` line, it replaces
  the default. Add `cell.type` to `weak_fields` and `uninfected` to `untreated_values`.
- SuperSeries .tsv files fetched with 0.1.x are still in your folder and will be added as
  duplicates of their SubSeries. Delete them.

### Renamed

- virgil → aeneid, fetch.py → aeneas.py, workbook.py → anchises.py.
- New gse.py holds what fetch and build share: cleaning GSE numbers, reading list files,
  .tsv file names and message.txt.
- deps.py removed.

### Fetch

- A SuperSeries isn't saved, because it has no samples of its own. Its SubSeries are pulled
  instead, unless they're already on the list, and `build --fetch` adds them.
- New message.txt, next to failed.txt, for notes that aren't failures. Each run adds its
  notes under a dated heading, so earlier notes are kept.
- failed.txt only lists connection and file problems. A bug in the code now stops the run
  instead of being hidden in failed.txt.

### Build

- With `--fetch` or `--gse-file`, only those studies are added. Before, every .tsv in the
  folder was added.
- A study with no runs left after filtering isn't added, and message.txt says why.
- "Left out" says why runs were left out, e.g. `44 assay Hi-C`.
- If there's nothing new to add, the workbook isn't saved again.
- `--redo` keeps a study's "Added on" date and its place on Studies overview.

### Runs overview

- Treatment
  - "percent" is written as %: `DMSO 0.05percent` → `DMSO 0.05%`.
  - A run with no treatment field gets a treatment that other runs in the study name, if
    its title has it (GSE207355). Flagged for review.
  - A treatment at 0h is the untreated baseline: Treatment is None and Others says
    `baseline for: <treatment>`, so two time courses don't merge. Flagged for review.
- Genotype is read from the title when there's no genotype field (WT, KO, KD, OE, and
  guides like sgSpi1 or shCtrl). It goes in Others as `genotype (from title)` and is
  flagged for review (GSE199827).
- Cell line
  - A trailing "cells" and loose punctuation are cut: `MV-4-11- cells` → `MV-4-11`.
  - cell.type is now a weak field: still used, but flagged for review.
- `uninfected` is now one of the default untreated words.

### Studies overview

- varying_fields (growth_protocol) are compared within each cell line, and shown as
  `version N of M (see Raw)` instead of the full text.
- "What the experiment compares" lists the cell lines, then what changes within each one,
  and names the Others fields that differ.

### Review

- A cell is red only while its row's Review cell starts with `NEEDS REVIEW:` and lists
  that exact column. Delete `NEEDS REVIEW:` once you've checked a row and the red goes.
- The "rows need reviewing" count skips rows that have been checked.

### Tests

- New pytest test suite (136 tests). Run `pytest` from the aeneid folder.

## 0.1.2 – Selva oscura

- Review cells now show red in Excel

## 0.1.1 - Selva oscura

- FASTQ links are looked up once per SRA study instead of once per run
  (GSE172335: 6 requests instead of 285), with run by run lookups only if a
  study request fails.
- Red review cells now show in Excel (they only showed in OnlyOffice prior).
- Downloads that time out partway through are retried.

## 0.1.0 – Selva oscura

First working version: `virgil fetch`, `virgil build`, the Studies overview,
Runs overview and Raw sheets, `--redo` and `-v`.