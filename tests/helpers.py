"""测试环境构造与生产状态快照。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import Base
from app.db.session import build_engine, build_session_factory
from app.models.crm import Company
from app.models.match import DemandCard, MatchResult
from app.models.ops import LifecycleAction, Notification, ReviewQueueItem, TodoItem


@dataclass
class Env:
    db_path: Path
    settings: Settings
    engine: Engine
    factory: sessionmaker[Session]


def make_env(db_path: Path, *, timeout: int = 1800, days: int = 14, dispatch: str = "inline") -> Env:
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        shadow_days=days,
        shadow_timeout_seconds=timeout,
        shadow_match_top_n=10,
        shadow_dispatch=dispatch,
        internal_api_token="test-token",
    )
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    return Env(db_path=db_path, settings=settings, engine=engine, factory=build_session_factory(engine))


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
