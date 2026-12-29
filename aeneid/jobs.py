"""Background jobs for the pages: a search or build runs in its own thread, keeps its messages,
asks its questions through the page, and stops when Stop is pressed"""

import itertools
import logging
import threading
from dataclasses import asdict

from .messages import collect
from .search.sibyl import SearchStopped
from .sources.net import Stopped, stop_when

log= logging.getLogger(__name__)

# --------- Constants ----------

#What a job is doing. The page polls until it's one of FINISHED
RUNNING = "running"
WAITING = "waiting"
DONE = "done"
FAILED = "failed"
STOPPED = "stopped"
FINISHED = (DONE, FAILED, STOPPED)

# ---------- Classes -----------

class Busy(RuntimeError):
    """Another job is still running. One at a time, so two jobs never write the same files"""

class Job:
    """One search or bild, running in its own thread
    work(ask) does the job and returns results as plain data; ask(question) waits for the page's answer"""
    def __init__(self, number, kind, work, verbose = False):
        self.id = number
        self.kind = kind
        self.state = RUNNING
        self.question = None
        self.result = None
        self.error = ""
        self.stop_pressed = False
        self.messages = None
        self.answer = False
        self.answered = threading.Event()
        self.thread = threading.Thread(target= self.run, args= (work, verbose), daemon= True)

    def run(self, work, verbose):
        """The threads whole life: collect mesages, give downloads Stop check, do work"""
        with collect(verbose) as messages, stop_when(lambda: self.stop_pressed):
            self.messages = messages

            # Outside this thread would not see error, so each caught
            try:
                self.result = work(self.ask)
                self.state = DONE
            except (Stopped, SearchStopped) as error:
                log.info(str(error))
                self.state = STOPPED
            except Exception as error:  # noqa: BLE001
                log.error(f"Failed: {error}")
                self.error = str(error)
                self.state = FAILED
    
    def ask(self, question):
        """The question the terminal asks with y/n. Waits until reply() or stop() answers"""
        self.question= question
        self.state= WAITING
        self.answered.clear()
        self.answered.wait()
        self.question= None
        self.state= RUNNING

        return self.answer and not self.stop_pressed

    def reply(self, yes):
        """A button under the question was pressed"""
        if self.question:
            self.answer= yes
            self.answered.set()

    def stop(self):
        """Stop was pressed: a waiting question is answered no, and downloads stop before the next one
        """
        self.stop_pressed= True
        self.answer= False
        self.answered.set()

    def view(self, since= 0):
        """The job as plain data for page, with only the messages after the first `since`.
        """
        lines= self.messages.lines[since:] if self.messages else []

        return {"id": self.id, "kind": self.kind, "state": self.state, "question": self.question,
                "error": self.error, "result": self.result if self.state== DONE else None,
                "messages": [asdict(line) for line in lines], "next": since + len(lines)}

class Jobs:
    """Every job since the server started. Only one runs at a time"""

    def __init__(self):
        self.all= {}
        self.numbers= itertools.count(1)
        self.lock= threading.Lock()         # two clicks at once still start one job

    def start(self, kind, work, verbose= False):
        """Start work(ask) in a new thread and return its Job"""
        with self.lock:
            if any(job.state not in FINISHED for job in self.all.values()):
                raise Busy("A search or build is still running. Stop it, or wait for it to finish")

            job= Job(str(next(self.numbers)), kind, work, verbose)
            self.all[job.id]= job
            job.thread.start()

        return job

    def get(self, number):
        """The job with this number, or None"""
        return self.all.get(number)