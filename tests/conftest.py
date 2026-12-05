from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import pytest

# 测试库桥接：pytest 只需要 export TEST_DATABASE_URL，而应用配置只读 DATABASE_URL。
# 必须在任何 app / tests 模块导入之前执行，否则导入期构造配置会直接抛错。
# 两者都缺失时不做任何注入，仍在收集阶段报「未设置 DATABASE_URL」（不回落 SQLite）。
if not os.environ.get("DATABASE_URL") and os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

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
