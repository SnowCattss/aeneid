"""The 'aeneid' command: options & what is printed. The actual work is in other modules"""

import argparse
import logging
import sys
import webbrowser
from pathlib import Path

from . import __version__, anchises
from .aeneas import pull_studies
from .build import build_workbook
from .gse import GEO_LINK, gse_list
from .net import CertificateError, configure
from .settings import load_settings

# ---------- Main Functions ----------


def main():
    """Entry point for 'aeneid' command"""
    args= make_parser().parse_args()
    setup_logging(getattr(args, "verbose", False))


    try:
        settings= load_settings(args.settings)
        configure(settings)
        if args.command== "fetch":
            run_fetch(args, settings)
        elif args.command== "build":
            run_build(args, settings)

    except (ValueError, FileNotFoundError, CertificateError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        # User Ctrl+C
        sys.exit("\nAborted.")

def make_parser():
    """Every command and option"""
    parser= argparse.ArgumentParser( 
        prog= "aeneid", add_help=False,
        description= "Collect GEO/SRA run metadata and build one Excel workbook.")
    parser.add_argument("-h", "--help", action="help", help="show this help")
    parser.add_argument("--version", action= "version", version= f"aeneid {__version__}")

    # dest= "command" stores which subcommand was used in args.command
    commands= parser.add_subparsers( dest= "command", required= True)
    
    # Options every subcommand has
    common= argparse.ArgumentParser(add_help= False)
    common.add_argument("-h", "--help", action= "help", help= "Show this help page")
    common.add_argument("--settings", default= "settings.yaml", metavar= "FILE", 
                        help= "settings file (defaults: settings.yaml)")

    fetch= commands.add_parser("fetch", parents= [common], add_help=False, help= "download metadata for GEO studies, no workbook")
    fetch.add_argument("gse", nargs= "*", help= "gse numbers, e.g. GSE######")
    fetch.add_argument("--gse-file", help= "text file of GSE numbers (new lines, spaces, commas or semicolons)")
    fetch.add_argument("--out", metavar="FOLDER", default= None, help= "folder to save the .tsv files in (default: tsv_dir in settings)")

    build= commands.add_parser("build", parents= [common], add_help=False, help= "read the .tsv folder, update the workbook")
    build.add_argument("--fetch", default= [], metavar="GSE", nargs= "*", help= "download first, then update workbook.")
    build.add_argument("--gse-file", metavar="FILE", help= "text file of GSE numbers to download and add")
    build.add_argument("--redo", nargs="+", default= [], metavar= "GSE", help= "remove given studies from the workbook and add them again (replaces any edits in their rows)")
    build.add_argument("--tsv-dir", metavar= "FOLDER", help= "folder with the .tsv files (default: tsv_dir in settings)")
    build.add_argument("--workbook", metavar= "FILE", help= "workbook to write (default: workbook in settings)")
    build.add_argument("-v", "--verbose", action= "store_true", help= "list every run marked NEEDS REVIEW and every run left out")
    build.add_argument("--no-links", action= "store_true", help= "don't offer to open the GEO pages after fetching")

    return parser

def run_fetch(args, settings):
    """ Download every study into the --out folder"""
    gses= gse_list(args.gse, args.gse_file)

    if not gses:
        sys.exit("Give at least one GSE number, or --gse-file. See: aeneid fetch --help")

    out_dir= Path(args.out or settings["tsv_dir"])
    print(f"Downloading {len(gses)} studies into {out_dir}")
    pull_studies(gses, out_dir)

def run_build(args, settings):
    """Update the workbook, save, say what changed"""
    workbook_path= Path(args.workbook or settings["workbook"])
    wanted= gse_list(args.fetch, args.gse_file)
    redo= gse_list(args.redo)
    result= build_workbook(args.tsv_dir or settings["tsv_dir"], workbook_path, settings, wanted, redo)

    if not result.changed:
        print("Nothing new to add. the workbook wasn't changed")
        return
    
    save_with_retry(result.workbook, workbook_path)
    print(f"\nSaved {workbook_path} ({sum(result.added.values())} new runs from {len(result.added)} studies)")

    review_count= anchises.count_needing_review(result.workbook)
    
    if review_count:
        print(f"{review_count} rows on Runs overview need reviewed")

    if settings["offer_to_open_links"] and not args.no_links:
        offer_to_open(list(result.added))

# ---------- Helper Functions ----------

def setup_logging(verbose= False):
    """Messages from the other modules print as plain lines; -v adds details"""
    handler= logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))

    package= logging.getLogger("aeneid")
    package.handlers= [handler]     # replaced each run, so nothing prints twice
    package.setLevel(logging.DEBUG if verbose else logging.INFO)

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
