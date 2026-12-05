"""生成 docs/checks/ac-states.log：真实跑一遍三个验收场景并输出固定字段。

用法：python scripts/emit_evidence.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import traceback
import uuid
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from app.core.clock import FrozenClock
from app.db.base import Base
from app.db.guard import ShadowIsolationError, install_shadow_write_guard
from app.models.calib import CalibrationRun, ShadowDailyDiff, ShadowHealthScore, ShadowMatchResult
from app.models.ops import TodoItem
from app.services.production_daily import run_production_daily
from app.services.shadow_queue import ShadowScheduler
from app.services.shadow_runner import ShadowRunner
from tests.factories import ORG_ID, seed
from tests.helpers import make_env, production_snapshot, shadow_row_counts

START = date(2026, 1, 5)
FIELDS = ("AC", "检查项", "期望", "实测", "结论")


def emit(ac: str, item: str, expected: str, actual: str, passed: bool) -> None:
    print(f"{ac}\t{item}\t{expected}\t{actual}\t{'PASS' if passed else 'FAIL'}")


def _seed(env, *, with_shadow: bool) -> None:
    with env.factory() as session:
        seed(session, START, with_shadow=with_shadow)


def _run(env, clock: FrozenClock, *, with_shadow: bool):
    scheduler = ShadowScheduler(env.factory, clock=clock, settings=env.settings) if with_shadow else None
    with env.factory() as session:
        return run_production_daily(session, clock=clock, shadow=scheduler)


def scenario_ac1(base: Path) -> None:
    control = make_env(base / "ac1-control.db")
    treatment = make_env(base / "ac1-shadow.db")
    _seed(control, with_shadow=False)
    _seed(treatment, with_shadow=True)
    clock_control, clock_treatment = FrozenClock(START), FrozenClock(START)
    for offset in range(14):
        clock_control.set(START + timedelta(days=offset))
        clock_treatment.set(START + timedelta(days=offset))
        _run(control, clock_control, with_shadow=False)
        _run(treatment, clock_treatment, with_shadow=True)

    snapshot_control = production_snapshot(control.factory)
    snapshot_treatment = production_snapshot(treatment.factory)
    emit("AC1", "生产快照完全一致", "dict 相等", "equal" if snapshot_control == snapshot_treatment else "different", snapshot_control == snapshot_treatment)
    for key in ("company", "todo_item", "notification", "lifecycle_action", "review_queue_item", "match_result"):
        emit("AC1", f"{key} 行数", str(snapshot_control["counts"][key]), str(snapshot_treatment["counts"][key]), snapshot_control["counts"][key] == snapshot_treatment["counts"][key])
    rows = shadow_row_counts(treatment.factory)
    emit("AC1", "影子健康分行数", "24 x 14 = 336", str(rows["health"]), rows["health"] == 336)
    emit("AC1", "影子每日差异行数", "28（健康分 14 + 匹配 14）", str(rows["diff"]), rows["diff"] == 28)

    with treatment.factory() as session:
        health_diff = session.scalars(
            select(ShadowDailyDiff).where(ShadowDailyDiff.kind == "health").order_by(ShadowDailyDiff.run_date)
        ).first()
        match_diff = session.scalars(
            select(ShadowDailyDiff).where(ShadowDailyDiff.kind == "match", ShadowDailyDiff.demand_count > 0)
        ).first()
        runs = session.scalars(select(CalibrationRun)).all()
    emit("AC1", "样本日 health_mad", "> 0", f"{health_diff.health_mad}", health_diff.health_mad > 0)
    emit("AC1", "样本日 delta_p50/p90/max", "均已记录",
         f"{health_diff.delta_p50}/{health_diff.delta_p90}/{health_diff.delta_max}",
         None not in (health_diff.delta_p50, health_diff.delta_p90, health_diff.delta_max))
    emit("AC1", "样本日状态变化（上/下）", "上+下 = 总数",
         f"{health_diff.status_up_count}/{health_diff.status_down_count} total={health_diff.status_changed_count}",
         health_diff.status_up_count + health_diff.status_down_count == health_diff.status_changed_count)
    emit("AC1", "样本日状态变化比例", "0 <= ratio <= 1", f"{health_diff.status_changed_ratio}", 0 <= health_diff.status_changed_ratio <= 1)
    emit("AC1", "样本日匹配重合率", "已记录且 < 1", f"{match_diff.match_overlap_ratio}",
         match_diff.match_overlap_ratio is not None and match_diff.match_overlap_ratio < 1)
    emit("AC1", "样本日 Kendall tau 中位数", "已记录", f"{match_diff.kendall_tau_median}", match_diff.kendall_tau_median is not None)
    emit("AC1", "样本日 Top-1 变化比例", "已记录", f"{match_diff.top1_changed_ratio}", match_diff.top1_changed_ratio is not None)
    emit("AC1", "校准运行终态", "stopped x 2", ",".join(run.status for run in runs), all(run.status == "stopped" for run in runs))


def scenario_ac2(base: Path) -> None:
    env = make_env(base / "ac2.db")
    _seed(env, with_shadow=True)
    clock = FrozenClock(START)
    enqueued: list[int] = []
    for offset in range(16):
        clock.set(START + timedelta(days=offset))
        result = _run(env, clock, with_shadow=True)
        enqueued.append(result.shadow.enqueued if result.shadow else -1)
    emit("AC2", "前 14 天每日入队作业数", "[2] x 14", str(enqueued[:14]), enqueued[:14] == [2] * 14)
    emit("AC2", "第 15/16 天入队作业数", "[0, 0]", str(enqueued[14:]), enqueued[14:] == [0, 0])

    with env.factory() as session:
        runs = session.scalars(select(CalibrationRun).order_by(CalibrationRun.kind)).all()
        diff_count = session.scalar(select(func.count()).select_from(ShadowDailyDiff))
        health_run = next(run for run in runs if run.kind == "health")
        match_run = next(run for run in runs if run.kind == "match")
        summary = health_run.summary or {}
    emit("AC2", "运行终态", "stopped", ",".join(run.status for run in runs), all(run.status == "stopped" for run in runs))
    emit("AC2", "停止原因", "duration_reached", ",".join(str(run.stop_reason) for run in runs), all(run.stop_reason == "duration_reached" for run in runs))
    emit("AC2", "已完成天数", "14", ",".join(str(run.days_completed) for run in runs), all(run.days_completed == 14 for run in runs))
    emit("AC2", "停止日期", (START + timedelta(days=13)).isoformat(),
         ",".join(str(run.stopped_on) for run in runs), all(run.stopped_on == START + timedelta(days=13) for run in runs))
    emit("AC2", "每日差异行数", "28", str(diff_count), diff_count == 28)
    emit("AC2", "摘要写入校准运行记录", "summary 非空", "non-null" if summary else "null", bool(summary))
    emit("AC2", "摘要 days_completed", "14", str(summary.get("days_completed")), summary.get("days_completed") == 14)
    emit("AC2", "摘要健康分 MAD 均值", "> 0", str(summary.get("health", {}).get("health_mad_mean")),
         (summary.get("health", {}).get("health_mad_mean") or 0) > 0)
    emit("AC2", "摘要状态变化总数", "> 0", str(summary.get("health", {}).get("status_changed_total")),
         (summary.get("health", {}).get("status_changed_total") or 0) > 0)
    emit("AC2", "摘要需求卡总数", "6", str((match_run.summary or {}).get("match", {}).get("demand_cards_total")),
         (match_run.summary or {}).get("match", {}).get("demand_cards_total") == 6)


def scenario_ac3(base: Path) -> None:
    control = make_env(base / "ac3-control.db")
    _seed(control, with_shadow=False)
    clock_control = FrozenClock(START)
    _run(control, clock_control, with_shadow=False)
    snapshot_control = production_snapshot(control.factory)

    # 3a 影子计算抛异常
    env = make_env(base / "ac3-error.db")
    _seed(env, with_shadow=True)
    original = ShadowRunner.run_job

    def boom(self, run_id, run_date, deadline=None):
        raise RuntimeError("注入的影子计算异常")

    ShadowRunner.run_job = boom
    try:
        clock = FrozenClock(START)
        result = _run(env, clock, with_shadow=True)
    finally:
        ShadowRunner.run_job = original
    emit("AC3", "异常场景：生产完成企业数", "24", str(result.companies_scored), result.companies_scored == 24)
    emit("AC3", "异常场景：生产匹配行数", "20", str(result.match_rows), result.match_rows == 20)
    emit("AC3", "异常场景：生产快照与对照组一致", "dict 相等",
         "equal" if production_snapshot(env.factory) == snapshot_control else "different",
         production_snapshot(env.factory) == snapshot_control)
    emit("AC3", "异常场景：影子作业状态", "failed x 2",
         ",".join(item.status for item in (result.shadow.results if result.shadow else ())),
         bool(result.shadow) and result.shadow.failed == 2)
    with env.factory() as session:
        runs = session.scalars(select(CalibrationRun)).all()
        health_rows = session.scalar(select(func.count()).select_from(ShadowHealthScore))
    emit("AC3", "异常场景：运行记录", "failed + shadow_error",
         ",".join(f"{run.status}/{run.stop_reason}" for run in runs),
         all(run.status == "failed" and run.stop_reason == "shadow_error" for run in runs))
    emit("AC3", "异常场景：影子结果行数", "0", str(health_rows), health_rows == 0)

    # 3b 超时（预算 0 秒）
    timeout_env = make_env(base / "ac3-timeout.db", timeout=0)
    _seed(timeout_env, with_shadow=True)
    clock = FrozenClock(START)
    timeout_result = _run(timeout_env, clock, with_shadow=True)
    emit("AC3", "超时场景：生产完成企业数", "24", str(timeout_result.companies_scored), timeout_result.companies_scored == 24)
    emit("AC3", "超时场景：生产快照与对照组一致", "dict 相等",
         "equal" if production_snapshot(timeout_env.factory) == snapshot_control else "different",
         production_snapshot(timeout_env.factory) == snapshot_control)
    emit("AC3", "超时场景：错误类型", "ShadowTimeoutError",
         (timeout_result.shadow.results[0].error or "")[:60] if timeout_result.shadow else "none",
         bool(timeout_result.shadow) and "ShadowTimeoutError" in (timeout_result.shadow.results[0].error or ""))
    with timeout_env.factory() as session:
        timeout_runs = session.scalars(select(CalibrationRun)).all()
    emit("AC3", "超时场景：运行记录", "failed + shadow_timeout",
         ",".join(f"{run.status}/{run.stop_reason}" for run in timeout_runs),
         all(run.status == "failed" and run.stop_reason == "shadow_timeout" for run in timeout_runs))

    # 3c 调度层本身崩溃
    crash_env = make_env(base / "ac3-dispatch.db")
    _seed(crash_env, with_shadow=True)
    clock = FrozenClock(START)
    scheduler = ShadowScheduler(crash_env.factory, clock=clock, settings=crash_env.settings)

    def crash(run_date):
        raise RuntimeError("调度层崩溃")

    scheduler.dispatch = crash
    with crash_env.factory() as session:
        crash_result = run_production_daily(session, clock=clock, shadow=scheduler)
    emit("AC3", "调度崩溃：生产完成企业数", "24", str(crash_result.companies_scored), crash_result.companies_scored == 24)
    emit("AC3", "调度崩溃：已记录失败说明", "notes 含 shadow_dispatch_failed",
         str(crash_result.notes), any("shadow_dispatch_failed" in note for note in crash_result.notes))


def scenario_guard(base: Path) -> None:
    env = make_env(base / "guard.db")
    _seed(env, with_shadow=False)
    session = env.factory()
    install_shadow_write_guard(session)
    session.add(TodoItem(id=uuid.uuid4(), org_id=ORG_ID, company_id=ORG_ID, kind="manual", title="越界写入", due_on=START))
    blocked = False
    detail = ""
    try:
        session.flush()
    except ShadowIsolationError as exc:
        blocked = True
        detail = str(exc)
    finally:
        session.rollback()
        session.close()
    emit("隔离护栏", "影子会话写 todo_item", "ShadowIsolationError", detail or "未拦截", blocked)
    with env.factory() as check:
        left = check.scalar(select(func.count()).select_from(TodoItem))
    emit("隔离护栏", "回滚后无残留待办", "0", str(left), left == 0)


def main() -> int:
    print("\t".join(FIELDS))
    base = Path(tempfile.mkdtemp(prefix="clawhunt2222-evidence-"))
    failures = 0
    for name, scenario in (
        ("AC1 对照测试", scenario_ac1),
        ("AC2 冻结时钟", scenario_ac2),
        ("AC3 失败隔离", scenario_ac3),
        ("隔离护栏", scenario_guard),
    ):
        try:
            scenario(base)
        except Exception:
            failures += 1
            print(f"SCENARIO\t{name}\t异常\t{traceback.format_exc().splitlines()[-1]}\tFAIL")
    print(f"# scenarios=4 failures={failures} base={base}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
