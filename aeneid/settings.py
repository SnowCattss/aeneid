"""Load settings.yaml and fill in anything it leaves out"""

import copy
import logging
import shutil
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

# ---------- Constants ----------
log= logging.getLogger(__name__)

DEFAULTS = {
    "tsv_dir": "GEO Metadata",
    "workbook": "curated_metadata.xlsx",
    "assays": [],
    "organisms": [],
    "single_cell": False,
    "empty_value": "None",
    "fields": {
        "Cell_line": ["cell.line", "cell_line", "cell.type", "tissue", "source_name"],
        "Treatment": ["treatment", "treatment.condition", "agent"],
        "Time": ["time", "timepoint", "time.point"],
    },
    "weak_fields": ["cell.type", "tissue", "source_name"],
    "other_fields": ["genotype", "sgrna", "stimulation", "transfection"],
    "varying_fields": ["growth_protocol"],
    "ignore_values": ["n/a", "na", "--", "-", "hg19", "hg38"],
    "untreated_values": ["nt", "untreated", "control", "none", "no treatment", "mock", "uninfected"],
    "offer_to_open_links": True,
    "ncbi_api_key": "",
    "ncbi_email": "",
    # What search looks for, within a field is OR between cats is AND
    "search": {
        "cell_line": [],
        "assay": [],
        "keyword": [],
        "organism": [],
        "published": [],
    },
    # How cats are searched
    "search_categories": {
        "cell_line": {"names_from": "cellosaurus", "net": True},
        "assay": {"names_from": "synonyms", "net": True, "default_from": "assays"},
        "keyword": {"names_from": "synonyms", "net": True},
        "organism": {"names_from": "none", "net": False, "ncbi_field": "ORGN", "default_from": "organisms"},
        "published": {"names_from": "none", "net": False, "ncbi_field": "PDAT"},
    },
    "synonyms": {},
    "search_limit": 20000,
    # Runs, not studies: human ATAC-seq is about 130,000 runs, human RNA-seq is millions
    "run_search_limit": 200000,
    }

# What Tabula page can change
EDITABLE = {
    "tsv_dir": "text",
    "workbook": "text",
    "assays": "list",
    "organisms": "list",
    "single_cell": "yes/no",
    "search_limit": "number",
    "run_search_limit": "number",
    "ncbi_email": "text",
}

# ---------- Main Functions ----------

def load_settings(path):
    """Read the YAML file and return a dict with each setting""" 

    settings= copy.deepcopy(DEFAULTS)

    path= Path(path)

    if not path.exists():
        log.warning(f"No {path.name} found, using the default settings (every assay and organism). "
        f"Copy settings.example.yaml to {path.name} to use your settings")
        return settings

    try:
        user= yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    
    except yaml.YAMLError as error:
        raise ValueError(f"{path.name} has an error:\n{error}") from error

    if not isinstance(user, dict):
        raise ValueError(f"{path.name} should be a list of 'name: value' lines")  # noqa: TRY004

    for key, value in user.items():
        
        if key not in DEFAULTS:
            log.warning(f"Ignoring unknown setting '{key}' in {path.name} (typo?)")
            continue

        if isinstance(DEFAULTS[key], list) and isinstance(value, str):
            value= [value]
        
        if isinstance(DEFAULTS[key], dict) and isinstance(value, dict):
            # Tables are merged, so adding one category or synonym doesn't drop the rest
            merge(settings[key], value)
        
        else:
            settings[key]= value
    

    if settings["empty_value"] is None:
        settings["empty_value"]= "None"

    # Lowercase now for later comparisons
    for key in ("ignore_values", "untreated_values"):
        settings[key]= [str(value).lower() for value in settings[key]]
    return settings

def save_settings(path, changes):
    """Write changes into settings.yaml. Old file kept as settings.yaml.bak"""
    path= Path(path)
    keeper= YAML()
    keeper.preserve_quotes= True
    keeper.width= 4096
    data= (keeper.load(path.read_text(encoding= "utf-8")) if path.exists() else None) or CommentedMap()

    for key, value in changes.items():
        value = checked(key, value)

        if key == "search":
            search = data.setdefault("search", CommentedMap())

            for category, values in value.items():
                search[category]= as_yaml(values)

        else:
            data[key]= as_yaml(value)

    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))

    temp = path.with_name("~tmp_" + path.name)

    with temp.open("w", encoding= "utf-8") as file:
        keeper.dump(data, file)
    
    temp.replace(path)

# ---------- Helper Functions ----------

def checked(key, value):
    """The value as settings.yaml should hold it"""
    if key== "search":
        if not isinstance(value, dict):
            raise ValueError("search should be categories with their values")
        return {category: checked_list(category, values) for category, values in value.items()}
    
    kind= EDITABLE.get(key)

    if kind is None:
        raise ValueError(f"{key} can't be changed from the pages, change in settings.yaml")
    if kind== "list":
        return checked_list(key, value)
    if kind== "yes/no":
        return bool(value)
    if kind== "number":
        if not str(value).strip().isdigit() or int(value) < 1:
            raise ValueError(f"{key} should be a whole number abouve 0, not '{value}'")
        return int(value)
    
    return str(value).strip()

def checked_list(key, values):
    """List of text values, drop blank"""
    if not isinstance(values, list):
        raise ValueError(f"{key} should be a list")  # noqa: TRY004
    return [str(value).strip() for value in values if str(value).strip()]

def as_yaml(value):
    if isinstance(value, list):
        listed= CommentedSeq(as_yaml(item) for item in value)
        listed.fa.set_flow_style()
        return listed

    if isinstance(value, str) and not isinstance(yaml.safe_load(value), str):
        return DoubleQuotedScalarString(value)

    return value

def merge(base, extra):
    """Add extra into base, tbale inside table. A value in extra wins"""
    for key, value in extra.items():
        if isinstance(base.get(key), dict) and isinstance(value, dict):
            merge(base[key], value)
        else:
            base[key]= value