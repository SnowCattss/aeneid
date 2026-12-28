"""Messages for the pages: what one job logs, kept as lines the messages panel can show"""

import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

# ----------    Constants     ----------

# Every module logs under this name
PACKAGE = "aeneid"

# What the panel calls each logging level
KINDS = {logging.DEBUG: "detail", logging.INFO: "info", logging.WARNING: "warning", logging.ERROR: "error"}

# ----------      Classes     ----------

@dataclass
class Message:
    """One line in the massages panel"""
    time: str
    kind: str
    text: str

class Messages(logging.Handler):
    """Keeps what one thread logs. Each job runs in its own thread"""

    def __init__(self, verbose= False):
        super().__init__(logging.DEBUG if verbose else logging.INFO)
        self.thread= threading.get_ident()
        self.lines= []
    
    def emit(self, record):
        if record.thread == self.thread:
            stamp= time.strftime("%H:%M:%S", time.localtime(record.created))
            kind= KINDS.get(record.levelno, record.levelname.lower())
            self.lines.append(Message(stamp, kind, record.getMessage()))

# ----------  Main Functions  ----------

@contextmanager
def collect(verbose= False):
    """Keep message logged in this thread until the with block ends. Verbose keeps details
        Example: with collect() as messages:
                 sibyl.search(plan, settings, "search_results", ask)
             messages.lines[0] -> Message(time="14:02:11", kind="info", text="Searching GEO for:")
    """
    package= logging.getLogger(PACKAGE)
    package.setLevel(logging.DEBUG)
    messages= Messages(verbose)
    package.addHandler(messages)

    try:
        yield messages
    finally:
        package.removeHandler(messages)

# ---------- Helper Functions ----------
