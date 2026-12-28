"""Downloading, shared by fetch (aeneas) and search (sibyl):  retries, NCBI's rate limit and API key"""

import logging
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager

import truststore

log= logging.getLogger(__name__)

# ----------      Constants   -----------

EUTILS_URL= "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"

# NCBI allows 3 requests a second without an API key, 10 with one
PAUSE_SECONDS= 0.4
PAUSE_WITH_KEY= 0.12

# Filled by configure() from settings. Only sent to E-utilities
NCBI= {"api_key": "", "email": ""}

# The Stop check of the job running in each thread, set by stop_when()
STOP= threading.local()

# ----------      Classes     -----------

class CertificateError(Exception):
    """Python can't check the server's certificate. Every download would fail, so the run stops"""

class Stopped(Exception):
    """Stop was pressed. Raised before the next download, so no file is left half-written.
    Not an OSError or RuntimeError, so nothing that catches a failed download catches this"""

# ----------  Main Functions  -----------

def configure(settings):
    """Use the NCBI API key and email from settings for every E-utilities request, and the computer's own
    certificates for every download, so networks that check secure connections (school, work) are trusted"""
    truststore.inject_into_ssl()
    NCBI["api_key"]= settings.get("ncbi_api_key") or ""
    NCBI["email"]= settings.get("ncbi_email") or ""

@contextmanager
def stop_when(should_stop):
    """Inside the with block, every download in this thread first asks should_stop() and
    raises Stopped if it says True.

    Example: with stop_when(lambda: job.stop_pressed):
                 pull_studies(["GSE211976"], out_dir)
    """
    STOP.check= should_stop

    try:
        yield
    finally:
        STOP.check= None

def download_text(url, params, tries= 3):
    """Download a page as text, busy servers, dropped, and timesouts are retries"""
    # Shown in messages. Built before the API key is added, so the key never ends up in failed.txt
    shown_url= url + "?" + urllib.parse.urlencode(params)

    if url.startswith(EUTILS_URL):
        params= {**params, **ncbi_params()}

    request= urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers= {"User-Agent": "aeneid"})
    problem= ""

    for attempt in range(1, tries + 1):
        check_stop()
        time.sleep(pause())

        try:
            #with closes the connection at the end of the block
            with urllib.request.urlopen(request, timeout= 30) as response:
                return response.read().decode("utf-8", errors= "replace")

        except urllib.error.HTTPError as error:
            if error.code!= 429 and error.code< 500:
                raise
            # ENA answers a query it can't read with 500, so what the server says is kept
            problem= f"server error ({error.code}){server_says(error)}"

        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise CertificateError("Certificate error. See the README") from error
            problem= f"connection problem ({error.reason})"

        except socket.timeout:  # noqa: UP041
            # Server stopped answering
            problem= "timed out"

        if attempt< tries:
            log.info(f"   {problem}, retrying...")
            time.sleep(2 * attempt)

    raise RuntimeError(f"gave up after {tries} tries, {problem}: {shown_url}")

# ---------- Helper Functions -----------

def ncbi_params():
    """What NCBI asks tools to send with each E-utilities request. Empty settings are left out"""
    params= {"tool": "aeneid", "api_key": NCBI["api_key"], "email": NCBI["email"]}
    return {name: value for name, value in params.items() if value}

def pause():
    """Seconds to wait before each request, so NCBI's limit isn't passed"""
    return PAUSE_WITH_KEY if NCBI["api_key"] else PAUSE_SECONDS

def server_says(error):
    """': ' and the reason a server gave with an error, on one line, or '' when it sent
    nothing useful (an HTML error page is left out)"""
    said= " ".join(error.read().decode("utf-8", errors= "replace").split())[:300]

    return "" if not said or said.startswith("<") else f": {said}"

def check_stop():
    """Raise Stopped if the job running in this thread was asked to stop"""
    should_stop= getattr(STOP, "check", None)

    if should_stop and should_stop():
        raise Stopped("Stopped before the next download")