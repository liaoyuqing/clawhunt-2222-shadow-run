"""测试环境构造与生产状态快照（PostgreSQL 16）。

每个 Env 在同一个 PostgreSQL 实例里建独立 schema（业务表与 calib.* 都落进去），
用例结束由 conftest 的清理夹具 DROP SCHEMA ... CASCADE，测试库不残留数据。
连接串只从环境变量读取（TEST_DATABASE_URL 优先，其次 DATABASE_URL）：
  export TEST_DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<db>
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, validate_database_url
from app.db.base import Base
from app.db.session import build_engine, build_session_factory
from app.models.crm import Company
from app.models.match import DemandCard, MatchResult
from app.models.ops import LifecycleAction, Notification, ReviewQueueItem, TodoItem

BASE_URL_ENVS = ("TEST_DATABASE_URL", "DATABASE_URL")
_CREATED: list[tuple[Engine, str]] = []


def base_database_url() -> str:
    """测试库连接串：TEST_DATABASE_URL 优先，其次 DATABASE_URL；都缺失直接失败。"""
    for name in BASE_URL_ENVS:
        raw = os.environ.get(name)
        if raw and raw.strip():
            return validate_database_url(raw)
    raise RuntimeError(
        "测试需要 PostgreSQL 16：请先 export TEST_DATABASE_URL="
        "postgresql+psycopg://<user>:<password>@<host>:5432/<db>"
    )


@dataclass
class Env:
    schema: str
    settings: Settings
    engine: Engine
    factory: sessionmaker[Session]
    labels: list[str] = field(default_factory=list)


def make_env(label: str = "env", *, timeout: int = 1800, days: int = 14, dispatch: str = "inline") -> Env:
    """在测试库里建一个独立 schema 的完整环境（业务表 + calib schema 的表）。"""
    raw_name = "clawhunt2222_" + label + "_" + uuid.uuid4().hex[:8]
    schema = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in raw_name).lower()[:60]
    settings = Settings(
        database_url=base_database_url(),
        db_schema=schema,
        shadow_days=days,
        shadow_timeout_seconds=timeout,
        shadow_match_top_n=10,
        shadow_dispatch=dispatch,
        internal_api_token="test-token",
    )
    engine = build_engine(settings.database_url, schema=settings.db_schema)
    with engine.begin() as connection:
        connection.execute(text("CREATE SCHEMA IF NOT EXISTS \"" + schema + "\""))
    Base.metadata.create_all(engine)
    _CREATED.append((engine, schema))
    return Env(
        schema=schema,
        settings=settings,
        engine=engine,
        factory=build_session_factory(engine),
        labels=[label],
    )


def cleanup_envs() -> list[str]:
    """DROP 本进程创建过的全部测试 schema，返回被清理的 schema 名。"""
    dropped: list[str] = []
    while _CREATED:
        engine, schema = _CREATED.pop()
        try:
            with engine.begin() as connection:
                connection.execute(text("DROP SCHEMA IF EXISTS \"" + schema + "\" CASCADE"))
            dropped.append(schema)
        finally:
            engine.dispose()
    return dropped


def _count(session: Session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def production_snapshot(factory: sessionmaker[Session]) -> dict:
    """生产侧全量快照：企业状态、待办、通知、生命周期动作、复核队列、生产匹配。"""
    with factory() as session:
        companies = {
            company.name: (
                round(float(company.health_score or 0.0), 2),
                company.lifecycle_state,
                company.health_scored_on.isoformat() if company.health_scored_on else None,
            )
            for company in session.scalars(select(Company).order_by(Company.name)).all()
        }
        card_titles = {card.id: card.title for card in session.scalars(select(DemandCard)).all()}
        company_names = {company.id: company.name for company in session.scalars(select(Company)).all()}
        snapshot = {
            "companies": companies,
            "counts": {
                "company": _count(session, Company),
                "todo_item": _count(session, TodoItem),
                "notification": _count(session, Notification),
                "lifecycle_action": _count(session, LifecycleAction),
                "review_queue_item": _count(session, ReviewQueueItem),
                "match_result": _count(session, MatchResult),
            },
            "todos": sorted(
                (item.kind, item.title, item.status, item.due_on.isoformat())
                for item in session.scalars(select(TodoItem)).all()
            ),
            "notifications": sorted(
                (item.channel, item.template, json.dumps(item.payload, sort_keys=True), item.sent_on.isoformat())
                for item in session.scalars(select(Notification)).all()
            ),
            "actions": sorted(
                (item.from_state, item.to_state, item.reason, item.occurred_on.isoformat())
                for item in session.scalars(select(LifecycleAction)).all()
            ),
            "reviews": sorted(
                (item.reason, item.status, item.queued_on.isoformat())
                for item in session.scalars(select(ReviewQueueItem)).all()
            ),
            "matches": sorted(
                (
                    card_titles.get(row.demand_card_id, "?"),
                    row.rank,
                    company_names.get(row.company_id, "?"),
                    round(float(row.score), 4),
                )
                for row in session.scalars(select(MatchResult)).all()
            ),
        }
    return snapshot


def shadow_row_counts(factory: sessionmaker[Session]) -> dict:
    from app.models.calib import ShadowDailyDiff, ShadowHealthScore, ShadowMatchResult

    with factory() as session:
        return {
            "health": _count(session, ShadowHealthScore),
            "match": _count(session, ShadowMatchResult),
            "diff": _count(session, ShadowDailyDiff),
        }
