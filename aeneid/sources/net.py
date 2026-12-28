"""Downloading, shared by fetch (aeneas) and search (sibyl):  retries, NCBI's rate limit and API key"""

import logging
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

log= logging.getLogger(__name__)

# ---------- Constants ----------

EUTILS_URL= "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"

# NCBI allows 3 requests a second without an API key, 10 with one
PAUSE_SECONDS= 0.4
PAUSE_WITH_KEY= 0.12

# Filled by configure() from settings. Only sent to E-utilities
NCBI= {"api_key": "", "email": ""}

# ---------- Classes ----------

class CertificateError(Exception):
    """Python can't check the server's certificate. Every download would fail, so the run stops"""

# ---------- Main Functions ----------

def configure(settings):
    """Use the NCBI API key and email from settings for every E-utilities request"""
    NCBI["api_key"]= settings.get("ncbi_api_key") or ""
    NCBI["email"]= settings.get("ncbi_email") or ""

def download_text(url, params, tries= 3):
    """Download a page as text, busy servers, dropped, and timesouts are retries"""
    # Shown in messages. Built before the API key is added, so the key never ends up in failed.txt
    shown_url= url + "?" + urllib.parse.urlencode(params)

    if url.startswith(EUTILS_URL):
        params= {**params, **ncbi_params()}

    request= urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers= {"User-Agent": "aeneid"})
    problem= ""

    for attempt in range(1, tries + 1):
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

        except socket.timeout:
            # Server stopped answering
            problem= "timed out"

        if attempt< tries:
            log.info(f"   {problem}, retrying...")
            time.sleep(2 * attempt)

    raise RuntimeError(f"gave up after {tries} tries, {problem}: {shown_url}")

# ---------- Helper Functions ----------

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