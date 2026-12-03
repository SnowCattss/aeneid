"""GSE numbers, list file and .tsv file name. """

import re
from pathlib import Path

GEO_LINK= "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={}"
TSV_SUFFIX= "_complete_metadata.tsv"

def clean_gse(text):
    """ 'gse123 ' -> 'GSE123', 123 -> 'GSE123', anything else -> ''"""
    
    text= str(text).strip().upper()

    if text.isdigit():
        text= "GSE" + text
    
    return text if re.fullmatch(r"GSE\d+", text) else ""

def gse_list(numbers= (), gse_file= None):
    """GSe numbers from cli and/or list file, without repeats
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
                print(f"Skipping {part!r} in {gse_file}: not a GSE number")
    
    #dict keep key order and cant repeat
    return list(dict.fromkeys(found))

def tsv_path(folder, gse):
    return Path(folder) / f"{gse}{TSV_SUFFIX}"