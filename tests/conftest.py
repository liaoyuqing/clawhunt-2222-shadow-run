from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import Env, make_env

START = date(2026, 1, 5)


@pytest.fixture
def env(tmp_path) -> Env:
    return make_env(tmp_path / "clawhunt2222.db")


@pytest.fixture
def start() -> date:
    return START
