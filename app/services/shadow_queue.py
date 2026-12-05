"""独立影子队列：calib.shadow_job 表 + 单消费者 + 30 分钟超时。

生产任务只入队，不等待；inline 模式下由本进程立即消费一轮。
任何异常（含超时）都收敛在队列内，不会向生产任务抛出。
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.core.config import Settings
from app.models.calib import CalibrationRun, ShadowJob
from app.services.shadow_runner import DayOutcome, Deadline, ShadowRunner

logger = logging.getLogger(__name__)


@dataclass
class JobResult:
    job_id: uuid.UUID
    run_id: uuid.UUID
    run_date: date
    status: str
    rows_written: int = 0
    error: str | None = None


@dataclass
class ShadowDispatch:
    """生产任务拿到的影子调度回执：失败只记录，不抛出。"""
    enqueued: int = 0
    results: tuple[JobResult, ...] = ()
    error: str | None = None

    @property
    def recorded(self) -> int:
        return sum(1 for item in self.results if item.status == "done")

    @property
    def failed(self) -> int:
        return sum(1 for item in self.results if item.status == "failed")


class ShadowQueue:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Clock,
        settings: Settings,
        runner: ShadowRunner | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock
        self._settings = settings
        self._runner = runner or ShadowRunner(session_factory, clock=clock, top_n=settings.shadow_match_top_n)

    # -- 入队 -------------------------------------------------------------
    def enqueue(self, run_date: date) -> int:
        session = self._session_factory()
        try:
            runs = session.scalars(
                select(CalibrationRun).where(CalibrationRun.status == "running")
            ).all()
            created = 0
            for run in runs:
                if run.started_on > run_date:
                    continue
                if run.days_completed >= run.planned_days:
                    continue
                if run.last_run_on is not None and run.last_run_on >= run_date:
                    continue
                exists = session.scalar(
                    select(ShadowJob.id).where(
                        ShadowJob.run_id == run.id,
                        ShadowJob.run_date == run_date,
                    )
                )
                if exists is not None:
                    continue
                session.add(
                    ShadowJob(
                        run_id=run.id,
                        org_id=run.org_id,
                        run_date=run_date,
                        status="queued",
                    )
                )
                created += 1
            session.commit()
            return created
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # -- 消费 -------------------------------------------------------------
    def run_pending(self, *, run_date: date | None = None, timeout_seconds: int | None = None) -> list[JobResult]:
        job_ids = self._claim(run_date)
        results: list[JobResult] = []
        for job_id in job_ids:
            results.append(self._execute(job_id, timeout_seconds))
        return results

    def _claim(self, run_date: date | None) -> list[uuid.UUID]:
        session = self._session_factory()
        try:
            stmt = select(ShadowJob).where(ShadowJob.status == "queued").order_by(ShadowJob.requested_at, ShadowJob.id)
            if run_date is not None:
                stmt = stmt.where(ShadowJob.run_date == run_date)
            jobs = session.scalars(stmt).all()
            claimed: list[uuid.UUID] = []
            now = self._clock.now()
            for job in jobs:
                job.status = "running"
                job.attempts += 1
                job.claimed_at = now
                claimed.append(job.id)
            session.commit()
            return claimed
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _execute(self, job_id: uuid.UUID, timeout_seconds: int | None) -> JobResult:
        session = self._session_factory()
        try:
            job = session.get(ShadowJob, job_id)
            if job is None:
                raise LookupError(f"影子作业不存在：{job_id}")
            run_id, run_date = job.run_id, job.run_date
        finally:
            session.close()

        deadline = Deadline(timeout_seconds)
        try:
            outcome: DayOutcome = self._runner.run_job(run_id, run_date, deadline)
        except Exception as exc:  # 单日失败只影响该运行
            error = f"{type(exc).__name__}: {exc}"
            logger.warning("影子作业 %s 失败：%s", job_id, error)
            reason = "shadow_timeout" if type(exc).__name__ == "ShadowTimeoutError" else "shadow_error"
            self._mark_failed(job_id, run_id, run_date, reason, error)
            return JobResult(job_id=job_id, run_id=run_id, run_date=run_date, status="failed", error=error)

        self._mark_done(job_id)
        return JobResult(
            job_id=job_id,
            run_id=run_id,
            run_date=run_date,
            status="done",
            rows_written=outcome.rows_written,
        )

    def _mark_done(self, job_id: uuid.UUID) -> None:
        session = self._session_factory()
        try:
            job = session.get(ShadowJob, job_id)
            if job is not None:
                job.status = "done"
                job.finished_at = self._clock.now()
                job.error = None
            session.commit()
        finally:
            session.close()

    def _mark_failed(
        self, job_id: uuid.UUID, run_id: uuid.UUID, run_date: date, reason: str, error: str
    ) -> None:
        session = self._session_factory()
        try:
            job = session.get(ShadowJob, job_id)
            if job is not None:
                job.status = "failed"
                job.finished_at = self._clock.now()
                job.error = error[:400]
            run = session.get(CalibrationRun, run_id)
            if run is not None and run.status == "running":
                run.status = "failed"
                run.stop_reason = reason
                run.stopped_on = run_date
                run.summary = {
                    "run_id": str(run.id),
                    "kind": run.kind,
                    "days_completed": run.days_completed,
                    "stopped_on": run_date.isoformat(),
                    "stop_reason": reason,
                    "error": error[:400],
                }
            session.commit()
        except Exception:  # pragma: no cover - 记录失败本身不再抛出
            session.rollback()
            logger.exception("记录影子作业失败状态时出错")
        finally:
            session.close()


class ShadowScheduler:
    """生产任务与影子队列之间的薄适配层：dispatch 永不抛异常。"""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Clock,
        settings: Settings,
        queue: ShadowQueue | None = None,
    ) -> None:
        self._settings = settings
        self._queue = queue or ShadowQueue(session_factory, clock=clock, settings=settings)

    def dispatch(self, run_date: date) -> ShadowDispatch:
        try:
            enqueued = self._queue.enqueue(run_date)
        except Exception as exc:
            logger.exception("影子作业入队失败")
            return ShadowDispatch(error=f"enqueue_failed: {type(exc).__name__}: {exc}")
        if not enqueued or not self._settings.dispatch_inline:
            return ShadowDispatch(enqueued=enqueued)
        try:
            results = self._queue.run_pending(
                run_date=run_date,
                timeout_seconds=self._settings.shadow_timeout_seconds,
            )
        except Exception as exc:  # pragma: no cover - 队列内部已兜底
            logger.exception("影子队列消费失败")
            return ShadowDispatch(enqueued=enqueued, error=f"consume_failed: {type(exc).__name__}: {exc}")
        return ShadowDispatch(enqueued=enqueued, results=tuple(results))
