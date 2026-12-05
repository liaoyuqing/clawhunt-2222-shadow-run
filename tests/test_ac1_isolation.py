"""AC1：影子开启前后，生产 lifecycle_state、待办、通知完全一致。"""

from __future__ import annotations

from datetime import date, timedelta

from app.models.calib import CalibrationRun, ShadowDailyDiff, ShadowHealthScore, ShadowMatchResult
from app.models.ops import Notification
from sqlalchemy import func, select

from app.services.production_daily import run_production_daily
from app.services.shadow_queue import ShadowScheduler
from tests.factories import seed, seed_env
from tests.helpers import make_env, production_snapshot, shadow_row_counts

START = date(2026, 1, 5)


def _run_days(env, *, days: int, with_shadow: bool) -> None:
    from app.core.clock import FrozenClock

    clock = FrozenClock(START)
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings) if with_shadow else None
    for offset in range(days):
        clock.set(START + timedelta(days=offset))
        with env.factory() as session:
            run_production_daily(session, clock=clock, shadow=scheduler)


def test_production_state_identical_with_and_without_shadow(tmp_path):
    control = make_env(tmp_path / "control.db")
    treatment = make_env(tmp_path / "shadow.db")
    seed_env(control, START, with_shadow=False)
    seed_env(treatment, START, with_shadow=True)

    _run_days(control, days=14, with_shadow=False)
    _run_days(treatment, days=14, with_shadow=True)

    control_snapshot = production_snapshot(control.factory)
    treatment_snapshot = production_snapshot(treatment.factory)

    assert treatment_snapshot == control_snapshot, "影子开启后生产侧快照发生变化"
    assert control_snapshot["counts"]["notification"] > 0, "种子数据应至少产生一条通知，否则对照无意义"
    assert control_snapshot["counts"]["todo_item"] > 0

    rows = shadow_row_counts(treatment.factory)
    assert rows["health"] == 24 * 14
    assert rows["match"] > 0
    assert rows["diff"] == 28

    with treatment.factory() as session:
        diff = session.scalars(
            select(ShadowDailyDiff).where(ShadowDailyDiff.kind == "health").order_by(ShadowDailyDiff.run_date)
        ).all()
        assert len(diff) == 14
        assert diff[0].health_mad is not None and diff[0].health_mad > 0
        assert diff[0].status_changed_count > 0, "候选权重应让部分企业生命周期状态发生变化"
        assert diff[0].status_up_count + diff[0].status_down_count == diff[0].status_changed_count
        assert 0 <= diff[0].status_changed_ratio <= 1
        match_diff = session.scalars(select(ShadowDailyDiff).where(ShadowDailyDiff.kind == "match")).all()
        assert sum(row.demand_count for row in match_diff) == 6
        assert any(row.match_overlap_ratio is not None and row.match_overlap_ratio < 1 for row in match_diff)

        runs = session.scalars(select(CalibrationRun)).all()
        assert {run.status for run in runs} == {"stopped"}
        assert all(run.days_completed == 14 for run in runs)

        production_notifications = session.scalar(select(func.count()).select_from(Notification))
        assert production_notifications == control_snapshot["counts"]["notification"]

        # 影子表只挂在影子运行之下，不与生产表共享主键来源
        assert session.scalar(select(func.count()).select_from(ShadowMatchResult)) > 0
        assert session.scalar(select(func.count()).select_from(ShadowHealthScore)) > 0
