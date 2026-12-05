"""表结构与写隔离：calib schema、影子表字段、写入护栏、幂等。"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import inspect, select, text

from app.core.clock import FrozenClock
from app.db.guard import ShadowIsolationError, install_shadow_write_guard
from app.db.base import Base
from app.models.calib import ShadowDailyDiff
from app.models.ops import TodoItem
from app.services.production_daily import run_production_daily
from app.services.shadow_queue import ShadowScheduler
from tests.factories import ORG_ID, SITE_ID, seed, seed_env

START = date(2026, 1, 5)


def test_calibration_tables_declared_in_calib_schema():
    expected = {
        "calib.scoring_version",
        "calib.calibration_run",
        "calib.shadow_health_score",
        "calib.shadow_match_result",
        "calib.shadow_daily_diff",
        "calib.shadow_job",
    }
    keys = {f"{table.schema}.{table.name}" for table in Base.metadata.tables.values() if table.schema}
    assert expected <= keys
    diff_columns = set(Base.metadata.tables["calib.shadow_daily_diff"].columns.keys())
    assert {
        "health_mad",
        "delta_p50",
        "delta_p90",
        "delta_max",
        "status_changed_count",
        "status_changed_ratio",
        "status_up_count",
        "status_down_count",
        "match_overlap_ratio",
        "kendall_tau_median",
        "top1_changed_ratio",
    } <= diff_columns


def test_shadow_write_guard_blocks_production_table(env):
    seed_env(env, START, with_shadow=False)
    session = env.factory()
    install_shadow_write_guard(session)
    session.add(
        TodoItem(
            id=uuid.uuid4(),
            org_id=ORG_ID,
            company_id=ORG_ID,
            kind="manual",
            title="影子运行试图写待办",
            due_on=START,
        )
    )
    with pytest.raises(ShadowIsolationError, match="todo_item"):
        session.flush()
    session.rollback()
    session.close()
    with env.factory() as check:
        assert check.scalars(select(TodoItem)).all() == []


def test_same_day_run_is_idempotent(env):
    seed_env(env, START, with_shadow=True)
    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings)
    with env.factory() as session:
        first = run_production_daily(session, clock=clock, shadow=scheduler)
    assert first.shadow is not None and first.shadow.enqueued == 2

    with env.factory() as session:
        second = run_production_daily(session, clock=clock, shadow=scheduler)
    assert second.shadow is not None and second.shadow.enqueued == 0

    with env.factory() as session:
        diffs = session.scalars(select(ShadowDailyDiff)).all()
        assert len(diffs) == 2  # 健康分 + 匹配，各一条
        health = next(row for row in diffs if row.kind == "health")
        assert health.company_count == 24


def test_all_tables_created_in_postgresql_schema(env):
    """真库校验：业务表与 calib 影子表都落在本用例的独立 schema 里。"""
    with env.engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema"
            ),
            {"schema": env.schema},
        ).scalars().all()
    names = set(rows)
    assert {
        "company",
        "demand_card",
        "match_result",
        "scoring_version",
        "calibration_run",
        "shadow_health_score",
        "shadow_match_result",
        "shadow_daily_diff",
        "shadow_job",
    } <= names
    assert inspect(env.engine).get_table_names(schema=env.schema)
