"""校准（calib）schema：版本、运行记录、影子结果、每日差异、作业队列。"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now

CALIB_SCHEMA = "calib"


class ScoringVersion(Base):
    """评分版本：draft / shadow / active / retired。weights 是候选权重。"""

    __tablename__ = "scoring_version"
    __table_args__ = (UniqueConstraint("org_id", "kind", "version_label", name="uq_scoring_version_label"), {"schema": CALIB_SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    version_label: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True)
    weights: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    thresholds: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    shadow_started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    shadow_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class CalibrationRun(Base):
    """校准运行记录：一次影子运行窗口（默认 14 天），到期写入 summary 并停止。"""

    __tablename__ = "calibration_run"
    __table_args__ = (UniqueConstraint("version_id", "started_on", name="uq_calibration_run_version_start"), {"schema": CALIB_SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calib.scoring_version.id"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    started_on: Mapped[date] = mapped_column(Date, nullable=False)
    planned_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    days_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running", index=True)
    stop_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    stopped_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_run_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ShadowHealthScore(Base):
    """影子健康分：同一批企业、同一天，用候选权重重算的结果。"""

    __tablename__ = "shadow_health_score"
    __table_args__ = (
        UniqueConstraint("run_id", "run_date", "company_id", name="uq_shadow_health_run_date_company"),
        {"schema": CALIB_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calib.calibration_run.id"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    run_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    base_score: Mapped[float] = mapped_column(Float, nullable=False)
    delta: Mapped[float] = mapped_column(Float, nullable=False)
    lifecycle_state: Mapped[str] = mapped_column(String(20), nullable=False)
    base_lifecycle_state: Mapped[str] = mapped_column(String(20), nullable=False)
    status_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False, default="same")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ShadowMatchResult(Base):
    """影子匹配结果：当天新增需求卡的前 N 候选（含与生产结果的对照列）。"""

    __tablename__ = "shadow_match_result"
    __table_args__ = (
        UniqueConstraint("run_id", "run_date", "demand_card_id", "rank", name="uq_shadow_match_run_card_rank"),
        {"schema": CALIB_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calib.calibration_run.id"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    run_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    demand_card_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    base_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    base_company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    in_base_top_n: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    top1_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ShadowDailyDiff(Base):
    """每日差异：健康分 MAD/分位、状态变化、匹配重合率与 Kendall tau。"""

    __tablename__ = "shadow_daily_diff"
    __table_args__ = (
        UniqueConstraint("run_id", "run_date", name="uq_shadow_daily_diff_run_date"),
        {"schema": CALIB_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calib.calibration_run.id"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    run_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    company_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    health_mad: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta_p50: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta_p90: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    status_changed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status_changed_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    status_up_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status_down_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    demand_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    match_overlap_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    kendall_tau_median: Mapped[float | None] = mapped_column(Float, nullable=True)
    top1_changed_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ShadowJob(Base):
    """独立队列的作业行：唯一键保证同一天同一运行只入队一次。"""

    __tablename__ = "shadow_job"
    __table_args__ = (
        UniqueConstraint("run_id", "run_date", name="uq_shadow_job_run_date"),
        {"schema": CALIB_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calib.calibration_run.id"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    run_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(String(400), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
