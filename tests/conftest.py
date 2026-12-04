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
    return copy.deepcopy(DEFAULTS)