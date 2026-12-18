import logging
from dataclasses import dataclass, field
from pathlib import Path

from ..aeneas import pull_studies
from ..studies import tsv_path, write_messages
from . import anchises, extract, reader

log= logging.getLogger(__name__)

# ---------- Classes ---------

@dataclass
class BuildResult:
    """What a build did, workbook isnt saved yet"""
    workbook: object
    added: dict= field(default_factory= dict)  # {GSE: runs added}
    redone: list= field(default_factory= list) # GSEs taken out and added again

    @property
    def changed(self):
        """true if there is anything to save""" 
        return bool(self.added or self.redone)

# ---------- Main Functions ----------

def build_workbook(tsv_dir, workbook_path, settings, wanted= (), redo=()):
    """Add studies from tsv_dir to the workbook
    wanted: GSE numbers to add, downloaded first if there metadata file is missing. Empty means every .tsv in the folder is added
    redo: studies to take out of work book and add again"""
    tsv_dir= Path(tsv_dir)
    workbook_path= Path(workbook_path)
    wanted= list(wanted)

    workbook= anchises.open_or_create(workbook_path)
    result= BuildResult(workbook)
    done= anchises.studies_already_done(workbook)

    for gse in redo:
        if gse not in done:
            log.info(f"{gse} isn't in the workbook; it will be added")
            continue
    
        if not tsv_path(tsv_dir, gse).exists() and gse not in wanted:
            log.info(f"Not redoing {gse}: no .tsv found in {tsv_dir}")
            continue

        removed= anchises.remove_study(workbook,gse)
        done.discard(gse)
        result.redone.append(gse)
        log.info(f"Redoing {gse}: removed its {removed} runs")

    if done:
        log.info(f"{len(done)} studies are already in {workbook_path.name}, skipping them")

    to_fetch= [gse for gse in wanted if gse not in done and not tsv_path(tsv_dir, gse).exists()]

    if to_fetch:
        log.info(f"Downloading {len(to_fetch)} studies into {tsv_dir}")
        pulled= pull_studies(to_fetch, tsv_dir)

        # subs pulled in place of superseries
        wanted+= [gse for gse in pulled if gse not in wanted]

    if not tsv_dir.is_dir():
        raise FileNotFoundError(f"Folder not found: {tsv_dir}; set tsv_dir in settings or use --tsv-dir")

    only= set(wanted) | set(redo) or None
    studies, notes= reader.read_tsv_folder(tsv_dir, skip_studies= done, only_studies= only)
    
    for number, (gse, runs) in enumerate(sorted(studies.items()), start= 1):
        count= f"[{number}/{len(studies)}] {gse}"
        rows, left_out= extract.build_overview_rows(gse, runs, settings)
        summary= extract.study_summary(gse, runs, rows, left_out)

        # A study with no runs kept adds no data, so stays out of workbook
        if not rows:
            notes.append(f"{gse}: not added, no runs kept ({summary['Left out']})")
            log.info(f"{count}: not added (no runs kept)")
            continue 

        result.added[gse]= anchises.add_runs(workbook, gse, rows, runs)
        anchises.update_study(workbook, summary)
        log.info(f"{count}: {result.added[gse]} runs added")
        log_details(rows, left_out)

    if write_messages(tsv_dir, "build", notes):
        log.info(f"Notes (not failures) are in {tsv_dir / 'message.txt'}")

    if result.changed:
        anchises.format_sheets(workbook)

    return result

# ---------- Helper Functions ----------

def log_details(rows, left_out):
    """What was left out and which runs need checking (with why). Show with -v"""
    for reason, count in sorted(left_out.items()):
        log.debug(f"    left out: {count} runs ({reason})")

    for row in rows:
        if row["Review"]:
            log.debug(f"   check {row['SRR']} ({row['Title']}): {', '.join(row['Review'])}")