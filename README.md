# Aeneid

Finds studies in GEO and the run archives (SRA, ENA, DDBJ), fetches their run metadata and creates (or updates) one workbook

## Features

`aeneid` currently can:

- Search for studies on any set of things (cell line, assay, keyword, organism, date, or a
  category you add in the settings), without missing studies that spell a name differently:
  other names and known misspellings come from Cellosaurus and the settings, and spelling
  variants are added (`THP-1`, `THP1`, `THP 1`).
- Search GEO and the run archives together. The run search finds studies GEO doesn't have
  (ArrayExpress, the Genomic Expression Archive, and archive studies with no write-up at all),
  and runs labelled `OTHER` whose title names the assay.
- Sort the studies found into **sure** and **check**, with the reason for each check,
  and write lists that `aeneid build` reads, so sure ones can be added while the rest are checked.
  Controlled-access (dbGaP) studies are listed in the table but left out of the lists.
- Write a record of each search (date, every query, every count) for a methods section.
- Download run metadata for any study: a GEO series (`GSE`), an ArrayExpress experiment
  (`E-MTAB-`), a Genomic Expression Archive experiment (`E-GEAD-`) or an archive study
  (`SRP`, `ERP`, `DRP`), one at a time, as a list, or from a text file. Files made by `dante` are read too.
- Keep only the runs that belong to each series, even when an SRA study is
  shared with other GEO series.
- Add FASTQ links from ENA (`fastq_ftp`, `fastq_aspera`, `fastq_md5`).
- Keep going when a study fails and list the failures with the reason in `failed.txt`.
- Filter runs by assay and organism, set in `settings.yaml` (empty means every one).
  A run labelled `OTHER` is kept when its title names the assay (`ATACMe_THP1` → ATAC-seq), and flagged.
  Single-cell runs are left out unless `single_cell` is on.
- Pick out the cell line, treatment, time and other conditions for each run,
  whatever each study calls them, using lists of field names in the settings.
- Split a time out of the treatment text (`20 mM NAG for 24h` → `20 mM NAG`, `24h`).
- Suggest a summary of each study: where it's from, cell lines, number of conditions, samples
  and runs, library layout, and a suggested comparison.
- Merge new studies into an existing workbook without touching rows already
  there, back up the workbook before each save, and redo a single study on request.
- Link every run, study, archive study and PubMed ID to its page.

## Workflow

### Search

```mermaid
flowchart TD
    A["search: in settings.yaml, or --find"] --> B["Every name for each value"]
    N1["Cellosaurus: names, synonyms, misspellings"] --> B
    N2["synonyms: in settings.yaml"] --> B

    subgraph S["aeneid search"]
        B --> C["Add spelling variants: THP-1, THP1, THP 1"]
        C --> D["GEO: one net per category with net: true, matching any of its names"]
        C --> R["Run archives: runs labelled with the assay, and runs labelled OTHER that name it"]
        E["Exact filters: organism, date"] --> D
        E --> R
        D --> F["Study summaries"]
        R --> RG["Runs grouped into studies: GSE, E-MTAB, E-GEAD, or the archive study"]
        F --> M["Merged by study number, saved in search_cache"]
        RG --> M
        M --> G{"Found by every net?"}
        G -- no --> X["Left out"]
        G -- yes --> H{"For every category, a name in the titles, summary or runs, or the archive's assay label?"}
        H -- yes --> SURE["sure"]
        H -- "no, only a misspelling, or only labelled OTHER" --> CHECK["check, with the reason"]
    end

    SURE --> L1["search_NAME_sure.txt"]
    CHECK --> L2["search_NAME_check.txt"]
    SURE --> T["search_NAME.tsv: every study, its source, why it's check, names found"]
    CHECK --> T
    M --> REC["search_NAME_record.txt: date, queries, counts"]
    L1 --> BU["aeneid build --study-file"]
    L2 -. once checked .-> BU

    style A fill:#fce4e4,stroke:#b22222,color:#222
    style BU fill:#e2f0e2,stroke:#39804a,color:#222
```

`aeneid build --study-file` downloads the studies in the list (below) and adds them to the workbook.

### Fetch and build

```mermaid
flowchart TD
    A["Study numbers or a list file"] --> K0{"Which kind of study?"}

    subgraph F["aeneid fetch"]
        K0 -- GSE --> G1["GEO series and samples; runs from the SRA run table"]
        K0 -- E-MTAB --> G2["ArrayExpress record; runs from ENA by its archive study"]
        K0 -- E-GEAD --> G3["GEA entry; runs from ENA by the runs it lists"]
        K0 -- "SRP, ERP, DRP" --> G4["Runs from ENA by the archive study"]
        G1 --> S1["Sample fields from GEO"]
        G2 --> S2["Sample fields from BioSample"]
        G3 --> S2
        G4 --> S2
        S1 --> H["FASTQ links from ENA"]
        S2 --> H
    end

    H --> I["STUDY_complete_metadata.tsv"]
    J["dante .tsv files"] --> I

    subgraph BU["aeneid build"]
        I --> K["Skip studies already in the workbook"]
        K --> L["Filter runs by assay, organism and single cell; keep OTHER runs whose title names the assay"]
        L --> M["Pick cell line, treatment, time, others; mark guesses for review"]
        M --> N["Suggest summary of each study"]
        N --> O["Merge into the workbook, back up, save"]
    end

    O --> P["Workbook: Studies overview, Runs overview, Raw"]

    style A fill:#fce4e4,stroke:#b22222,color:#222
    style J fill:#fce4e4,stroke:#b22222,color:#222
    style P fill:#e2f0e2,stroke:#39804a,color:#222
```

## Installation

### Mac/Linux

Needs Python 3.8 or newer.

1) On a Mac, install Python from [python.org](https://www.python.org/downloads/) or with Homebrew (`brew install python`). Most Linux systems already have it.

> [!NOTE]
> **Mac: "Certificate error".** Python from python.org doesn't come with the certificates it needs for secure downloads. Open **Finder →** 
> **Applications → Python 3.x** and double-click **Install Certificates.command**, then try again. This only has to be done once. (Or delete and use brew)

2) Open terminal where you want aeneid to download, then enter below commands

```bash
git clone https://github.com/SnowCattss/aeneid.git
cd aeneid
git checkout v0.4.0             # the released version; leave out for the newest code (might cause breakage)
python3 -m venv .venv
source .venv/bin/activate
pip install .
cp settings.example.yaml settings.yaml
```

> [!NOTE]
> Each new terminal needs `source .venv/bin/activate` (from the `aeneid` folder) before `aeneid` will run.

### Windows

Needs Python 3.8 or newer.

1) Download Python from [python.org/downloads](https://www.python.org/downloads/)

> [!IMPORTANT]
> Check "Add python.exe to PATH" on the first screen before clicking install
2) Open the downloaded file (e.g. `python-3.x.x-amd64.exe`) and install


3) Download and install Git from [git-scm.com/downloads/win](https://git-scm.com/downloads/win)

4) Open cmd where you want aeneid to download, then enter below commands

```bat
git clone https://github.com/SnowCattss/aeneid.git
cd aeneid
git checkout v0.4.0
py -m venv .venv
.venv\Scripts\activate
pip install .
copy settings.example.yaml settings.yaml
```

### Updating

From the `aeneid` folder, with the virtual environment active:

```bash
git fetch --tags
git checkout v0.4.0
pip install .
```

Then compare your `settings.yaml` with `settings.example.yaml` and copy in any settings that are new
(0.4.0 adds `single_cell` and `run_search_limit`). An unknown setting is reported when aeneid starts.

A workbook from 0.3.0 is updated the first time `build` opens it: `GSE` becomes `Study`, `Samples (GSM)`
becomes `Samples`, and `Source`, and `Archive study` are added at the end. Rows already there aren't changed;
`--redo` a study to fill in its `Archive study`. `--gse-file` still works as another name for `--study-file`.

> [!NOTE]
> Changing the code yourself? Install with `pip install -e .` instead. A plain `pip install .` copies the code
> into `.venv`, so `aeneid` and the tests keep running the old copy until you install again.

## Use

```bash
aeneid search                               # search for what search: in settings.yaml says
aeneid search --find cell_line THP-1 U937   # search these cell lines instead (other categories still from settings)
aeneid search --find keyword LPS --find published 2018:3000   # add a keyword and a date range
aeneid search --find assay              # a category with no values isn't searched: any assay (and no run search)
aeneid search --refresh                 # download the saved answers again (GEO, ENA, GEA)
aeneid search --offline                 # don't ask Cellosaurus; use its saved answer and the settings
aeneid search --out dir_path            # where the table, lists and record go (default: search_results)

aeneid fetch GSE123456 123456           # download studies into tsv_dir (GSE can be left out)
aeneid fetch E-MTAB-12595 E-GEAD-893 DRP005677   # studies from ArrayExpress, GEA and the archives
aeneid fetch --study-file studies.txt   # download every study in a text file (Accepts comma, semicolon, newline, or space separation)
aeneid fetch GSE123456 --out dir_path   # change the destination of .tsv files 

aeneid build                            # add new studies in tsv_dir to the workbook (will create it if none)
aeneid build --fetch GSE123456          # download given, then build workbook (GSE can be left out)
aeneid build --study-file studies.txt   # download from list, then build workbook (Accepts comma, semicolon, newline, or space separation)
aeneid build --redo 123456              # remove a study from the workbook and add it again
aeneid build -v                         # also list each run that needs review, and why
aeneid build --no-links                 # does not offer to open links for new studies, also in settings.yaml

aeneid --help                           # the commands
aeneid search --help                    # search switches
aeneid fetch --help                     # fetch switches
aeneid build --help                     # build switches 
```

A search, then adding what it found:

```bash
aeneid search --find cell_line THP-1
aeneid build --study-file search_results/search_thp1_atacseq_homosapiens_sure.txt
# open search_results/search_thp1_atacseq_homosapiens.tsv, look at the check studies, then
aeneid build --study-file search_results/search_thp1_atacseq_homosapiens_check.txt
```

## Searching

What a search looks for is `search:` in `settings.yaml`, one list per category. Values in a
category are joined with OR, different categories joined with AND: `cell_line: [THP-1, U937]` and
`assay: [ATAC-seq]` finds studies of THP-1 or U937 that are ATAC-seq. `--find` replaces a
category for one search.

How each category is searched is in `search_categories:`

| Setting        | Means                                                                                     |
| -------------- | ----------------------------------------------------------------------------------------- |
| `names_from`   | where its other names come from: `cellosaurus`, `synonyms` (from settings) or `none`      |
| `net: true`    | GEO is searched for any of its names; spellings are then matched on your computer         |
| `net: false`   | an exact NCBI filter on `ncbi_field` (`ORGN` organism, `PDAT` date), added to every net   |
| `default_from` | the setting used when the category is left empty (`assay` uses `assays`)                  |

To search on something new, add a category, e.g. `disease: {names_from: synonyms, net: true}`,
list its other names under `synonyms: disease:`, and use it in `search:` or with `--find disease AML`.

### The run search

GEO only has studies submitted to GEO. The run archives (SRA, ENA and DDBJ share their runs) have every
run, so the search also asks ENA for runs, cast by the assay:

- runs labelled with the assay (`library_strategy` ATAC-seq), and
- runs labelled `OTHER` whose experiment title names the assay.

The organism and date filters are added to both. Each run is given its study by its best write-up:
the GSE or E-MTAB it names, else the E-GEAD that lists it, else its archive study (`SRP`, `ERP`, `DRP`).
The studies are merged with GEO's by study number. A study the run search finds passes the assay, and
passes another category (cell line, keyword) when one of its names is in the runs' cell line, sample
title, experiment title or study title.

The run search needs an assay in the search, and is skipped (with a warning) when a filter has no ENA
field; only organism and date do.

### What each result means

- **sure**: for every category, one of its names is in the study's title, summary, sample titles or
  runs, or the archive labels its runs with the assay.
- **check**: the study was found, but for one category no name is in that text (GEO matched text
  that isn't downloaded, like sample characteristics), the only name is a known misspelling, or its
  only runs are labelled `OTHER`.
- **controlled access**: a dbGaP study. It's in the table so you know it exists, but not in the lists,
  because its reads need an approved application.
- A study one of the nets didn't find is left out: GEO searched for every name and it isn't there.

The table (`search_NAME.tsv`) says where each study is from (`Source`), how many runs the archives have
for it, its archive study, and which searches found it (`Found by`). The record (`search_NAME_record.txt`)
lists the date, every query sent to each database, and how many studies or runs came back.

GEO's, ENA's and GEA's answers and Cellosaurus' names are saved in `search_cache/`, so running a search
again is instant; `--refresh` downloads again. A GEO net bigger than `search_limit` (20,000 studies) or a
run query bigger than `run_search_limit` (200,000 runs) asks first. Human ATAC-seq is about 130,000 runs,
which takes several minutes to download the first time. An NCBI API key (`ncbi_api_key` in
`settings.yaml`) makes downloads from NCBI about three times faster.

## How it's built

| File                       | Job                                                                 |
| -------------------------- | ------------------------------------------------------------------- |
| `cli.py`                   | the `aeneid search` / `fetch` / `build` commands                    |
| `studies.py`               | study numbers, list files and .tsv file names                       |
| `settings.py`              | load `settings.yaml`                                                |
| `aeneas.py`                | fetch: pick each study's route and write the .tsv files             |
| `search/sibyl.py`          | search GEO and the run archives, sort into sure and check           |
| `search/names.py`          | every name for a search value (Cellosaurus, settings)               |
| `sources/net.py`           | downloads: retries, NCBI's rate limit and API key                   |
| `sources/geo.py`           | GEO series and samples, and the SRA run table                       |
| `sources/ena.py`           | ENA: run searches, counts and FASTQ links                           |
| `sources/arrayexpress.py`  | ArrayExpress study records                                          |
| `sources/gea.py`           | Genomic Expression Archive entries and the runs they list           |
| `sources/biosample.py`     | BioSample: what each sample is, for studies outside GEO             |
| `workbook/build.py`        | the steps of a build                                                |
| `workbook/reader.py`       | read the .tsv files                                                 |
| `workbook/extract.py`      | the rules that make each overview row                               |
| `workbook/anchises.py`     | write and merge the Excel workbook                                  |

Run the tests with `python -m pytest` from the aeneid folder (`pip install -e ".[dev]"` installs pytest).

## Known limitations

- Renamed sheets, renamed headers or moved columns aren't detected; `build` either stops with an error (without changing the file) or writes new rows under the wrong headers.
- Conditional formatting added in Excel is removed on the next build.
- Search reads GEO's study summaries and the runs' titles, not each sample's details. A study that names THP-1
  in one part and ATAC-seq in another (common in a SuperSeries, whose SubSeries build adds one by one) is
  still found, so check the cell lines of new studies in the workbook.
- A SuperSeries, and a study that's in the workbook but has no .tsv in `tsv_dir`, stay in the search lists
  as new: only a .tsv counts as pulled. Building them again changes nothing.
- A run labelled `OTHER` is only found by the run search when its experiment title names the assay.
- A misspelling that isn't in Cellosaurus or your synonyms is only found if another name matches.
- Studies outside GEO get their sample details from BioSample, which is often thinner than GEO's: titles
  like "Human sample from Homo sapiens", one BioSample shared by many runs, or the cell line and treatment
  only in the experiment title or library name. These rows are marked for review. BioSample
  placeholders (`missing: lab stock`, `not applicable`) can show up in the Raw sheet.
- If GEA can't be reached, its studies are named by their archive study (`DRP`) for that search.
- Single-cell runs from 10x often have no FASTQ links in ENA, so those cells are blank.
- The run column in the .tsv files is still called `SRR`, also for ERR and DRR runs.

See the issues page for the full list.


## Credit

Fetching follows the approach of [dante](https://github.com/VanBortleLab/dante)(VanBortle Lab). 
Data comes from NCBI GEO, SRA and BioSample, the European Nucleotide Archive, ArrayExpress (BioStudies)
and DDBJ's Genomic Expression Archive; cell line names from [Cellosaurus](https://www.cellosaurus.org).

## License

MIT, see `LICENSE`.
