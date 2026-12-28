"""Setup for test files, pytest loads this"""

import copy
from pathlib import Path

import pytest

from aeneid.settings import DEFAULTS

DATA= Path(__file__).parent/ "data"

@pytest.fixture
def data_dir():
    return DATA

@pytest.fixture
def settings():
    """ The defaults with what the tests are written for. DEFAULTS itself keeps every assay and organism"""
    settings= copy.deepcopy(DEFAULTS)
    settings["assays"]= ["ATAC-seq"]
    settings["organisms"]= ["Homo sapiens"]
    settings["synonyms"]= {"assay": {"ATAC-seq": ["ATAC", "ATACseq", "Omni-ATAC"]}}
    return settings