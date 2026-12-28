"""The 'aeneid' command: options & what is printed. The work is in other modules"""

import argparse
import logging
import sys
import webbrowser
from pathlib import Path

from . import __version__, web
from .aeneas import pull_studies
from .messages import PACKAGE
from .search import sibyl
from .settings import load_settings
from .sources.net import CertificateError, configure
from .studies import link_for, study_list
from .workbook import anchises
from .workbook.build import build_workbook

# ----------    Constants     ----------

# Where search writes its table and lists, unless --out says otherwise
SEARCH_RESULTS= "search_results"

# ----------  Main Functions  ----------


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
        elif args.command== "search":
            run_search(args, settings)
        elif args.command== "search":
            run_search(args, settings)
        elif args.command== "ui":
            web.serve(settings, args.settings, args.dev, not args.no_browser)

    except (ValueError, FileNotFoundError, CertificateError, RuntimeError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        # Ctrl+C
        sys.exit("\nAborted.")

def make_parser():
    """Every command and option"""
    parser= argparse.ArgumentParser(
        prog= "aeneid", add_help=False,
        description= "Find studies in GEO and the run archives, collect their run metadata and build one Excel workbook.")
    parser.add_argument("-h", "--help", action="help", help="show this help")
    parser.add_argument("--version", action= "version", version= f"aeneid {__version__}")

    # dest= "command" stores which subcommand was used in args.command
    commands= parser.add_subparsers( dest= "command", required= True)

    # Options every subcommand has
    common= argparse.ArgumentParser(add_help= False)
    common.add_argument("-h", "--help", action= "help", help= "Show this help page")
    common.add_argument("--settings", default= "settings.yaml", metavar= "FILE",
                        help= "settings file (defaults: settings.yaml)")

    fetch= commands.add_parser("fetch", parents= [common], add_help=False, help= "download metadata for studies, no workbook")
    fetch.add_argument("studies", nargs= "*", metavar= "STUDY",
                       help= "study numbers: GSE123456 (or just 123456), E-MTAB-1234, E-GEAD-123, SRP/ERP/DRP123456")
    # --gse-file still works, for lists and scripts made before 0.4.0
    fetch.add_argument("--study-file", "--gse-file", dest= "study_file", metavar= "FILE",
                       help= "text file of study numbers (new lines, spaces, commas or semicolons)")
    fetch.add_argument("--out", metavar="FOLDER", default= None, help= "folder to save the .tsv files in (default: tsv_dir in settings)")

    build= commands.add_parser("build", parents= [common], add_help=False, help= "read the .tsv folder, update the workbook")
    build.add_argument("--fetch", default= [], metavar="STUDY", nargs= "*", help= "download first, then update workbook.")
    build.add_argument("--study-file", "--gse-file", dest= "study_file", metavar="FILE",
                       help= "text file of study numbers to download and add")
    build.add_argument("--redo", nargs="+", default= [], metavar= "STUDY", help= "remove given studies from the workbook and add them again (replaces any edits in their rows)")
    build.add_argument("--tsv-dir", metavar= "FOLDER", help= "folder with the .tsv files (default: tsv_dir in settings)")
    build.add_argument("--workbook", metavar= "FILE", help= "workbook to write (default: workbook in settings)")
    build.add_argument("-v", "--verbose", action= "store_true", help= "list every run marked NEEDS REVIEW and every run left out")
    build.add_argument("--no-links", action= "store_true", help= "don't offer to open the study pages after fetching")

    search= commands.add_parser("search", parents= [common], add_help= False,
                                help= "find studies in GEO and the run archives matching search: in settings, sorted into sure and check")
    search.add_argument("--find", nargs= "+", action= "append", default= [], metavar= ("CATEGORY", "VALUE"),
                        help= "search this category for these values instead of what settings says; repeat for more "
                              "categories (--find cell_line THP-1 U937 --find keyword LPS). "
                              "A category with no values isn't searched at all (--find assay: any assay)")
    search.add_argument("--out", metavar= "FOLDER", default= SEARCH_RESULTS,
                        help= f"folder for the results table, study lists and record (default: {SEARCH_RESULTS})")
    search.add_argument("--refresh", action= "store_true",
                        help= "download GEO's, ENA's, and GEA's answers again instead of using the saved ones")
    search.add_argument("--offline", action= "store_true",
                        help= "don't ask Cellosaurus; use its saved answer, synonyms and spelling variants")

    ui= commands.add_parser("ui", parents= [common], add_help= False, help= "open the pages in your browser")
    ui.add_argument("--dev", action= "store_true",
                    help= "for working on the pages: they come from Vite (npm run dev in ui/), only the data from here")
    ui.add_argument("--no-browser", action= "store_true", help= "start the server without opening the browser")
    
    return parser

def run_fetch(args, settings):
    """ Download every study into the --out folder"""
    studies= study_list(args.studies, args.study_file)

    if not studies:
        sys.exit("Give at least one study number, or --study-file. See: aeneid fetch --help")

    out_dir= Path(args.out or settings["tsv_dir"])
    print(f"Downloading {len(studies)} studies into {out_dir}")
    pull_studies(studies, out_dir)

def run_build(args, settings):
    """Update the workbook, save, say what changed"""
    workbook_path= Path(args.workbook or settings["workbook"])
    wanted= study_list(args.fetch, args.study_file)
    redo= study_list(args.redo)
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

def run_search(args, settings):
    """Search with settings' search: and any --find, then say what was found and what to run next"""
    plan= search_plan(settings["search"], args.find)
    found= sibyl.search(plan, settings, args.out, ask, args.refresh, args.offline)
    counts= found.summary()["counts"]

    print(f"\n{counts['studies']} studies match: {counts['sure']} sure and {counts['check']} to check are new, "
          f"{counts['pulled']} are already in {settings['tsv_dir']}")

    if counts["controlled"]:
        print(f"{counts['controlled']} are controlled access (dbGaP): in the table, not in the lists")

    print(f"Table (with why each check study needs a look): {found.table}")
    print(f"Record of the search (date, queries, counts): {found.record_file}")

    if counts["sure"]:
        print(f"\nTo add the sure ones:  aeneid build --study-file {found.sure_list}")
    if counts["check"]:
        print(f"Once checked:          aeneid build --study-file {found.check_list}")


# ---------- Helper Functions ----------

def search_plan(search, finds):
    """settings' search: with --find applied. Each --find is [category, values...]; it replaces that
    category, and with no values takes it out of the search (not even its default_from)"""
    plan= dict(search)

    for category, *values in finds:
        if values:
            plan[category]= values
        else:
            plan.pop(category, None)

    return plan

def ask(question):
    """True if the answer is y"""
    return input(f"{question} [y/n]: ").strip().lower()== "y"

def setup_logging(verbose= False):
    """Messages from the other modules print as plain lines; -v adds details"""
    handler= logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.setLevel(logging.DEBUG if verbose else logging.INFO)

    package= logging.getLogger(PACKAGE)
    package.handlers= [handler]         # replaced each run, so nothing prints twice
    package.setLevel(logging.DEBUG)     # let everything through; each handler picks what it shows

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

def offer_to_open(studies):
    """List the pages of the new studies and open them if the answer is yes"""
    if not studies:
        return

    urls= [link_for(study) for study in studies]
    print(f"\nPages for the {len(urls)} new studies:")

    for url in urls:
        print("  " + url)

    if input(f"Open these {len(urls)} pages in the browser? [y/n]: ").strip().lower() != "y":
        print("The Study cells in the workbook have the links")
        return

    for url in urls:
        if not webbrowser.open_new_tab(url):
            print("Couldn't find a web browser. Use the links above or in the workbook")
            return