import argparse
import logging
import sys
import webbrowser
from pathlib import Path

from . import __version__, anchises, extract, reader
from .aeneas import CertificateError, pull_studies
from .gse import GEO_LINK, gse_list, tsv_path, write_messages
from .settings import load_settings


def main():
    parser= argparse.ArgumentParser( 
        prog= "aeneid", add_help=False,
        description= "Collect GEO/SRA run metadata and build one Excel workbook.")
    parser.add_argument("-h", "--help", action="help", help="show this help")

    """Each subcommand gets its own help option "--help" 
    dest = "command" stores what subcommand was used in args.command"""

    commands= parser.add_subparsers( dest= "command", required= True)
    
    common= argparse.ArgumentParser(add_help= False)
    common.add_argument("-h", "--help", action= "help", help= "Show this help page")
    parser.add_argument("--version", action= "version", version= f"aeneid {__version__}")
    common.add_argument("--settings", default= "settings.yaml", metavar= "FILE", help= "settings file (defaults: settings.yaml)")

    fetch= commands.add_parser("fetch", parents= [common], add_help=False, help= "Download metadata for GEO studies, no workbook")
    fetch.add_argument("gse", nargs= "*", help= "GSE numbers, e.g. GSE######")
    fetch.add_argument("--gse-file", help= "Uses text file with GSE numbers, one per line")
    fetch.add_argument("--out", metavar="output_folder", default= None, help= "Folder to save the .tsv files in (default: tsv_dir in settings)")

    build= commands.add_parser("build", parents= [common], add_help=False, help= "Read the .tsv folder, update the workbook")
    build.add_argument("--fetch", default= [], metavar="GSE#", nargs= "*", help= "Download first, then update workbook.")
    build.add_argument("--gse-file", metavar="Input File", help= "Uses text file with GSE numbers, downloads them, then updates workbook")
    build.add_argument("--redo", nargs="+", default= [], metavar= "GSE", help= "Remove given studies from the workbook and add them again (replaces any edits in thier rows)")
    build.add_argument("--tsv-dir", metavar= "FOLDER", help= "folder with the .tsv files (default: tsv_dir in settings)")
    build.add_argument("--workbook", metavar= "FILE NAME", help= "workbook to wrtie (default: workbook in settings)")
    build.add_argument("-v", "--verbose", action= "store_true", help= "list every run marked NEEDS REVIEW and every run left out")
    build.add_argument("--no-links", action= "store_true", help= "Don't offer to open the GEO pages after fetching")

    args= parser.parse_args()
    setup_logging(getattr(args, "verbose", False))


    try:
        settings= load_settings(args.settings)
        
        if args.command== "fetch":
            run_fetch(args, settings)

        elif args.command== "build":
            run_build(args, settings)

    except (ValueError, FileNotFoundError, CertificateError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        # User Ctrl+C
        sys.exit("\nAborted.")

def setup_logging(verbose= False):
    """Messages from the other modules print as plain lines; -v adds the details"""
    handler= logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))

    package= logging.getLogger("aeneid")
    package.handlers= [handler]     # replaced each run, so nothing prints twice
    package.setLevel(logging.DEBUG if verbose else logging.INFO)

def run_fetch(args, settings):
    """ Download every study into the --out folder"""

    gses= gse_list(args.gse, args.gse_file)
    if not gses:
        sys.exit("Give at least one GSE number, or --gse-file. See: aeneid fetch --help")

    out_dir= Path(args.out or settings["tsv_dir"])
    print(f"Downloading {len(gses)} studies into {out_dir}")
    pull_studies(gses, out_dir)

def run_build(args, settings):
    tsv_dir= Path(args.tsv_dir or settings["tsv_dir"])
    workbook_path= Path(args.workbook or settings["workbook"])

    book= anchises.open_or_create(workbook_path)
    done= anchises.gses_already_done(book)

    #work out the lists once
    wanted= gse_list(args.fetch, args.gse_file)
    redo= gse_list(args.redo)

    redone= False
    
    for gse in redo:
        if gse not in done:
            print(f"{gse} isn't in the workbook; it will just be added")
            continue

        if not tsv_path(tsv_dir, gse).exists() and gse not in wanted:
            print(f"Not redoing {gse}: no .tsv found in {tsv_dir}")
            continue
            
        removed= anchises.remove_study(book, gse)
        done.discard(gse)
        redone= True
        print(f"Redoing {gse}: removed its {removed} runs")
    
    if done:
        print(f"{len(done)} studies are already in {workbook_path.name}, skipping them")

    to_fetch= [gse for gse in wanted if gse not in done and not tsv_path(tsv_dir, gse).exists()]

    if to_fetch:
        print(f"Downloading {len(to_fetch)} studies into {tsv_dir}")
        pulled= pull_studies(to_fetch, tsv_dir)

        wanted+= [gse for gse in pulled if gse not in wanted]
    
    if not tsv_dir.is_dir():
        sys.exit(f"Folder not found: {tsv_dir}; set tsv_dir in settings or use --tsv-dir")
    
    only= set(wanted + redo) or None
    studies, problems= reader.read_tsv_folder(tsv_dir, skip_gses= done, only_gses= only)

    new_gses= []
    total_added= 0

    for number, (gse, runs) in enumerate(sorted(studies.items()), start= 1):
        rows, left_out= extract.build_overview_rows(gse, runs, settings)
        summary= extract.study_summary(gse, runs, rows, left_out)

        # A study with no runs kept adds no data, so is not in workbook
        if not rows:
            problems.append(f"{gse}: not added, no runs kept ({summary['Left out']})")
            print(f" [{number}/{len(studies)}] {gse}: not added (no runs kept)")
            continue

        added= anchises.add_runs(book, gse, rows, runs)
        anchises.update_study(book, summary)
        total_added += added
        new_gses.append(gse)
        print(f" [{number}/{len(studies)}] {gse}: {added} runs added")

        if args.verbose:
            show_details(rows, left_out)

    if write_messages(tsv_dir, "build", problems):
        print(f"Notes (not failures) are in {tsv_dir / 'message.txt'}")

    if not new_gses and not redone:
        print("Nothing new to add. The workbook wasn't changed")
        return

    anchises.format_sheets(book)
    save_with_retry(book, workbook_path)

    print(f"\nSaved {workbook_path} ({total_added} new runs from {len(new_gses)} studies)")
    review_count= count_needing_review(book)

    if review_count:
        print(f"{review_count} rows on Runs overview need reviewed")

    if settings["offer_to_open_links"] and not args.no_links:
        offer_to_open(new_gses)
    
def show_details(rows, left_out):
    """for -v: what was left out and what runs need checked and why"""
    for reason, count in sorted(left_out.items()):
        print(f"    left out: {count} runs ({reason})")
    
    for row in rows:
        if row["Review"]:
            print(f"    check {row['SRR']} ({row['Title']}): {', '.join(row['Review'])}")


def count_needing_review(book):
    
    sheet= book[anchises.RUNS]
    review_column= [cell.value for cell in sheet[1]].index("Review")

    # Only rows still marked NEEDS REVIEW count; a checked row has it deleted
    return sum(1 for row in sheet.iter_rows(min_row= 2, values_only= True)
               if str(row[review_column] or "").upper().startswith(anchises.REVIEW_PREFIX))

def save_with_retry(workbook, path):
    """Save, asking to close the file and try again if it's open in Excel"""
    backup= True

    while True:
        try:
            anchises.save(workbook, path, backup= backup)
            return
        except PermissionError:
            backup= False           # the first try already made the backup
            answer= input(f"Can't save {path.name}. If it's open, close it and press Enter to try again, or q to quit: ")

            if answer.strip().lower()== "q":
                sys.exit("Not saved. The original file is unchanged.")

def offer_to_open(gses):
    """List the GEO pages of the new studies and open them if the answer is yes"""
    if not gses:
        return

    urls= [GEO_LINK.format(gse) for gse in gses]
    print(f"\nGEO pages for the {len(urls)} new studies:")

    for url in urls:
        print("  " + url)

    if input(f"Open these {len(urls)} pages in the browser? [y/n]: ").strip().lower() != "y":
        print("The GSE cells in the workbook have the links")
        return

    for url in urls:
        if not webbrowser.open_new_tab(url):
            print("Couldn't find a web browser. Use the links above or in the workbook")
            return