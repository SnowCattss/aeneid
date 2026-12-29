"""Background jobs: messages kept, questions answered by the page, Stop, failures, one job at a time"""

import logging
import time

import pytest
from starlette.testclient import TestClient

from aeneid import web
from aeneid.jobs import DONE, FAILED, FINISHED, STOPPED, WAITING, Busy, Jobs
from aeneid.messages import PACKAGE
from aeneid.sources import net

log= logging.getLogger(PACKAGE + ".test")

# ---------- Helpers ----------

def wait_for(job, *states):
    """Wait up to 5 seconds for the job to reach one of these states"""
    end= time.time() + 5

    while job.state not in states:
        assert time.time() < end, f"job still {job.state}"
        time.sleep(0.01)

# ---------- Tests ----------

def test_job_keeps_its_messages_and_result():
    def work(ask):
        log.info("Net by assay: 3 studies")
        return {"studies": 3}

    job= Jobs().start("search", work)
    wait_for(job, *FINISHED)
    view= job.view()

    assert (view["state"], view["result"])== (DONE, {"studies": 3})
    assert [line["text"] for line in view["messages"]]== ["Net by assay: 3 studies"]
    assert job.view(since= 1)["messages"]== []

def test_question_waits_for_the_page():
    job= Jobs().start("search", lambda ask: ask("Download all 2 runs anyway?"))
    wait_for(job, WAITING)

    assert job.view()["question"]== "Download all 2 runs anyway?"

    job.reply(True)
    wait_for(job, *FINISHED)

    assert job.result is True

def test_stop_answers_a_waiting_question_no():
    job= Jobs().start("search", lambda ask: ask("Go on?"))
    wait_for(job, WAITING)
    job.stop()
    wait_for(job, *FINISHED)

    assert (job.state, job.result)== (DONE, False)

def test_stop_before_the_next_download():
    def work(ask):
        while True:
            net.check_stop()            # what every download does first
            time.sleep(0.01)

    job= Jobs().start("build", work)
    job.stop()
    wait_for(job, *FINISHED)

    assert job.state== STOPPED

def test_an_error_fails_the_job_with_its_message():
    def work(ask):
        raise RuntimeError("GEO gave up after 3 tries")

    job= Jobs().start("search", work)
    wait_for(job, *FINISHED)

    assert (job.state, job.error)== (FAILED, "GEO gave up after 3 tries")
    assert job.view()["messages"][-1]["kind"]== "error"

def test_one_job_at_a_time():
    jobs= Jobs()
    first= jobs.start("search", lambda ask: ask("Go on?"))
    wait_for(first, WAITING)

    with pytest.raises(Busy):
        jobs.start("build", lambda ask: None)

    first.stop()
    wait_for(first, *FINISHED)
    jobs.start("build", lambda ask: None)

def test_search_through_the_server(monkeypatch, settings):
    class Found:
        def summary(self):
            return {"counts": {"studies": 1}}

    def search(plan, settings, out_dir, ask, refresh, offline):
        log.info(f"plan: {plan}")
        return Found()

    monkeypatch.setattr(web.sibyl, "search", search)
    client= TestClient(web.make_app(settings, "settings.yaml"))
    number= client.post("/api/search", json= {"plan": {"assay": ["ATAC-seq"]}}).json()["id"]
    end= time.time() + 5

    while (view:= client.get(f"/api/jobs/{number}").json())["state"] not in FINISHED:
        assert time.time() < end
        time.sleep(0.01)

    assert view["result"]== {"counts": {"studies": 1}}
    assert view["messages"][0]["text"]== "plan: {'assay': ['ATAC-seq']}"
    assert client.get("/api/jobs/99").status_code== 404