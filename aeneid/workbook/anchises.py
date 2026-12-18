"""Write everything into one Excel workbook without touching what is already there"""

import datetime
import os
import shutil
import warnings
from pathlib import Path

import openpyxl
from openpyxl.formatting.formatting import ConditionalFormattingList
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..studies import ENA_LINK, kind_of, link_for

# ---------- Constants ----------

STUDIES= "Studies overview"
RUNS= "Runs overview"
RAW= "Raw"

# Column order, change these to change layout
STUDY_COLUMNS= ["Study", "Source", "Cell line(s)", "Conditions", "Samples", "Runs (SRR)",
                "Library layout", "What the experiment compares", "Review",
                "Series title", "PMID", "Archive study", "Left out", "Added on"]

RUN_COLUMNS= ["SRR", "Study", "Title", "Cell_line", "Treatment", "Time", "Others", "Review"]

# Headers from before 0.4.0, rename when an older workbook is opened
OLD_HEADERS= {"GSE": "Study", "Samples (GSM)": "Samples"}

# Columns that can turn red
REVIEWABLE= {
    STUDIES: STUDY_COLUMNS[STUDY_COLUMNS.index("Cell line(s)"):STUDY_COLUMNS.index("Review")],
    RUNS: RUN_COLUMNS[RUN_COLUMNS.index("Title"):RUN_COLUMNS.index("Review")],
}

WRAPPED= {STUDIES:["What the experiment compares"], RUNS: ["Others"]}
REVIEW_PREFIX= "NEEDS REVIEW: "

RED= PatternFill(bgColor="FFF4B6B6")
HEADER_FILL= PatternFill("solid", fgColor="305496")
HEADER_FONT= Font(bold=True, color="FFFFFF")
LINK_FONT= Font(color="0563C1", underline="single")

PUBMED_LINK= "https://pubmed.ncbi.nlm.nih.gov/{}/"

# ---------- Main Functions ----------

def open_or_create(path):
    """Open the workbook, or start a new one, with the three sheets and their headers
    An old workbook gets its old headers renamed and any new columns added at the end"""
    path= Path(path)

    if path.exists():
        # Excel and open office add weird formatting rules, aeneid adds it's own rules so warning not needed
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            workbook= openpyxl.load_workbook(path)
    else:
        workbook= openpyxl.Workbook()
        workbook.remove(workbook.active) # Removes the empty sheet it spawns with

    for name, columns in ((STUDIES, STUDY_COLUMNS), (RUNS, RUN_COLUMNS), (RAW, ["Study"])):

        if name not in workbook.sheetnames:
            workbook.create_sheet(name).append(columns)
        else: 
            upgrade_header(workbook[name], columns)
    
    return workbook

def studies_already_done(workbook):
    """Every study in Studies overview"""
    sheet= workbook[STUDIES]
    study= header(sheet).index("Study")

    return {row[study] for row in sheet.iter_rows(min_row= 2, values_only= True) if row[study]}

def count_needing_review(workbook):
    """Rows on Runs overview still marked NEEDS REVIEW. A checked row has it deleted"""
    sheet= workbook[RUNS]
    review= header(sheet).index("Review")

    return sum(1 for row in sheet.iter_rows(min_row= 2, values_only= True)
               if str(row[review] or "").upper().startswith(REVIEW_PREFIX))

def add_runs(workbook, study, overview_rows, raw_rows):
    """Append new runs to Runs overview and Raw. Skips any already there. Return how many were added"""
    sheet= workbook[RUNS]
    names= header(sheet)
    srr= names.index("SRR")
    existing= {row[srr] for row in sheet.iter_rows(min_row= 2, values_only= True) if row[srr]}
    added= 0

    for row in overview_rows:

        if row["SRR"] in existing:
            continue

        row= {**row, "Review": review_text(row["Review"])}
        sheet.append([row.get(name, "") for name in names])
        existing.add(row["SRR"])
        added+= 1
    
    add_raw_rows(workbook[RAW], study, raw_rows)
    return added

def update_study(workbook, summary):
    """Write/rewrite the Studies overview; by column name. Columns the summary
    doesn't have are left alone. The first Added on date is kept"""
    sheet= workbook[STUDIES]
    names= header(sheet)
    summary= {**summary, "Review": review_text(summary.get("Review", [])),
                "Added on": datetime.date.today().isoformat()}
    study= names.index("Study")
    added_on= names.index("Added on")

    # Use a row already there or add one
    for number, row in enumerate(sheet.iter_rows(min_row= 2, values_only= True), start= 2):

        if row[study]== summary["Study"]:
            summary["Added on"]= row[added_on] or summary["Added on"] #First date kept

            for column, name in enumerate(names, start= 1):
                if name in summary:
                    sheet.cell(number, column, summary[name])
            
            return
    sheet.append([summary.get(name, "") for name in names])

def remove_study(workbook, study):
    """Delete a study's runs from Runs overview and Raw. Its Studies overview row stays,
    so update_study rewrites it in place and keeps its Added on date. Returns runs removed"""
    removed= 0

    for name in (RUNS, RAW):
        sheet= workbook[name]
        columns= header(sheet)

        if "Study" not in columns:
            continue
        
        study_column= columns.index("Study") +1

        for number in range(sheet.max_row, 1, -1):
            if sheet.cell(number, study_column).value== study:
                sheet.delete_rows(number)
                
                if name== RUNS:
                    removed +=1
    return removed

def format_sheets(workbook):
    """Headers, wrapping, widths, links and red review cells"""
    fill_sources(workbook[STUDIES])

    for sheet in workbook.worksheets:
        for cell in sheet[1]:
            cell.fill= HEADER_FILL
            cell.font= HEADER_FONT
            cell.alignment= Alignment(vertical= "center")

        sheet.freeze_panes= "A2"
        fit_columns(sheet)

    for name, columns in WRAPPED.items():
        sheet= workbook[name]
        wrapped= {header(sheet).index(column) for column in columns}

        for row in sheet.iter_rows(min_row= 2):
            for number, cell in enumerate(row):
                cell.alignment= Alignment(wrap_text= number in wrapped, vertical= "top")

    add_links(workbook)

    for name in (STUDIES, RUNS):
        add_review(workbook[name], REVIEWABLE[name])

def save(workbook, path, backup= True):
    """Back up the old file, then save. Writes a temporary file first, so a failed save
    never leaves a half workbook. Raises PermissionError if the file is open"""
    path= Path(path)

    if backup and path.exists():
        backups= path.parent / "backups"
        backups.mkdir(exist_ok= True)
        stamp= datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(path, backups / f"{path.stem}_{stamp}{path.suffix}")

    temp= path.with_name("~tmp_" + path.name)

    try:
        workbook.save(temp)
        os.replace(temp, path)
    except PermissionError:
        temp.unlink(missing_ok= True)
        raise
  
# ---------- Helper Functions ----------

def upgrade_header(sheet, columns):
    """Rename headers from before 0.4.0. Add any missing columns"""
    for cell in sheet[1]:
        if cell.value in OLD_HEADERS:
            cell.value= OLD_HEADERS[cell.value]

    names= header(sheet)

    for column in columns:
        if column not in names:
            names.append(column)
            sheet.cell(1, len(names), column)

def fill_sources(sheet):
    """Fill a blank Source from the study number for rows added before 0.4.0"""
    names= header(sheet)
    study, source= names.index("Study"), names.index("Source")

    for row in sheet.iter_rows(min_row= 2):
        if row[study].value and not row[source].value:
            row[source].value= kind_of(row[study].value)

def add_raw_rows(sheet, study, raw_rows):
    """Append runs to Raw. Adds a new column if a run has one not seen"""
    columns= [name for name in header(sheet) if name]
    existing= set()

    if "SRR" in columns:
        srr= columns.index("SRR")
        existing= {row[srr] for row in sheet.iter_rows(min_row= 2, values_only= True)}

    for run in raw_rows:
        if run["SRR"] in existing:
            continue

        run= {"Study": study, **run}

        for column in run:
            if column not in columns:
                columns.append(column)
                sheet.cell(1, len(columns), column)

        sheet.append([run.get(column, "") for column in columns])
        existing.add(run["SRR"])

def review_text(review):
    """['Treatment', 'Time'] -> 'NEEDS REVIEW: Treatment, Time', [] -> ''"""
    return REVIEW_PREFIX + ", ".join(review) if review else ""

def fit_columns(sheet, most= 60, check_rows= 500):
    """Widen each column to its longest value, up to most characters"""
    widths= {}

    #mid() stops openpyxl from creating empty rows past end
    for row in sheet.iter_rows(max_row= min(check_rows, sheet.max_row), values_only= True):
        for number, value in enumerate(row, start= 1):
            if value is not None:
                widths[number]= max(widths.get(number, 0), len(str(value)))

    for number, width in widths.items():
        sheet.column_dimensions[get_column_letter(number)].width= min(width+2, most)

def add_links(workbook):
    """Link every run, study, archive study and PubMed ID to its page"""
    runs= workbook[RUNS]
    names= header(runs)
    srr, study= names.index("SRR"), names.index("Study")

    for row in runs.iter_rows(min_row= 2):
        link(row[srr], ENA_LINK.format(row[srr].value) if row[srr].value else None) # added to stop links in empty cells
        link(row[study], link_for(row[study].value) if row[study].value else None)

    studies_sheet= workbook[STUDIES]
    names= header(studies_sheet)
    study, pmid, archive= names.index("Study"), names.index("PMID"), names.index("Archive study")

    for row in studies_sheet.iter_rows(min_row= 2):
        link(row[study], link_for(row[study].value) if row[study].value else None)

        # links the first if a study list more than one
        first_pmid= str(row[pmid].value).split(";")[0] if row[pmid].value else ""
        link(row[pmid], PUBMED_LINK.format(first_pmid) if first_pmid else None)

        first_archive= str(row[archive].value).split(",")[0].strip() if row[archive].value else ""
        link(row[archive], ENA_LINK.format(first_archive) if first_archive else None)

def link(cell, url):
    """Pint a cell at url or take its link away if url is None"""
    cell.hyperlink= None #dropps and link current there

    if url:
        cell.hyperlink= url
        cell.font= LINK_FONT

def add_review(sheet, columns):
    """Turn a cell red while its column is listed after NEEDS REVIEW: in the Review cell.
    Once NEEDS REVIEW: is deleted (or the whole cell), the red goes"""
    names= header(sheet)
    review= f"${get_column_letter(names.index('Review') + 1)}2"
    after_prefix= len(REVIEW_PREFIX) + 1

    # Clears old rules first
    sheet.conditional_formatting= ConditionalFormattingList()

    for name in columns:
        letter= get_column_letter(names.index(name) + 1)
        # Looks for ", Time," in ", Treatment, Time," so a name can't match part of another
        formula= (f'AND(LEFT({review},{len(REVIEW_PREFIX)})="{REVIEW_PREFIX}",'
                  f'ISNUMBER(FIND(", {name},",", "&MID({review},{after_prefix},1000)&",")))')
        sheet.conditional_formatting.add(f"{letter}2:{letter}1048576",
                                         FormulaRule(formula= [formula], fill= RED))

    sheet.auto_filter.ref= sheet.dimensions

def header(sheet):
    """The values in a sheet's first row"""
    return [cell.value for cell in sheet[1]]