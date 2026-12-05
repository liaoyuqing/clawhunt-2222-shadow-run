"""AC2：14 天到期自动停止，摘要写入校准运行记录（冻结时钟）。"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select

from app.core.clock import FrozenClock
from app.models.calib import CalibrationRun, ShadowDailyDiff, ShadowJob
from app.services.production_daily import run_production_daily
from app.services.shadow_queue import ShadowScheduler
from tests.factories import seed, seed_env

START = date(2026, 1, 5)


def test_fourteen_day_window_stops_and_writes_summary(env):
    seed_env(env, START, with_shadow=True, shadow_days=14)
    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings)

    enqueued_by_day: list[int] = []
    for offset in range(16):
        clock.set(START + timedelta(days=offset))
        with env.factory() as session:
            result = run_production_daily(session, clock=clock, shadow=scheduler)
        enqueued_by_day.append(result.shadow.enqueued if result.shadow else -1)

    # 第 1-14 天各入队 2 个作业（健康分 + 匹配），第 15、16 天不再入队
    assert enqueued_by_day[:14] == [2] * 14
    assert enqueued_by_day[14:] == [0, 0]

    with env.factory() as session:
        runs = session.scalars(select(CalibrationRun).order_by(CalibrationRun.kind)).all()
        assert len(runs) == 2
        for run in runs:
            assert run.status == "stopped"
            assert run.stop_reason == "duration_reached"
            assert run.days_completed == 14
            assert run.stopped_on == START + timedelta(days=13)
            assert run.summary is not None
            assert run.summary["days_completed"] == 14
            assert run.summary["stop_reason"] == "duration_reached"

        health_run = next(run for run in runs if run.kind == "health")
        assert health_run.summary["health"]["days"] == 14
        assert health_run.summary["health"]["health_mad_mean"] > 0
        assert health_run.summary["health"]["status_changed_total"] > 0

        match_run = next(run for run in runs if run.kind == "match")
        assert match_run.summary["match"]["days"] == 14
        assert match_run.summary["match"]["demand_cards_total"] == 6

        health_diffs = session.scalars(
            select(ShadowDailyDiff).where(ShadowDailyDiff.kind == "health")
        ).all()
        assert len(health_diffs) == 14
        assert sorted(row.run_date for row in health_diffs) == [START + timedelta(days=i) for i in range(14)]

        # 到期后不再新增差异行，也不再有排队作业
        queued = session.scalar(select(func.count()).select_from(ShadowJob).where(ShadowJob.status == "queued"))
        assert queued == 0
        total_jobs = session.scalar(select(func.count()).select_from(ShadowJob))
        assert total_jobs == 28


def test_expired_run_does_not_run_after_window(env):
    seed_env(env, START, with_shadow=True, shadow_days=3)
    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings)
    for offset in range(3):
        clock.set(START + timedelta(days=offset))
        with env.factory() as session:
            run_production_daily(session, clock=clock, shadow=scheduler)

    with env.factory() as session:
        run = session.scalars(select(CalibrationRun).where(CalibrationRun.kind == "health")).one()
        assert run.status == "stopped"
        assert run.days_completed == 3
        assert run.stop_reason == "duration_reached"

    clock.set(START + timedelta(days=10))
    with env.factory() as session:
        result = run_production_daily(session, clock=clock, shadow=scheduler)
    assert result.shadow.enqueued == 0
    with env.factory() as session:
        assert session.scalar(select(func.count()).select_from(ShadowDailyDiff).where(ShadowDailyDiff.kind == "health")) == 3
