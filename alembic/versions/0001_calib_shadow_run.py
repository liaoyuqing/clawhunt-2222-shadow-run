"""calib schema: 评分版本、运行记录、影子结果、每日差异、作业队列

Revision ID: 0001_calib_shadow
Revises:
Create Date: 2026-01-06

目标库统一为 PostgreSQL 16。schema 名默认 calib；
测试与多租户部署可用环境变量 CALIB_SCHEMA 换名，
迁移链用同一个名字建 schema、建表、建索引与唯一约束。
"""
from __future__ import annotations

import os
import re

from alembic import op
import sqlalchemy as sa

revision = "0001_calib_shadow"
down_revision = None
branch_labels = None
depends_on = None

_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def target_schema() -> str:
    """本次迁移要建的 schema 名：默认 calib，可由环境变量或 alembic 属性覆盖。"""
    ctx = op.get_context()
    raw = ctx.config.attributes.get("calib_schema") or os.environ.get("CALIB_SCHEMA") or "calib"
    name = str(raw).strip()
    if not _NAME_RE.match(name):
        raise ValueError(f"CALIB_SCHEMA 不是合法 schema 名：{name!r}")
    return name


def upgrade() -> None:
    schema = target_schema()
    op.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')

    op.create_table(
        "scoring_version",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("version_label", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("thresholds", sa.JSON(), nullable=False),
        sa.Column("shadow_started_on", sa.Date(), nullable=True),
        sa.Column("shadow_days", sa.Integer(), nullable=True),
        sa.Column("notes", sa.String(length=240), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("org_id", "kind", "version_label", name="uq_scoring_version_label"),
        schema=schema,
    )
    op.create_index("ix_scoring_version_org_id", "scoring_version", ["org_id"], schema=schema)
    op.create_index("ix_scoring_version_status", "scoring_version", ["status"], schema=schema)

    op.create_table(
        "calibration_run",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("started_on", sa.Date(), nullable=False),
        sa.Column("planned_days", sa.Integer(), nullable=False),
        sa.Column("days_completed", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("stop_reason", sa.String(length=60), nullable=True),
        sa.Column("stopped_on", sa.Date(), nullable=True),
        sa.Column("last_run_on", sa.Date(), nullable=True),
        sa.Column("summary", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["version_id"], [f"{schema}.scoring_version.id"], name="fk_calibration_run_version"),
        sa.UniqueConstraint("version_id", "started_on", name="uq_calibration_run_version_start"),
        schema=schema,
    )
    op.create_index("ix_calibration_run_org_id", "calibration_run", ["org_id"], schema=schema)
    op.create_index("ix_calibration_run_version_id", "calibration_run", ["version_id"], schema=schema)
    op.create_index("ix_calibration_run_status", "calibration_run", ["status"], schema=schema)

    op.create_table(
        "shadow_health_score",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("base_score", sa.Float(), nullable=False),
        sa.Column("delta", sa.Float(), nullable=False),
        sa.Column("lifecycle_state", sa.String(length=20), nullable=False),
        sa.Column("base_lifecycle_state", sa.String(length=20), nullable=False),
        sa.Column("status_changed", sa.Boolean(), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], [f"{schema}.calibration_run.id"], name="fk_shadow_health_run"),
        sa.UniqueConstraint("run_id", "run_date", "company_id", name="uq_shadow_health_run_date_company"),
        schema=schema,
    )
    op.create_index("ix_shadow_health_score_run_id", "shadow_health_score", ["run_id"], schema=schema)
    op.create_index("ix_shadow_health_score_run_date", "shadow_health_score", ["run_date"], schema=schema)
    op.create_index("ix_shadow_health_score_company_id", "shadow_health_score", ["company_id"], schema=schema)

    op.create_table(
        "shadow_match_result",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("demand_card_id", sa.Uuid(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("base_rank", sa.Integer(), nullable=True),
        sa.Column("base_company_id", sa.Uuid(), nullable=True),
        sa.Column("in_base_top_n", sa.Boolean(), nullable=False),
        sa.Column("top1_changed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], [f"{schema}.calibration_run.id"], name="fk_shadow_match_run"),
        sa.UniqueConstraint("run_id", "run_date", "demand_card_id", "rank", name="uq_shadow_match_run_card_rank"),
        schema=schema,
    )
    op.create_index("ix_shadow_match_result_run_id", "shadow_match_result", ["run_id"], schema=schema)
    op.create_index("ix_shadow_match_result_run_date", "shadow_match_result", ["run_date"], schema=schema)
    op.create_index("ix_shadow_match_result_demand_card_id", "shadow_match_result", ["demand_card_id"], schema=schema)

    op.create_table(
        "shadow_daily_diff",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("company_count", sa.Integer(), nullable=False),
        sa.Column("health_mad", sa.Float(), nullable=True),
        sa.Column("delta_p50", sa.Float(), nullable=True),
        sa.Column("delta_p90", sa.Float(), nullable=True),
        sa.Column("delta_max", sa.Float(), nullable=True),
        sa.Column("status_changed_count", sa.Integer(), nullable=False),
        sa.Column("status_changed_ratio", sa.Float(), nullable=True),
        sa.Column("status_up_count", sa.Integer(), nullable=False),
        sa.Column("status_down_count", sa.Integer(), nullable=False),
        sa.Column("demand_count", sa.Integer(), nullable=False),
        sa.Column("match_overlap_ratio", sa.Float(), nullable=True),
        sa.Column("kendall_tau_median", sa.Float(), nullable=True),
        sa.Column("top1_changed_ratio", sa.Float(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], [f"{schema}.calibration_run.id"], name="fk_shadow_daily_diff_run"),
        sa.UniqueConstraint("run_id", "run_date", name="uq_shadow_daily_diff_run_date"),
        schema=schema,
    )
    op.create_index("ix_shadow_daily_diff_run_id", "shadow_daily_diff", ["run_id"], schema=schema)
    op.create_index("ix_shadow_daily_diff_run_date", "shadow_daily_diff", ["run_date"], schema=schema)

    op.create_table(
        "shadow_job",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=400), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], [f"{schema}.calibration_run.id"], name="fk_shadow_job_run"),
        sa.UniqueConstraint("run_id", "run_date", name="uq_shadow_job_run_date"),
        schema=schema,
    )
    op.create_index("ix_shadow_job_status", "shadow_job", ["status"], schema=schema)
    op.create_index("ix_shadow_job_run_date", "shadow_job", ["run_date"], schema=schema)
    op.create_index("ix_shadow_job_run_id", "shadow_job", ["run_id"], schema=schema)


def downgrade() -> None:
    schema = target_schema()
    op.drop_table("shadow_job", schema=schema)
    op.drop_table("shadow_daily_diff", schema=schema)
    op.drop_table("shadow_match_result", schema=schema)
    op.drop_table("shadow_health_score", schema=schema)
    op.drop_table("calibration_run", schema=schema)
    op.drop_table("scoring_version", schema=schema)
    op.execute(f'DROP SCHEMA IF EXISTS "{schema}"')
