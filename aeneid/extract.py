"""
Rules:
- A value copied straight from a labelled GEO field is trusted.
- A value the tool had to work out (a time read out of free text, "untreated" turned into None, a vague field like source_name) is still written, but its column name goes in Review, which turns the cell red in the workbook.
- empty_value ("None") is only written when the data shows nothing is there. If the tool can't tell, the cell is left blank and marked for review.
"""

import re

#Finds times like "24 h", "24h", "0.5 hr", "30 min", "2 days", "LPS-1h".
TIME= r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|min|mins|minutes|d|day|days)(?![A-Za-z])"
TIME_PATTERN= re.compile(TIME, re.IGNORECASE)
TIME_WITH_JOINER= re.compile(r"[\s,;:_-]*(?:for\s+)?" + TIME, re.IGNORECASE)

# The the raw unit -> the short form used in the sheet.
UNIT_NAMES= {
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "min": "min", "mins": "min", "minutes": "min",
    "d": "d", "day": "d", "days": "d",
}

GENOTYPE_WORDS= {"wt", "ko", "kd", "oe", "het", "mut"}
GUIDE_PATTERN= re.compile(r"(?:sg|sh|si)[A-Z0-9][A-Za-z0-9]*")

CONDITION_COLUMNS= ["Cell_line", "Treatment", "Time", "Others"]

def build_overview_rows(gse, runs, settings):
    kept= []
    left_out= {}

    for run in runs:
        reason= why_left_out(run, settings)

        if reason:
            left_out[reason]= left_out.get(reason, 0) + 1
        
        else:
            kept.append(run)

    study_treatments= []

    for run in kept:
        treatment, _= first_value(run, settings["fields"]["Treatment"], settings)

        if treatment and treatment.lower() not in settings["untreated_values"] and treatment not in study_treatments:
            study_treatments.append(treatment)

    varying= []
    
    for column in settings["varying_fields"]:
        values= {clean(get_field(run, column), settings) for run in kept}

        if len(values) >1:
            varying.append(column)

    rows= [overview_row(gse, run, study_treatments, varying, settings) for run in kept]
    return rows, left_out

def why_left_out(run, settings):
    
    if run.get("LibraryStrategy") not in settings["assays"]:
        return f"assay {run.get('LibraryStrategy') or 'unknown'}"

    if run.get("organism") not in settings["organisms"]:
        return f"organism {run.get('organism') or 'unknown'}"

    return None

def overview_row(gse, run, study_treatments, varying, settings):
    """Overview values for one run"""
    empty= settings["empty_value"]
    review= []

    cell_line, check_cell_line= pick_cell_line(run, settings)

    if check_cell_line:
        review.append("Cell_line")

    treatment, check_treatment= pick_treatment(run, study_treatments, settings)
    time, check_time= pick_time(run, treatment, settings)

    if check_time and treatment== empty:
        check_treatment= True

    if treatment and treatment!= empty and len(find_time(treatment))== 1:
        without_time= remove_time(treatment)

        if without_time:
            treatment= without_time
            check_treatment= True

    others= build_others(run, varying, settings)

    # A treatment at 0h is untreated baseline.
    # Others keeps which treatment it's the baseline for
    # (GSE172299: brequinar and estrogen withdrawal) don't merge into one condition.
    if treatment and treatment!= empty and time in ("0h", "0min", "0d"):
        others= "; ".join(part for part in (f"baseline for: {treatment}", others) if part)
        treatment= empty
        check_treatment= True

    if check_treatment:
        review.append("Treatment")
    if check_time:
        review.append("Time")

    # Some studies only put the genotype in the title (GSE199827: THP1_KO_VSV_6h) it's flagged.
    if not clean(get_field(run, "genotype"), settings):
        genotype= genotype_from_title(run.get("title", ""))

        if genotype:
            others= "; ".join(part for part in (others, f"genotype (from title): {genotype}") if part)
            review.append("Others")

    return {
        "SRR": run["SRR"],
        "GSE": gse,
        "Title": run.get("title", ""),
        "Cell_line": cell_line,
        "Treatment": treatment,
        "Time": time,
        "Others": others or empty,
        "Review": ("NEEDS REVIEW: " + ", ".join(review)) if review else "",
    }

def pick_treatment(run, study_treatments, settings):
    empty= settings["empty_value"]
    treatment, _= first_value(run, settings["fields"]["Treatment"], settings)
    treatment= tidy_units(treatment)

    if treatment:
    # "NT", "untreated", "control" -> None but should be confirmed.
        if treatment.lower() in settings["untreated_values"]:
            return empty, True
        return treatment, False

    if study_treatments:
        # Some runs only name their treatment in the title, using a word other runs have in their treatment field (GSE207355: TS169_05_THP1_CCS1477_6h_100nM)
        from_title= treatment_from_title(run.get("title", ""), study_treatments)

        if from_title:
            return from_title, True
        return empty, False

    if run.get("treatment_protocol"):
        return "", True

    return empty, True

def treatment_from_title(title, study_treatments):
    words= {word.lower() for word in re.split(r"[_\-\s]+", title or "")}
    found= [treatment for treatment in study_treatments if treatment.lower() in words]

    return found[0] if len(found)== 1 else ""

def pick_cell_line(run, settings):
    """(cell_line, needs review). Vague fields are flagged"""
    cell_line, source= first_value(run, settings["fields"]["Cell_line"], settings)
    return tidy_cell_line(cell_line), (not cell_line or source in settings["weak_fields"])

def tidy_cell_line(text):
    """only drops a trailing 'cell'/'cells' and loose punctuation
    'MV-4-11- cells' -> 'MV-4-11', 'OPM2 cells' -> 'OPM2'"""
    text= re.sub(r"\s+cells?$", "", text.strip(), flags= re.IGNORECASE)
    return text.strip(" -_,;:")

def pick_time(run, treatment, settings):
    empty= settings["empty_value"]
    time, _= first_value(run, settings["fields"]["Time"], settings)
    
    if time:
        return tidy_time(time) or time, False

    texts= [run.get("title", "")] if treatment== empty else [treatment, run.get("title", "")]

    # Look for a time in the treatment text, then in the title
    for text in texts:
        times= find_time(text)
        
        if len(times)> 1:
            #won't pick if more than one time
            return "", True
        if times:
            return times[0], True

    # Untreated runs have no treatment time
    if treatment== empty:
        return empty, False
    return "", True

def genotype_from_title(title):
    found= []

    for word in re.split(r"[_\-\s]+", title or ""):
        if word.lower() in GENOTYPE_WORDS or GUIDE_PATTERN.fullmatch(word):
            found.append(word)

    return ", ".join(found)

def remove_time(text):
    return TIME_WITH_JOINER.sub("", text).strip(" ,;:_-")

def find_time(text):
    """Every time in the text, tidied"""
    return [f"{plain_number(number)}{UNIT_NAMES[unit.lower()]}"
            for number, unit in TIME_PATTERN.findall(text or "")]

def tidy_time(text):
    match= TIME_PATTERN.fullmatch(text.strip())

    if not match:
        return ""
    
    return f"{plain_number(match.group(1))}{UNIT_NAMES[match.group(2).lower()]}"

def plain_number(text):
    """'0030' -> '30', '0.50' -> '0.5', '24' -> '24'"""

    number= float(text)
    return str(int(number)) if number.is_integer() else str(number)

def build_others(run, varying, settings):
    parts= []

    for column in settings["other_fields"] + varying:
        value= clean(get_field(run, column), settings)

        if value:
            parts.append(f"{column}: {value}")
    
    return "; ".join(parts)

def first_value(run, columns, settings):
    for column in columns:
        value= clean(get_field(run, column), settings)

        if value:
            return value, column
    
    return "", None

def clean(value, settings):
    value= (value or "").strip()
    
    if value.lower() in settings["ignore_values"]:
        return ""
    
    return value

def get_field(run, column):
    if column in run:
        return run[column]
    
    wanted= column.lower()
    for name, value in run.items():
        if name.lower()== wanted:
            return value
    
    return ""

def distinct(values):
    seen= []
    
    for value in values:
        if value and value not in seen:
            seen.append(value)
    
    return seen

def study_summary(gse, runs, rows, left_out):
    kept_srrs= {row["SRR"] for row in rows}
    kept_runs= [run for run in runs if run["SRR"] in kept_srrs]

    layouts= sorted({run.get("LibraryLayout", "").title() for run in kept_runs} - {""})
    conditions= {tuple(row[column] for column in CONDITION_COLUMNS) for row in rows}
    review= ["What the experiment compares"]

    if any("Cell_line" in row["Review"] for row in rows):
        review.insert(0, "Cell line(s)")

    if any(name in row["Review"] for row in rows for name in ("Treatment", "Time", "Others")):
        review.insert(-1, "Conditions")

    first= runs[0]
    return {
        "GSE": gse,
        "Cell line(s)": ", ".join(distinct(row["Cell_line"] for row in rows)),
        "Conditions": len(conditions),
        "Samples (GSM)": len({run.get("GSM") for run in kept_runs}),
        "Runs (SRR)": len(rows),
        "Library layout": " / ".join(layouts),
        "What the experiment compares": suggest_comparison(rows),
        "Review": "NEEDS REVIEW: " + ", ".join(review),
        "Series title": first.get("series_title", ""),
        "PMID": first.get("series_pubmed_id", ""),
        "Left out": "; ".join(f"{count} {reason}" for reason, count in sorted(left_out.items())),
    }

def suggest_comparison(rows):

    """Uses what changes between runs to suggest what the study is looking at"""
    parts= []

    for column in ("Cell_line", "Treatment", "Time"):
        values= distinct(row[column] for row in rows)

        if len(values) >1:
            parts.append(f"{column.replace('_', ' ')}: {' vs '.join(values)}")
    
    if len(distinct(row["Others"] for row in rows)) >1:
        parts.append("other conditions differ (see Others)")
    
    return "; ".join(parts)

def tidy_units(text):
    """'DMSO 0.05percent' -> 'DMSO 0.05%'"""
    return re.sub(r"(\d)\s*percent\b", r"\1%", text, flags= re.IGNORECASE)
