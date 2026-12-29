""" The pages server; small JSON API under /api and the built pages form aeneid/static"""

import logging
import threading
import webbrowser
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__
from .jobs import FINISHED, Busy, Jobs
from .search import sibyl
from .settings import EDITABLE, load_settings, save_settings
from .sources.net import configure

log = logging.getLogger(__name__)

# ---------- Constants ----------

# Where `npm run build` puts the pages (ui/vite.config.js)
STATIC = Path(__file__).parent / "static"

HOST = "127.0.0.1"
PORT = 8765

# Vites page server, used with --dev
DEV_PAGES = "http://localhost:5173"

# ---------- Main Functions ----------

def make_app(settings, settings_path):
    """Whole server. The pages ask /api/... for data; every other address is a built page.
    """
    jobs= Jobs()

    def status(request):
        """What the top bar shows: the version and which files the server is using"""
        return JSONResponse({"version": __version__, "settings": str(settings_path),
                             "tsv_dir": str(settings["tsv_dir"]), "workbook": str(settings["workbook"])})

    def search_form(request):
        """ Sibyl's form starts with: each category, filled in as settings.yaml would search it"""
        return JSONResponse({"categories": list(settings["search_categories"]),
                             "values": {category: starting_values(settings, category) for category in settings["search_categories"]},
                             "single_cell": settings["single_cell"]})

    # async: reading what the page sent takes a moment and await waits for it without holding up the server
    async def start_search(request):
        """Start a search job. The page sends {"plan": {...}, "single_cell": false, "refresh": false, "offline": false};
        a category left out of the plan isn't searched. With no plan at all, settings' search: is used"""
        asked= await request.json()
        plan= asked.get("plan") or settings["search"]
        this_search= {**settings, "single_cell": asked.get("single_cell", settings["single_cell"])}

        def work(ask):
            found= sibyl.search(plan, this_search, sibyl.SEARCH_RESULTS, ask, asked.get("refresh", False), asked.get("offline", False))
            return found.summary()

        return started(jobs, "search", work)

    def settings_view(request):
        """What Tabula shows"""
        return JSONResponse({"path": str(settings_path), "exists": Path(settings_path).exists(),
                             "search": {category: [str(value) for value in settings["search"].get(category) or []]
                                        for category in settings["search_categories"]},
                             "values": {key: settings[key] for key in EDITABLE}})
    

    async def settings_save(request):
        """Save what the page changed into settings.yaml, then use the new settings from the next job on"""
        changes= await request.json()

        if any(job.state not in FINISHED for job in jobs.all.values()):
            return JSONResponse({"error": "Wait for the search or build to finish before saving settings"}, status_code= 409)

        try:
            save_settings(settings_path, changes)
            fresh= load_settings(settings_path)
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code= 400)

        # The same dict, filled anew, so every part of the server sees the new settings
        settings.clear()
        settings.update(fresh)
        configure(settings)
        log.info(f"Saved {settings_path}")

        return settings_view(request)

    def job_view(request):
        """A job's state and its messages after ?since= (how many the page already has)"""
        job= jobs.get(request.path_params["number"])

        if not job:
            return JSONResponse({"error": "No such job"}, status_code= 404)

        return JSONResponse(job.view(int(request.query_params.get("since", 0))))

    async def job_answer(request):
        """The page sends {"yes": true} or {"yes": false} for the job's question"""
        job= jobs.get(request.path_params["number"])

        if not job:
            return JSONResponse({"error": "No such job"}, status_code= 404)

        job.reply(bool((await request.json()).get("yes")))
        return JSONResponse(job.view())

    def job_stop(request):
        """Stop the job before its next download"""
        job= jobs.get(request.path_params["number"])

        if not job:
            return JSONResponse({"error": "No such job"}, status_code= 404)

        job.stop()
        return JSONResponse(job.view())

    routes= [Route("/api/status", status),
             Route("/api/search/form", search_form),
             Route("/api/search", start_search, methods= ["POST"]),
             Route("/api/settings", settings_view),
             Route("/api/settings", settings_save, methods= ["POST"]),
             Route("/api/jobs/{number}", job_view),
             Route("/api/jobs/{number}/answer", job_answer, methods= ["POST"]),
             Route("/api/jobs/{number}/stop", job_stop, methods= ["POST"]),
             ]

    if STATIC.is_dir():
        routes.append(Mount("/", StaticFiles(directory= STATIC, html= True)))

    return Starlette(routes= routes)

def serve(settings, settings_path, dev= False, open_browser= True):
    """Start the server and open the pages in the browser. Ctrl+C stops it.
    With dev, the pages come from Vite (npm run dev in ui/) and only /api comes from here
    """
    if not dev and not (STATIC / "index.html").exists():
        raise FileNotFoundError("The pages haven't been built yet. Run: cd ui && npm run build")

    address= DEV_PAGES if dev else f"http://{HOST}:{PORT}"
    log.info(f"aeneid pages: {address}  (Ctrl+C to stop)")

    if open_browser:
        # A second's wait, so the server is listening by the time the browser asks
        threading.Timer(1, webbrowser.open, args= (address,)).start()

    uvicorn.run(make_app(settings, settings_path), host= HOST, port= PORT, log_level= "warning")


# ---------- Helper Functions ----------

def starting_values(settings, category):
    """A category's values as settings.yaml searches them: its own, else the list its default_from names.

    Example: search: {assay: []} with assays: [ATAC-seq] -> ["ATAC-seq"]
    """
    values= settings["search"].get(category) or []

    if not values and settings["search_categories"][category].get("default_from"):
        values= settings.get(settings["search_categories"][category]["default_from"]) or []

    return [str(value) for value in values]


def started(jobs, kind, work):
    """Start the job and tell the page its number; 409 (busy) if another job is still running"""
    try:
        job= jobs.start(kind, work)
    except Busy as error:
        return JSONResponse({"error": str(error)}, status_code= 409)

    return JSONResponse(job.view())