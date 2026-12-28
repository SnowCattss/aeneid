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
    def status(request):
        """What the top bar shows: the version and which files the server is using"""
        return JSONResponse({"version": __version__, "settings": str(settings_path),
                             "tsv_dir": str(settings["tsv_dir"]), "workbook": str(settings["workbook"])})

    routes= [Route("/api/status", status)]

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