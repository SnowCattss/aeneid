"""Read the <study>_complete_metadata.tsv files in a folder"""

import csv
from pathlib import Path

from ..studies import STUDY_IN_NAME


# ---------- Main Functions ----------
def read_tsv_folder(folder, skip_studies= (), only_studies= None):
    """ Returns ({study: [run rows]}, [problem messages])
    Each row is a dict of column name -> text. 
    Studies in skip_studies (in workbook already) are't read
    If only_studies is given, only those are read"""

    folder= Path(folder)
    
    if not folder.is_dir():
        raise FileNotFoundError(f"Folder not found: {folder}")

    studies= {}
    problems= []
    
    # Sorted so the studies are always read in the same order
    for path in sorted(folder.glob("*.tsv")):
        match= STUDY_IN_NAME.search(path.name)

        if not match:
            problems.append(f"{path.name}: no study number in the file name, skip")
            continue

        study= match.group(0).upper()

        if study in skip_studies or (only_studies is not None and study not in only_studies):
            continue
    
        try:
            rows= read_one_file(path)
        
        except(OSError, UnicodeDecodeError, csv.Error) as error:
            problems.append(f"{path.name}: couldn't read ({error}), skipped")
            continue

        if not rows:
            problems.append(f"{path.name}: no runs in file, skip")
            continue

        #two files for the same GSE: keep each run once, so counts aren't doubled
        have= {run["SRR"] for run in studies.get(study, [])}
        new_rows= [row for row in rows if row["SRR"] not in have]
        
        if have:
            problems.append(f"{path.name}: another file for {study}, {len(new_rows)} new runs taken from it")
        studies.setdefault(study, []).extend(new_rows)
    
    return studies, problems
    

# ---------- Helper Functions ----------
def read_one_file(path):
    """Read one .tsv into a list of dicts, values without outer spaces. Rows without SRR are dropped"""
    # utf-8-sig also reads files Excel saved with a hidden marker at the start
    
    with open(path, encoding= "utf-8-sig", newline= "") as handle:
        rows= list(csv.DictReader(handle, delimiter= "\t"))

    
    cleaned= []

    for row in rows:
        row= {key: (value or "").strip() for key, value in row.items() if key}

        if row.get("SRR"):
            cleaned.append(row)
    
    return cleaned