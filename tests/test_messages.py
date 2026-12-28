"""A job's messages: kept per thread, with a time and a kind, and nothing left behind afterwards"""

import logging
import threading

from aeneid.messages import PACKAGE, collect

log= logging.getLogger(PACKAGE + ".test")

# ---------- Tests ----------

def test_messages_keep_info_and_warnings():
    with collect() as messages:
        log.info("Net by cell_line: 3 studies")
        log.warning("GEA couldn't be reached")
        log.debug("left out: 2 runs")

    assert [(line.kind, line.text) for line in messages.lines]== [
        ("info", "Net by cell_line: 3 studies"), ("warning", "GEA couldn't be reached")]
    assert len(messages.lines[0].time)== 8                     # 14:02:11

def test_verbose_keeps_details():
    with collect(verbose= True) as messages:
        log.debug("left out: 2 runs")

    assert messages.lines[0].kind== "detail"

def test_other_threads_messages_are_left_out():
    with collect() as messages:
        other= threading.Thread(target= log.info, args= ("from another job",))
        other.start()
        other.join()
        log.info("from this job")

    assert [line.text for line in messages.lines]== ["from this job"]

def test_nothing_is_kept_after_the_block():
    with collect() as messages:
        pass

    log.info("after")

    assert messages.lines== []
    assert messages not in logging.getLogger(PACKAGE).handlers