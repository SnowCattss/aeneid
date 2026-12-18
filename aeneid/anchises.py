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

from .studies import GEO_LINK

# ---------- Constants ----------

STUDIES= "Studies overview"
RUNS= "Runs overview"
RAW= "Raw"

# Column order, change these to change layout
STUDY_COLUMNS= ["GSE", "Cell line(s)", "Conditions", "Samples (GSM)", "Runs (SRR)",
                 "Library layout", "What the experiment compares", "Review",
                 "Series title", "PMID", "Left out", "Added on"]

RUN_COLUMNS= ["SRR", "GSE", "Title", "Cell_line", "Treatment", "Time", "Others", "Review"]

# Columns that can turn red
REVIEWABLE= {
    STUDIES: STUDY_COLUMNS[1:STUDY_COLUMNS.index("Review")],
    RUNS: RUN_COLUMNS[2:RUN_COLUMNS.index("Review")],
}

WRAPPED= {STUDIES:["What the experiment compares"], RUNS: ["Others"]}
REVIEW_PREFIX= "NEEDS REVIEW: "

RED= PatternFill(bgColor="FFF4B6B6")
HEADER_FILL= PatternFill("solid", fgColor="305496")
HEADER_FONT= Font(bold=True, color="FFFFFF")
LINK_FONT= Font(color="0563C1", underline="single")


SRA_LINK= "https://www.ncbi.nlm.nih.gov/sra/{}"
PUBMED_LINK= "https://pubmed.ncbi.nlm.nih.gov/{}/"

# ---------- Main Functions ----------

def open_or_create(path):
    """Open the workbook, or start a new one, with the three sheets and their headers"""
    path= Path(path)

    if path.exists():
        # Excel and open office add weird formatting rules, aeneid adds it's own rules so warning not needed
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            workbook= openpyxl.load_workbook(path)
    else:
        workbook= openpyxl.Workbook()
        workbook.remove(workbook.active) # Removes the empty sheet it spawns with

    for name, columns in ((STUDIES, STUDY_COLUMNS), (RUNS, RUN_COLUMNS), (RAW, ["GSE"])):

        if name not in workbook.sheetnames:
            workbook.create_sheet(name).append(columns)
    
    return workbook

def gses_already_done(workbook):
    """Every GSE in Studies overview"""
    sheet= workbook[STUDIES]

    return {row[0] for row in sheet.iter_rows(min_row= 2, values_only= True) if row[0]}

def count_needing_review(workbook):
    """Rows on Runs overview still marked NEEDS REVIEW. A checked row has it deleted"""
    sheet= workbook[RUNS]
    review= header(sheet).index("Review")

    return sum(1 for row in sheet.iter_rows(min_row= 2, values_only= True)
               if str(row[review] or "").upper().startswith(REVIEW_PREFIX))

def add_runs(workbook, gse, overview_rows, raw_rows):
    """Append new runs to Runs overview and Raw. Skips any already there. Return how many were added"""
    sheet= workbook[RUNS]
    existing= {row[0] for row in sheet.iter_rows(min_row= 2, values_only= True) if row [0]}
    added= 0

    for row in overview_rows:

        if row["SRR"] in existing:
            continue

        row= {**row, "Review": review_text(row["Review"])}
        sheet.append([row[column] for column in RUN_COLUMNS])
        existing.add(row["SRR"])
        added+= 1
    
    add_raw_rows(workbook[RAW], gse, raw_rows)
    return added

def update_study(workbook, summary):
    """Write/rewrite the studies overview
    summary comes from extract.study_summery. A return only reaches a study that's not in workbook or being redone"""
    sheet= workbook[STUDIES]
    summary= {**summary, "Review": review_text(summary.get("Review", []))}
    values= [summary.get(column, "") for column in STUDY_COLUMNS]
    added_on= STUDY_COLUMNS.index("Added on")
    values[added_on]= datetime.date.today().isoformat()

    # Use a row already there or add one
    for number, row in enumerate(sheet.iter_rows(min_row= 2, values_only= True), start= 2):

        if row[0]== summary["GSE"]:
            values[added_on]= row[added_on] or values[added_on] #First date kept

            for column, value in enumerate(values, start= 1):
                sheet.cell(number, column, value)
            
            return
    sheet.append(values)

def remove_study(workbook, gse):
    """Delete a study's runs from Runs overview and Raw. Its Studies overview row stays,
    so update_study rewrites it in place and keeps its Added on date. Returns runs removed"""
    removed= 0

    for name in (RUNS, RAW):
        sheet= workbook[name]
        columns= header(sheet)

        if "GSE" not in columns:
            continue
        
        gse_column= columns.index("GSE") +1

        for number in range(sheet.max_row, 1, -1):
            if sheet.cell(number, gse_column).value== gse:
                sheet.delete_rows(number)
                
                if name== RUNS:
                    removed +=1
    return removed

def format_sheets(workbook):
    """Headers, wrapping, widths, links and red review cells"""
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

def add_raw_rows(sheet, gse, raw_rows):
    """Append runs to Raw. Adds a new column if a run has one not seen"""
    columns= [name for name in header(sheet) if name]
    existing= set()

    if "SRR" in columns:
        srr= columns.index("SRR")
        existing= {row[srr] for row in sheet.iter_rows(min_row= 2, values_only= True)}

    for run in raw_rows:
        if run["SRR"] in existing:
            continue

        run= {"GSE": gse, **run}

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
    """Link every SRR, GSE, and PubMed ID to its page"""
    for srr, gse in workbook[RUNS].iter_rows(min_row= 2, max_col= 2):
        link(srr, SRA_LINK.format(srr.value) if srr.value else None) # added to stop links in empty cells
        link(gse, GEO_LINK.format(gse.value) if gse.value else None)

    studies_sheet= workbook[STUDIES]
    pmid_column= STUDY_COLUMNS.index("PMID")

    for row in studies_sheet.iter_rows(min_row= 2, max_col= pmid_column +1):
        gse, pmid= row[0], row[pmid_column]
        link(gse, GEO_LINK.format(gse.value) if gse.value else None)
        
        #links the first if a study lists more than one
        first_pmid= str(pmid.value).split(";")[0] if pmid.value else ""
        link(pmid, PUBMED_LINK.format(first_pmid) if first_pmid else None)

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