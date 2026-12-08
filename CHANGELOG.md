# Changelog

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