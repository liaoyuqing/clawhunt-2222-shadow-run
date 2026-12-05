from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import Env, base_database_url, cleanup_envs, make_env

START = date(2026, 1, 5)


@pytest.fixture(scope="session", autouse=True)
def _require_postgresql() -> None:
    """测试只跑在 PostgreSQL 上：没有连接串或不是 postgresql 就在收集阶段失败。"""
    url = base_database_url()
    assert url.startswith("postgresql"), "测试库必须是 PostgreSQL，当前为 " + url.split(":")[0]


@pytest.fixture(autouse=True)
def _cleanup_schemas():
    """每个用例结束后 DROP 它建过的全部 schema（级联），测试库不残留数据。"""
    yield
    cleanup_envs()


@pytest.fixture
def env() -> Env:
    return make_env("case")


@pytest.fixture
def start() -> date:
    return START
