"""影子运行核心：按天用候选权重重算健康分/匹配，并写每日差异。

隔离边界：
1. 影子会话在 flush 阶段安装写入护栏，只允许写 calib 影子表与运行记录；
2. 不调用 lifecycle.apply_transition，不写待办 / 通知 / 复核队列；
3. 差异统计只读生产字段（company.health_score、company.lifecycle_state、match_result）。
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.db.guard import install_shadow_write_guard
from app.models.calib import CalibrationRun, ScoringVersion, ShadowDailyDiff, ShadowHealthScore, ShadowMatchResult
from app.models.crm import Company
from app.models.match import DemandCard, MatchResult
from app.services.diff import aggregate_summary, summarize_health, summarize_match
from app.services.health import (
    DEFAULT_HEALTH_WEIGHTS,
    DEFAULT_LIFECYCLE_THRESHOLDS,
    lifecycle_state,
    normalize_health_weights,
    score_company,
)
from app.services.matching import normalize_match_weights, rank_candidates

logger = logging.getLogger(__name__)


class ShadowTimeoutError(RuntimeError):
    """影子任务超出 30 分钟预算。"""


class Deadline:
    """协作式超时：在阶段边界检查，超时抛 ShadowTimeoutError 由队列记失败。"""

    def __init__(self, timeout_seconds: float | None) -> None:
        self.timeout_seconds = timeout_seconds
        self._expires_at = None if timeout_seconds is None else time.monotonic() + timeout_seconds

    @property
    def expired(self) -> bool:
        return self._expires_at is not None and time.monotonic() >= self._expires_at

    def check(self, phase: str) -> None:
        if self.expired:
            raise ShadowTimeoutError(f"影子运行在 {phase} 阶段超时（预算 {self.timeout_seconds} 秒）")


@dataclass
class DayOutcome:
    run_id: uuid.UUID
    kind: str
    status: str
    run_date: date
    rows_written: int = 0
    diff: dict | None = None
    note: str | None = None
    duration_ms: int = 0


def _diff_to_dict(row: ShadowDailyDiff) -> dict:
    return {
        "run_date": row.run_date.isoformat(),
        "kind": row.kind,
        "company_count": row.company_count,
        "health_mad": row.health_mad,
        "delta_p50": row.delta_p50,
        "delta_p90": row.delta_p90,
        "delta_max": row.delta_max,
        "status_changed_count": row.status_changed_count,
        "status_changed_ratio": row.status_changed_ratio,
        "status_up_count": row.status_up_count,
        "status_down_count": row.status_down_count,
        "demand_count": row.demand_count,
        "match_overlap_ratio": row.match_overlap_ratio,
        "kendall_tau_median": row.kendall_tau_median,
        "top1_changed_ratio": row.top1_changed_ratio,
    }


class ShadowRunner:
    """一次调用处理一个 (run, run_date) 作业，保证幂等。"""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Clock,
        top_n: int = 10,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock
        self._top_n = top_n

    # -- 对外入口 ---------------------------------------------------------
    def run_job(self, run_id: uuid.UUID, run_date: date, deadline: Deadline | None = None) -> DayOutcome:
        deadline = deadline or Deadline(None)
        session = self._session_factory()
        install_shadow_write_guard(session)
        started = time.monotonic()
        try:
            deadline.check("load")
            run = session.get(CalibrationRun, run_id)
            if run is None:
                raise LookupError(f"校准运行不存在：{run_id}")
            skip_note = self._skip_reason(run, run_date)
            if skip_note is not None:
                if skip_note in {"duration_reached", "window_elapsed"}:
                    self._stop_run(session, run, run.last_run_on or run_date, skip_note)
                    session.commit()
                return DayOutcome(
                    run_id=run.id,
                    kind=run.kind,
                    status="skipped",
                    run_date=run_date,
                    note=skip_note,
                    duration_ms=int((time.monotonic() - started) * 1000),
                )

            if run.kind == "health":
                rows, diff = self._run_health(session, run, run_date, deadline)
            elif run.kind == "match":
                rows, diff = self._run_match(session, run, run_date, deadline)
            else:
                raise ValueError(f"未知的校准类型：{run.kind}")

            deadline.check("before_commit")
            run.days_completed += 1
            run.last_run_on = run_date
            session.add(diff)
            if run.days_completed >= run.planned_days:
                session.flush()
                self._stop_run(session, run, run_date, "duration_reached")
            session.commit()
            return DayOutcome(
                run_id=run.id,
                kind=run.kind,
                status="recorded",
                run_date=run_date,
                rows_written=rows,
                diff=_diff_to_dict(diff),
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def run_date(self, run_date: date, deadline: Deadline | None = None) -> list[DayOutcome]:
        """运行当天所有 status=running 的校准运行（CLI 与测试用）。"""
        deadline = deadline or Deadline(None)
        with self._session_factory() as session:
            run_ids = list(
                session.scalars(select(CalibrationRun.id).where(CalibrationRun.status == "running")).all()
            )
        return [self.run_job(run_id, run_date, deadline) for run_id in run_ids]

    # -- 跳过与到期 -------------------------------------------------------
    def _skip_reason(self, run: CalibrationRun, run_date: date) -> str | None:
        if run.status != "running":
            return f"run_{run.status}"
        if run.started_on > run_date:
            return "before_start"
        if run.last_run_on is not None and run.last_run_on >= run_date:
            return "already_ran"
        if run.days_completed >= run.planned_days:
            return "duration_reached"
        if (run_date - run.started_on).days >= run.planned_days:
            return "window_elapsed"
        return None

    def _stop_run(self, session: Session, run: CalibrationRun, stopped_on: date, reason: str) -> None:
        deadline_rows = session.scalars(
            select(ShadowDailyDiff).where(ShadowDailyDiff.run_id == run.id).order_by(ShadowDailyDiff.run_date)
        ).all()
        version = session.get(ScoringVersion, run.version_id)
        if run.stop_reason is None:
            run.stop_reason = reason
        run.status = "stopped"
        run.stopped_on = stopped_on
        run.summary = aggregate_summary(
            [_diff_to_dict(row) for row in deadline_rows],
            meta={
                "run_id": str(run.id),
                "version_id": str(run.version_id),
                "version_label": version.version_label if version else None,
                "kind": run.kind,
                "planned_days": run.planned_days,
                "days_completed": run.days_completed,
                "started_on": run.started_on.isoformat(),
                "stopped_on": stopped_on.isoformat(),
                "stop_reason": reason,
            },
        )

    # -- 健康分影子 -------------------------------------------------------
    def _run_health(
        self, session: Session, run: CalibrationRun, run_date: date, deadline: Deadline
    ) -> tuple[int, ShadowDailyDiff]:
        version = session.get(ScoringVersion, run.version_id)
        if version is None:
            raise LookupError(f"评分版本不存在：{run.version_id}")
        weights = normalize_health_weights(version.weights or None)
        thresholds = {**DEFAULT_LIFECYCLE_THRESHOLDS, **(version.thresholds or {})}
        base_weights = self._active_health_weights(session, run)

        companies = session.scalars(
            select(Company)
            .where(Company.org_id == run.org_id, Company.deleted_at.is_(None))
            .order_by(Company.name, Company.id)
        ).all()
        deadline.check("health_scoring")

        pairs: list[tuple[float, float, str, str]] = []
        rows = 0
        for index, company in enumerate(companies, start=1):
            base_score = (
                float(company.health_score)
                if company.health_score is not None
                else score_company(company, base_weights)
            )
            base_state = company.lifecycle_state or lifecycle_state(base_score, None)
            shadow_score = score_company(company, weights)
            shadow_state = lifecycle_state(shadow_score, thresholds)
            session.add(
                ShadowHealthScore(
                    run_id=run.id,
                    version_id=run.version_id,
                    org_id=run.org_id,
                    run_date=run_date,
                    company_id=company.id,
                    score=shadow_score,
                    base_score=round(base_score, 2),
                    delta=round(shadow_score - base_score, 2),
                    lifecycle_state=shadow_state,
                    base_lifecycle_state=base_state,
                    status_changed=shadow_state != base_state,
                    direction=("up" if shadow_score > base_score else "down" if shadow_score < base_score else "same"),
                )
            )
            pairs.append((base_score, shadow_score, base_state, shadow_state))
            rows += 1
            if index % 200 == 0:
                deadline.check("health_scoring")

        summary = summarize_health(pairs)
        diff = ShadowDailyDiff(
            run_id=run.id,
            version_id=run.version_id,
            org_id=run.org_id,
            run_date=run_date,
            kind="health",
            detail={"weights": weights, "thresholds": thresholds, "base_weights": base_weights},
            **summary,
        )
        return rows, diff

    def _active_health_weights(self, session: Session, run: CalibrationRun) -> Mapping[str, float]:
        active = session.scalars(
            select(ScoringVersion).where(
                ScoringVersion.org_id == run.org_id,
                ScoringVersion.kind == "health",
                ScoringVersion.status == "active",
            )
        ).first()
        return normalize_health_weights(active.weights if active else DEFAULT_HEALTH_WEIGHTS)

    # -- 匹配影子 ---------------------------------------------------------
    def _run_match(
        self, session: Session, run: CalibrationRun, run_date: date, deadline: Deadline
    ) -> tuple[int, ShadowDailyDiff]:
        version = session.get(ScoringVersion, run.version_id)
        if version is None:
            raise LookupError(f"评分版本不存在：{run.version_id}")
        weights = normalize_match_weights(version.weights or None)

        companies = session.scalars(
            select(Company)
            .where(Company.org_id == run.org_id, Company.deleted_at.is_(None))
            .order_by(Company.name, Company.id)
        ).all()
        cards = session.scalars(
            select(DemandCard)
            .where(
                DemandCard.org_id == run.org_id,
                DemandCard.published_on == run_date,
                DemandCard.status == "open",
            )
            .order_by(DemandCard.title, DemandCard.id)
        ).all()
        deadline.check("match_ranking")

        base_rows: dict[uuid.UUID, list[MatchResult]] = {}
        if cards:
            rows = session.scalars(
                select(MatchResult).where(MatchResult.demand_card_id.in_([card.id for card in cards]))
            ).all()
            for row in rows:
                base_rows.setdefault(row.demand_card_id, []).append(row)

        written = 0
        per_card: list[tuple[list[uuid.UUID], list[uuid.UUID]]] = []
        for card in cards:
            ranked = rank_candidates(companies, card, weights, top_n=self._top_n)
            base_ranked = sorted(base_rows.get(card.id, []), key=lambda row: row.rank)
            base_ids = [row.company_id for row in base_ranked]
            shadow_ids = [candidate.company_id for candidate in ranked]
            base_rank_map = {row.company_id: row.rank for row in base_ranked}
            top1_changed = bool(base_ids and shadow_ids and base_ids[0] != shadow_ids[0])
            for candidate in ranked:
                session.add(
                    ShadowMatchResult(
                        run_id=run.id,
                        version_id=run.version_id,
                        org_id=run.org_id,
                        run_date=run_date,
                        demand_card_id=card.id,
                        rank=candidate.rank,
                        company_id=candidate.company_id,
                        score=candidate.score,
                        base_rank=base_rank_map.get(candidate.company_id),
                        base_company_id=base_ids[candidate.rank - 1] if candidate.rank - 1 < len(base_ids) else None,
                        in_base_top_n=candidate.company_id in base_rank_map,
                        top1_changed=top1_changed,
                    )
                )
                written += 1
            per_card.append((base_ids, shadow_ids))
            deadline.check("match_ranking")

        summary = summarize_match(per_card)
        diff = ShadowDailyDiff(
            run_id=run.id,
            version_id=run.version_id,
            org_id=run.org_id,
            run_date=run_date,
            kind="match",
            detail={"weights": weights, "top_n": self._top_n},
            **summary,
        )
        return written, diff
