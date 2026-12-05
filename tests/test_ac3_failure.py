"""AC3：影子任务抛异常 / 超时 / 调度层崩溃时，生产任务仍正常完成。"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.clock import FrozenClock
from app.models.calib import CalibrationRun, ShadowDailyDiff, ShadowHealthScore, ShadowJob, ShadowMatchResult
from app.services.production_daily import run_production_daily
from app.services.shadow_queue import ShadowScheduler
from app.services.shadow_runner import ShadowRunner
from tests.factories import seed, seed_env
from tests.helpers import make_env, production_snapshot

START = date(2026, 1, 5)


def _control_snapshot(tmp_path):
    control = make_env(tmp_path / "control.db")
    seed_env(control, START, with_shadow=False)
    clock = FrozenClock(START)
    with control.factory() as session:
        run_production_daily(session, clock=clock)
    return production_snapshot(control.factory)


def test_shadow_exception_keeps_production_result(env, tmp_path, monkeypatch):
    seed_env(env, START, with_shadow=True)
    control_snapshot = _control_snapshot(tmp_path)

    def boom(self, run_id, run_date, deadline=None):
        raise RuntimeError("注入的影子计算异常")

    monkeypatch.setattr(ShadowRunner, "run_job", boom)

    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings)
    with env.factory() as session:
        result = run_production_daily(session, clock=clock, shadow=scheduler)

    # 生产结果完整：24 家企业完成打分，生命周期动作照常落库
    assert result.companies_scored == 24
    assert result.transitions > 0
    assert result.todos == result.transitions
    assert result.match_rows == 20
    assert result.shadow is not None
    assert result.shadow.failed == 2
    assert result.shadow.recorded == 0
    assert "注入的影子计算异常" in (result.shadow.results[0].error or "")

    assert production_snapshot(env.factory) == control_snapshot

    with env.factory() as session:
        assert session.scalar(select(func.count()).select_from(ShadowHealthScore)) == 0
        assert session.scalar(select(func.count()).select_from(ShadowMatchResult)) == 0
        assert session.scalar(select(func.count()).select_from(ShadowDailyDiff)) == 0
        runs = session.scalars(select(CalibrationRun)).all()
        assert [(run.status, run.stop_reason) for run in runs] == [("failed", "shadow_error")] * 2
        assert all(run.summary and "注入的影子计算异常" in run.summary["error"] for run in runs)
        jobs = session.scalars(select(ShadowJob)).all()
        assert {job.status for job in jobs} == {"failed"}


def test_shadow_timeout_keeps_production_result(tmp_path):
    env = make_env(tmp_path / "timeout.db", timeout=0)
    seed_env(env, START, with_shadow=True)
    control_snapshot = _control_snapshot(tmp_path)

    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings)
    with env.factory() as session:
        result = run_production_daily(session, clock=clock, shadow=scheduler)

    assert result.companies_scored == 24
    assert result.match_rows == 20
    assert result.shadow is not None and result.shadow.failed == 2
    assert "ShadowTimeoutError" in (result.shadow.results[0].error or "")
    assert production_snapshot(env.factory) == control_snapshot

    with env.factory() as session:
        runs = session.scalars(select(CalibrationRun)).all()
        assert [(run.status, run.stop_reason) for run in runs] == [("failed", "shadow_timeout")] * 2
        assert session.scalar(select(func.count()).select_from(ShadowDailyDiff)) == 0


def test_dispatch_crash_does_not_fail_production(env, tmp_path, monkeypatch):
    seed_env(env, START, with_shadow=True)
    control_snapshot = _control_snapshot(tmp_path)
    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings)

    def crash(run_date):
        raise RuntimeError("调度层崩溃")

    monkeypatch.setattr(scheduler, "dispatch", crash)
    with env.factory() as session:
        result = run_production_daily(session, clock=clock, shadow=scheduler)

    assert result.companies_scored == 24
    assert result.shadow is None
    assert any("shadow_dispatch_failed" in note for note in result.notes)
    assert production_snapshot(env.factory) == control_snapshot
