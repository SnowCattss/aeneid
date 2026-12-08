"""Tests for net.py, without internet, urlopen is swapped for fakes"""

import ssl
import urllib.error

import pytest

from aeneid import net


class FakeResponse:
    """What urlopen gives back: something with read(), used in a with block"""
    def __init__(self, text):
        self.text= text

    def read(self):
        return self.text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return False


def no_wait(seconds):
    """Stand-in for time.sleep, so retry tests don't really wait"""


@pytest.fixture
def no_key(monkeypatch):
    """Every test starts without an API key or email, whatever another test set"""
    monkeypatch.setattr(net, "NCBI", {"api_key": "", "email": ""})
    monkeypatch.setattr(net.time, "sleep", no_wait)


def test_retries_then_works(monkeypatch, no_key):
    # A dropped connection is retried, and the next try's answer is used
    answers= [urllib.error.URLError("connection reset"), FakeResponse("hello")]

    def flaky(request, timeout):
        answer= answers.pop(0)

        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(net.urllib.request, "urlopen", flaky)

    assert net.download_text("https://example.org/page", {"acc": "GSE1"}) == "hello"


def test_givesup(monkeypatch, no_key):
    # Should give up after three tires
    tries= []

    def always_down(request, timeout):
        tries.append(1)
        raise urllib.error.URLError("no internet")

    monkeypatch.setattr(net.urllib.request, "urlopen", always_down)

    with pytest.raises(RuntimeError, match= "gave up after 3 tries"):
        net.download_text("https://example.org/page", {"acc": "GSE1"})

    assert len(tries) == 3


def test_certificate_problem_stops(monkeypatch, no_key):
    # A certificate problem would fail every download, so it isn't retried or put in failed.txt
    def bad_certificate(request, timeout):
        raise urllib.error.URLError(ssl.SSLError("certificate verify failed"))

    monkeypatch.setattr(net.urllib.request, "urlopen", bad_certificate)

    with pytest.raises(net.CertificateError):
        net.download_text("https://example.org/page", {"acc": "GSE1"})


def test_api_key_only_eutils(monkeypatch, no_key):
    asked= []

    def record(request, timeout):
        asked.append(request.full_url)
        return FakeResponse("ok")

    monkeypatch.setattr(net.urllib.request, "urlopen", record)
    net.configure({"ncbi_api_key": "SECRET", "ncbi_email": "me@example.org"})

    net.download_text(net.EUTILS_URL + "esearch.fcgi", {"db": "gds"})
    net.download_text("https://www.ebi.ac.uk/ena/portal/api/filereport", {"accession": "SRP1"})

    assert "api_key=SECRET" in asked[0] and "tool=aeneid" in asked[0]
    assert "SECRET" not in asked[1]


def test_api_error_message(monkeypatch, no_key):
    # The message ends up in failed.txt, which people share
    def always_down(request, timeout):
        raise urllib.error.URLError("no internet")

    monkeypatch.setattr(net.urllib.request, "urlopen", always_down)
    net.configure({"ncbi_api_key": "SECRET"})

    with pytest.raises(RuntimeError) as error:
        net.download_text(net.EUTILS_URL + "esearch.fcgi", {"db": "gds"})

    assert "SECRET" not in str(error.value)


def test_key_means_shorter_pause(no_key):
    assert net.pause() == net.PAUSE_SECONDS

    net.configure({"ncbi_api_key": "SECRET"})

    assert net.pause() == net.PAUSE_WITH_KEY