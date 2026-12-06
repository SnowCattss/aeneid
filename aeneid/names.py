"""Every name a cell line goes by, so a search can find studies that spell it differently.

Names come from Cellosaurus (the official name, its synonyms and known misspellings),
from cell_line_synonyms in settings, and from spelling variants people type
(THP-1, THP1, THP 1). The Cellosaurus answer is saved, so it's looked up once
"""

import datetime
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .net import download_text

log= logging.getLogger(__name__)

# ---------- Constants ----------

CELLOSAURUS_URL= "https://api.cellosaurus.org/search/cell-line"
# id: name, sy: synonyms, ac: accession, ox: species, cc: comments (misspellings), ch: derived lines
CELLOSAURUS_FIELDS= "id,sy,ac,ox,cc,ch"

OFFICIAL, SYNONYM, MISSPELLING, YOURS, VARIANT= "official", "synonym", "misspelling", "yours", "variant"

# ---------- Classes ----------

class CellosaurusUnavailable(Exception):
        """Cellosaurus couldn't be reached. cached says whether a saved copy can be used"""
        def __init__(self, cell_line, reason, cached):
            super().__init__(f"Cellosaurus couldn't be reached for {cell_line} ({reason})")
            self.cached= cached

@dataclass
class CellLineNames:
    """Every name for one cell line, each with its kind (official, synonym, misspelling, yours, variant)"""
    query: str
    accession: str= ""                                  # CVCL_0006
    names: dict= field(default_factory= dict)           # {name: kind}
    related: list= field(default_factory= list)         # derived lines, not searched for yet
    source: str= ""                                     # where the names came from
    saved: str= ""                                      # date the Cellosaurus answer was saved

    def search_terms(self):
        """Names to ask NCBI for, misspellings included"""
        return list(self.names)

# ---------- Main Functions ----------
def get_names(cell_line, cache_dir, settings, offline= False):
    """Every name for cell_line. Asks Cellosaurus (unless offline), then saves its answer.
    offline uses the saved answer if there is one, otherwise only settings and spelling variants.
    Raises CellosaurusUnavailable if Cellosaurus can't be reached, so the caller can ask
    whether to go on offline, and ValueError if Cellosaurus doesn't know the name"""
    cache= Path(cache_dir) / f"names_{normalize(cell_line)}.json"

    if offline:
        names= read_cache(cache) or CellLineNames(cell_line, source= "settings and spelling variants only")
    else:
        try:
            data= json.loads(download_text(CELLOSAURUS_URL, {"q": f'idsy:"{cell_line}"', "fields": CELLOSAURUS_FIELDS, "format": "json"}))
        except (OSError, RuntimeError, ValueError) as error:
            raise CellosaurusUnavailable(cell_line, error, cached= cache.exists()) from error 

        names= from_cellosaurus(data, cell_line)

        if names is None and not yours(cell_line, settings):
            raise ValueError(f"'{cell_line}' isn't in Cellosaurus. Check the spelling, "
                             f"or add it under cell_line_synonyms in settings")

        if names is None:
            log.warning(f"'{cell_line}' isn't in Cellosaurus; using cell_line_synonyms from settings")
            names= CellLineNames(cell_line, source= "settings and spelling variants only")
        else:
            save_cache(cache, names)

    add_names( names, [cell_line], OFFICIAL if not names.names else YOURS)
    add_names(names, yours(cell_line, settings), YOURS)
    add_variants(names)
    return names

# ---------- Helper Functions ----------

def normalize(name):
    """Spellings that differ by case, spaces or
    punctuation compare equal: 'THP-1', 'thp1', 'THP 1' -> 'thp1'"""
    return re.sub(r"[^a-z0-9]", "", name.lower())

def from_cellosaurus(data, cell_line):
    """The entry in a Cellosaurus answer that's this cell line, as CellLineNames, or None.
    An entry whose official name matches wins over one where only a synonym does"""
    wanted= normalize(cell_line)
    entries= data.get("Cellosaurus", {}).get("cell-line-list", [])
    by_official= [entry for entry in entries if normalize(official_name(entry))== wanted]
    by_synonym= [entry for entry in entries if any(normalize(name["value"])== wanted for name in entry.get("name-list", []))]
    matches= by_official or by_synonym

    if not matches:
        return None
    
    entry= matches[0]
    names= CellLineNames(cell_line, accession= entry["accession-list"][0]["value"], source= "Cellosaurus", saved= datetime.date.today().isoformat())

    for name in entry.get("name-list", []):
        names.names.setdefault(name["value"], OFFICIAL if name["type"]== "identifier" else SYNONYM)

    add_names(names, misspellings(entry), MISSPELLING)
    names.related= [child["name"]["value"] for child in entry.get("child-list", [])]
    return names

def official_name(entry):
    """The id'er in a Cellosaurus entrys name list""" 
    return next((name["value"] for name in entry.get("name-list", []) if name["type"]== "identifier"), "")

def misspellings(entry):
    """Misspelled names Cellosaurus has seen in papers. Each comment's text up to the first ';'"""
    return [comment["value"].split(";")[0].strip() for comment in entry.get("comment-list", [])
            if "misspelling" in comment.get("category", "").lower()]

def yours(cell_line, settings):
    """extra names for this cell line from cell_line_synonyms in settings"""
    # 'or {}' covers a cell_line_synonyms line left empty in settings
    for name, extra in (settings.get("cell_line_synonyms") or {}).items():
        if normalize(name)== normalize(cell_line):
            return [extra] if isinstance(extra, str) else list(extra)

    return []

def add_names(names, new, kind):
    """names that aren't there yet. A name there keeps its first kind"""
    for name in new:
        if name:
            names.names.setdefault(name, kind)

def add_variants(names):
    for name, kind in list(names.names.items()):
        if kind== MISSPELLING:
            continue

        # Letter and number chunks
        chunks= re.findall(r"[A-Za-z]+|\d+", re.sub(r"\(.*?\)", "", name))

        # short names w/ numebr
        if 2 <= len(chunks) <= 3 and any(chunk.isdigit() for chunk in chunks):
            add_names(names, ["".join(chunks), "-".join(chunks), " ".join(chunks)], VARIANT)

def read_cache(path):
    """Saved names, or None if there aren't any"""
    if not path.exists():
        return None

    names= CellLineNames(**json.loads(path.read_text(encoding= "utf-8")))
    names.source= f"saved Cellosaurus answer from {names.saved}"
    return names

def save_cache(path, names):
    """Save the Cellosaurus names, before settings and variants added"""
    path.parent.mkdir(parents= True, exist_ok= True)
    path.write_text(json.dumps(asdict(names), indent= 1), encoding= "utf-8")