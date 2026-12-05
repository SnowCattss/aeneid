"""GSE numbers, list file and .tsv file name. Shared by fetch and build"""

import datetime
import logging
import re
from pathlib import Path

log= logging.getLogger(__name__)

# ---------- Constants ----------
GEO_LINK= "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={}"
TSV_SUFFIX= "_complete_metadata.tsv"
MESSAGE_FILE= "message.txt"

# ---------- Main functions ----------
def gse_list(numbers= (), gse_file= None):
    """GSe numbers from the command line and/or list file, without repeats
    File can have new lines, spaces, commas, or semicolons"""

    found= []

    for number in numbers:
        gse= clean_gse(number)

        if not gse:
            raise ValueError(f"{number!r} isn't a GSE number")
        found.append(gse)

    if gse_file:
        text= Path(gse_file).read_text(encoding= "utf-8")

        for part in re.split(r"[;,\s]+", text):
            if not part:
                continue

            gse= clean_gse(part)

            if gse:
                found.append(gse)
            
            else: 
                log.warning(f"Skipping {part!r} in {gse_file}: not a GSE number")
    
    #dict keep key order and cant repeat
    return list(dict.fromkeys(found))

# ---------- Helper functions ----------

def clean_gse(text):
    """ 'gse123 ' -> 'GSE123', 123 -> 'GSE123', anything else -> ''"""
    
    text= str(text).strip().upper()

    if text.isdigit():
        text= "GSE" + text
    
    return text if re.fullmatch(r"GSE\d+", text) else ""

def write_messages(folder, heading, lines):
    """Add notes that aren't failures to a message file in folder, under a dated headding. 
    Appends to the end. Returns the path, or none if there is nothing to write"""
    if not lines:
        return None

    path= Path(folder)/ MESSAGE_FILE
    stamp= datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    with open(path, "a", encoding= "utf-8") as handle:
        handle.write(f"\n# {stamp} {heading}\n")
        handle.write("\n".join(lines) + "\n")

    return path

def tsv_path(folder, gse):
    """Where fetch saves a study and where build looks for it"""
    return Path(folder) / f"{gse}{TSV_SUFFIX}"