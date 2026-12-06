"""Load settings.yaml and fill in anything it leaves out"""

import copy
import logging
from pathlib import Path

import yaml

# ---------- Constants ----------
log= logging.getLogger(__name__)

DEFAULTS= {
    "tsv_dir": "GEO Metadata",
    "workbook": "curated_metadata.xlsx",
    "assays": ["ATAC-seq"],
    "organisms": ["Homo sapiens"],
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
    "cell_line_synonyms": {},
}
# ---------- Main Functions ----------
def load_settings(path):
    """Read the YAML file and return a dict with each setting""" 

    settings= copy.deepcopy(DEFAULTS)

    path= Path(path)

    if not path.exists():
        log.info(f"No {path.name} found, using the default settings")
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
        
        if key== "fields" and isinstance(value, dict):
            settings["fields"].update(value)
        
        else:
            settings[key]= value
    

    if settings["empty_value"] is None:
        settings["empty_value"]= "None"

    # Lowercase now for later comparisons
    for key in ("ignore_values", "untreated_values"):
        settings[key]= [str(value).lower() for value in settings[key]]
    return settings