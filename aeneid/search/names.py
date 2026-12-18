"""Every name a search value goes by, so a search can find studies that spell it differently.

Where the names come from depends on the value's category (search_categories in settings):
    - cellosaurus: the official name, synonyms and known misspellings of a cell line,
      saved after the first lookup
    - synonyms: the names listed under synonyms in settings
    - none: only the value itself
Your synonyms from settings are added to every category, and short names get the
spelling variants people type (THP-1, THP1, THP 1)
"""


import datetime
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..sources.net import download_text

log= logging.getLogger(__name__)

# ---------- Constants ----------

CELLOSAURUS_URL= "https://api.cellosaurus.org/search/cell-line"
# id: name, sy: synonyms, ac: accession, ox: species, cc: comments (misspellings), ch: derived lines
CELLOSAURUS_FIELDS= "id,sy,ac,ox,cc,ch"

# Where a category's names come from
FROM_CELLOSAURUS, FROM_SYNONYMS, FROM_NOTHING= "cellosaurus", "synonyms", "none"

# What each kind of name means for a match: misspellings are only ever "check"
OFFICIAL, SYNONYM, MISSPELLING, YOURS, VARIANT= "official", "synonym", "misspelling", "yours", "variant"

# ---------- Classes ----------

class CellosaurusUnavailable(Exception):
    """Cellosaurus couldn't be reached. cached says whether a saved copy can be used instead"""
    def __init__(self, value, reason, cached):
        super().__init__(f"Cellosaurus couldn't be reached for {value} ({reason})")
        self.cached= cached


@dataclass
class Names:
    """Every name for one search value, each with its kind (official, synonym, misspelling, yours, variant)"""
    category: str
    value: str
    accession: str= ""                                  # Cellosaurus only: CVCL_0006
    names: dict= field(default_factory= dict)           # {name: kind}
    related: list= field(default_factory= list)         # Cellosaurus only: derived lines, not searched for
    source: str= ""                                     # where the names came from
    saved: str= ""                                      # date the Cellosaurus answer was saved



# ---------- Main Functions ----------

def get_names(category, value, cache_dir, settings, offline= False):
    """Every name for one search value. names_from for the category says where they come from.
    Cellosaurus answer is saved; offline uses that saved answer if there is one.
    Raises CellosaurusUnavailable if Cellosaurus can't be reached, so caller can ask whether to go on offline.
    Raises ValueError if Cellosaurus doesn't know the name"""
    if category not in settings["search_categories"]:
        raise ValueError(f"'{category}' isn't a search category; add it under search_categories in settings")

    names_from= settings["search_categories"][category].get("names_from", FROM_NOTHING)

    if names_from== FROM_CELLOSAURUS:
        names= cellosaurus_names(category, value, cache_dir, settings, offline)
    elif names_from in (FROM_SYNONYMS, FROM_NOTHING):
        names= Names(category, value, source= names_from)
    else:
        raise ValueError(f"search_categories: {category} has names_from: {names_from}; "
                         f"use {FROM_CELLOSAURUS}, {FROM_SYNONYMS} or {FROM_NOTHING}")

    add_names(names, [value], OFFICIAL if not names.names else YOURS)

    # 'none' means the value alone, as written: no synonyms, no variants (Homo sapiens, 2018:3000)
    if names_from != FROM_NOTHING:
        add_names(names, yours(category, value, settings), YOURS)
        add_variants(names)

    return names

def yours(category, value, settings):
    """The names listed for this value under synonyms in settings"""
    # 'or {}' covers a category left empty in settings.yaml
    for name, extra in ((settings.get("synonyms") or {}).get(category) or {}).items():
        if normalize(name)== normalize(value):
            return [extra] if isinstance(extra, str) else list(extra)

    return []


# ---------- Helper Functions ----------

def normalize(name):
    """Lowercase letters and numbers only, so spellings that differ by case, spaces or
    punctuation compare equal: 'THP-1', 'thp1', 'THP 1' -> 'thp1'"""
    return re.sub(r"[^a-z0-9]", "", str(name).lower())

def cellosaurus_names(category, value, cache_dir, settings, offline):
    """A cell line's names from Cellosaurus, or from the saved answer if offline"""
    cache= Path(cache_dir) / f"names_{category}_{normalize(value)}.json"

    if offline:
        return read_cache(cache) or Names(category, value, source= "settings and spelling variants only")

    try:
        data= json.loads(download_text(CELLOSAURUS_URL, {"q": f'idsy:"{value}"',
                                                         "fields": CELLOSAURUS_FIELDS, "format": "json"}))
    except (OSError, RuntimeError, ValueError) as error:
        raise CellosaurusUnavailable(value, error, cached= cache.exists()) from error

    names= from_cellosaurus(data, category, value)

    if names is None and not yours(category, value, settings):
        raise ValueError(f"'{value}' isn't in Cellosaurus. Check the spelling, "
                         f"or add it under synonyms: {category} in settings")

    if names is None:
        log.warning(f"'{value}' isn't in Cellosaurus; using synonyms from settings")
        return Names(category, value, source= "settings and spelling variants only")

    save_cache(cache, names)
    return names

def from_cellosaurus(data, category, value):
    """The entry in a Cellosaurus answer that's this cell line, as Names, or None.
    An entry whose official name matches wins over one where only a synonym does"""
    wanted= normalize(value)
    entries= data.get("Cellosaurus", {}).get("cell-line-list", [])
    by_official= [entry for entry in entries if normalize(official_name(entry))== wanted]
    by_synonym= [entry for entry in entries
                 if any(normalize(name["value"])== wanted for name in entry.get("name-list", []))]
    matches= by_official or by_synonym

    if not matches:
        return None

    entry= matches[0]
    names= Names(category, value, accession= entry["accession-list"][0]["value"],
                 source= "Cellosaurus", saved= datetime.date.today().isoformat())

    for name in entry.get("name-list", []):
        names.names.setdefault(name["value"], OFFICIAL if name["type"]== "identifier" else SYNONYM)

    add_names(names, misspellings(entry), MISSPELLING)
    names.related= [child["name"]["value"] for child in entry.get("child-list", [])]
    return names

def official_name(entry):
    """The identifier in a Cellosaurus entry's name list"""
    return next((name["value"] for name in entry.get("name-list", []) if name["type"]== "identifier"), "")

def misspellings(entry):
    """Misspelled names Cellosaurus has seen in papers. Each comment's text up to the first ';'"""
    return [comment["value"].split(";")[0].strip() for comment in entry.get("comment-list", [])
            if "misspelling" in comment.get("category", "").lower()]

def add_names(names, new, kind):
    """Add names that aren't there yet. A name already there keeps its first kind"""
    for name in new:
        if name:
            names.names.setdefault(str(name), kind)

def add_variants(names):
    """The ways people write each name: 'MV-4-11' -> 'MV411', 'MV 4 11'.
    Misspellings get none, so one rare misspelling doesn't turn into three"""
    for name, kind in list(names.names.items()):
        if kind== MISSPELLING:
            continue

        # Letter and number chunks, without anything in brackets: 'THP-1(ATCC)' -> ['THP', '1']
        chunks= re.findall(r"[A-Za-z]+|\d+", re.sub(r"\(.*?\)", "", name))

        # Short names with a number, like cell line codes. Not 'Tohoku Hospital Pediatrics-1'
        if 2 <= len(chunks) <= 3 and any(chunk.isdigit() for chunk in chunks):
            add_names(names, ["".join(chunks), "-".join(chunks), " ".join(chunks)], VARIANT)

def read_cache(path):
    """Saved names, or None if there aren't any"""
    if not path.exists():
        return None

    names= Names(**json.loads(path.read_text(encoding= "utf-8")))
    names.source= f"saved Cellosaurus answer from {names.saved}"
    return names

def save_cache(path, names):
    """Save the Cellosaurus names, before settings and variants are added"""
    path.parent.mkdir(parents= True, exist_ok= True)
    path.write_text(json.dumps(asdict(names), indent= 1), encoding= "utf-8")