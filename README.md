# Aeneid

Finds GEO studies, fetches their run metadata and creates (or updates) one workbook

## Features

`aeneid` currently can:

- Search GEO for studies on any set of things (cell line, assay, keyword, organism,
  date, or a category you add in the settings), without missing studies that spell
  a name differently: other names and known misspellings come from Cellosaurus
  and the settings, and spelling variants are added (`THP-1`, `THP1`, `THP 1`).
- Sort the studies found into **sure** and **check**, with the reason for each check,
  and write lists that `aeneid build` reads, so sure ones can be added while the rest are checked.
- Download GEO and SRA metadata for one study, a list of studies, or a text
  file of GSE numbers or read files already made by `dante`.
- Keep only the runs that belong to each series, even when an SRA study is
  shared with other GEO series.
- Add FASTQ links from ENA (`fastq_ftp`, `fastq_aspera`, `fastq_md5`).
- Keep going when a study fails and list the failures with the reason in `failed.txt`.
- Filter runs by assay and organism, set in `settings.yaml` (empty means every one).
  A run SRA labels `OTHER` is kept when its title names the assay (`ATACMe_THP1` → ATAC-seq), and flagged.
- Pick out the cell line, treatment, time and other conditions for each run,
  whatever each study calls them, using lists of field names in the settings.
- Split a time out of the treatment text (`20 mM NAG for 24h` → `20 mM NAG`, `24h`).
- Suggest a summary of each study: cell lines, number of conditions, samples and runs,
  library layout, and a suggested comparison.
- Merge new studies into an existing workbook without touching rows already
  there, back up the workbook before each save, and redo a single study on request.
- Link every SRR, GSE and PubMed ID to its page.

## Workflow

### Search

```mermaid
flowchart TD
    A["search: in settings.yaml, or --find"] --> B["Every name for each value"]
    N1["Cellosaurus: names, synonyms, misspellings"] --> B
    N2["synonyms: in settings.yaml"] --> B

    subgraph S["aeneid search"]
        B --> C["Add spelling variants: THP-1, THP1, THP 1"]
        C --> D["One GEO net per category with net: true, matching any of its names"]
        E["Exact filters: organism, date"] --> D
        D --> F["Download study summaries, saved in search_cache"]
        F --> G{"Found by every net?"}
        G -- no --> X["Left out"]
        G -- yes --> H{"For every category, a name in the title, summary or sample titles?"}
        H -- yes --> SURE["sure"]
        H -- "no, or only a misspelling" --> CHECK["check, with the reason"]
    end

    SURE --> L1["search_NAME_sure.txt"]
    CHECK --> L2["search_NAME_check.txt"]
    SURE --> T["search_NAME.tsv: every study, why it's check, names found"]
    CHECK --> T
    L1 --> BU["aeneid build --gse-file"]
    L2 -. once checked .-> BU

    style A fill:#fce4e4,stroke:#b22222,color:#222
    style BU fill:#e2f0e2,stroke:#39804a,color:#222
```

`aeneid build --gse-file` downloads the studies in the list (below) and adds them to the workbook.

### Fetch and build

```mermaid
flowchart TD
    A["GSE accession(s) or a GSE list file"] --> B

    subgraph F["aeneid fetch"]
        B["GEO series and sample metadata"] --> C["Identify the SRA study (SRP)"]
        C --> D["Retrieve SRA RunInfo metadata"]
        D --> E["Keep this series' runs: map GSM → SRX → SRR"]
        E --> G["Parse sample characteristics"]
        G --> H["Retrieve FASTQ URLs from ENA"]
    end

    H --> I["GSExxxxx_complete_metadata.tsv"]
    J["dante .tsv files"] --> I

    subgraph BU["aeneid build"]
        I --> K["Skip studies already in the workbook"]
        K --> L["Filter runs by assay and organism; keep OTHER runs whose title names the assay"]
        L --> M["Pick cell line, treatment, time, others; mark guesses for review"]
        M --> N["Suggest summary of each study"]
        N --> O["Merge into the workbook, back up, save"]
    end

    O --> P["Workbook: Studies overview, Runs Overview, Raw"]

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
git checkout v0.3.0             # the released version; leave out for the newest code (might cause breakage)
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
git checkout v0.3.0
py -m venv .venv
.venv\Scripts\activate
pip install .
copy settings.example.yaml settings.yaml
```

### Updating

From the `aeneid` folder, with the virtual environment active:

```bash
git fetch --tags
git checkout v0.3.0
pip install .
```

Then compare your `settings.yaml` with `settings.example.yaml` and copy in any settings that are new
(0.3.0 adds `search`, `search_categories`, `synonyms`, `search_limit`, `ncbi_api_key` and `ncbi_email`;
`cell_line_synonyms` is replaced by `synonyms`). An unknown setting is reported when aeneid starts.

## Use

```bash
aeneid search                               # search GEO for what search: in settings.yaml says
aeneid search --find cell_line THP-1 U937   # search these cell lines instead (other categories still from settings)
aeneid search --find keyword LPS --find published 2018:3000   # add a keyword and a date range
aeneid search --find assay              # a category with no values isn't searched: any assay
aeneid search --refresh                 # download GEO's answer again instead of using the saved one
aeneid search --offline                 # don't ask Cellosaurus; use its saved answer and the settings
aeneid search --out dir_path            # where the table and lists go (default: search_results)

aeneid fetch GSE123456 123456           # download studies into tsv_dir (GSE can be left out)
aeneid fetch --gse-file gses.txt        # download every GSE in a text file (Accepts comma, semicolon, newline, or space separation)
aeneid fetch GSE123456 --out dir_path   # change the destination of .tsv files 

aeneid build                            # add new studies in tsv_dir to the workbook (will create it if none)
aeneid build --fetch GSE123456          # download given, then build workbook (GSE can be left out)
aeneid build --gse-file gses.txt        # download from list, then build workbook (Accepts comma, semicolon, newline, or space separation)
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
aeneid build --gse-file search_results/search_thp1_atacseq_homosapiens_sure.txt
# open search_results/search_thp1_atacseq_homosapiens.tsv, look at the check studies, then
aeneid build --gse-file search_results/search_thp1_atacseq_homosapiens_check.txt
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

What each result means:

- **sure**: every category has one of its names in the study's title, summary or sample titles.
- **check**: GEO found the study, but for one category either no name is in that text (GEO matched
  text that isn't downloaded, like sample characteristics) or the only name is a known misspelling.
- A study one of the nets didn't find is left out: GEO searched for every name and it isn't there.

GEO's answers and Cellosaurus' names are saved in `search_cache/`, so running a search again is
instant; `--refresh` downloads again. A net bigger than `search_limit` (20000) asks first. An NCBI
API key (`ncbi_api_key` in `settings.yaml`) makes downloads from NCBI about three times faster.

## How it's built
| File          | Job                                                  |
| ------------- | ---------------------------------------------------- |
| `cli.py`      | the `aeneid search` / `fetch` / `build` commands     |
| `sibyl.py`    | search GEO and sort the studies into sure and check  |
| `names.py`    | every name for a search value (Cellosaurus, settings)|
| `aeneas.py`   | download from GEO, SRA and ENA & write the .tsv files|
| `net.py`      | downloads: retries, NCBI's rate limit and API key    |
| `build.py`    | the steps of a build                                 |
| `reader.py`   | read the .tsv files                                  |
| `extract.py`  | the rules that make each overview row                |
| `anchises.py` | write and merge the Excel workbook                   |
| `gse.py`      | GSE numbers, list files and .tsv file names          |
| `settings.py` | load `settings.yaml`                                 |


## Known limitations

- Renamed sheets, renamed headers or moved columns aren't detected; `build` either stops with an error (without changing the file) or writes new rows under the wrong headers.
- Conditional formatting added in Excel is removed on the next build.
- Search reads GEO's study summaries, not each run. A study that names THP-1 in one part and ATAC-seq
  in another (common in a SuperSeries, whose SubSeries build adds one by one) is still found, so
  check the cell lines of new studies in the workbook.
- Search only finds studies in GEO; data only in SRA or ENA isn't found.
- A misspelling that isn't in Cellosaurus or your synonyms is only found if another name matches.

See the issues page for the full list.


## Credit

Fetching follows the approach of [dante](https://github.com/VanBortleLab/dante)(VanBortle Lab). 
Data comes from NCBI GEO, NCBI SRA and ENA; cell line names from [Cellosaurus](https://www.cellosaurus.org).

## License

MIT, see `LICENSE`.