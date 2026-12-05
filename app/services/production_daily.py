"""生产每日健康分重算 + 匹配生成，并把影子作业交给独立队列。

影子调度在事务提交之后进行；调度或影子失败只记录在返回值里，绝不影响
生产结果（AC3）。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.models.calib import ScoringVersion
from app.models.crm import Company
from app.models.match import DemandCard, MatchResult
from app.services.health import (
    DEFAULT_HEALTH_WEIGHTS,
    DEFAULT_LIFECYCLE_THRESHOLDS,
    lifecycle_state,
    normalize_health_weights,
    score_company,
)
from app.services.lifecycle import TransitionOutcome, apply_transition
from app.services.matching import DEFAULT_MATCH_WEIGHTS, normalize_match_weights, rank_candidates
from app.services.shadow_queue import ShadowDispatch, ShadowScheduler


@dataclass
class ProductionResult:
    run_date: date
    companies_scored: int = 0
    transitions: int = 0
    todos: int = 0
    notifications: int = 0
    reviews: int = 0
    demand_cards: int = 0
    match_rows: int = 0
    weights_label: str | None = None
    shadow: ShadowDispatch | None = None
    notes: list[str] = field(default_factory=list)


def _active_version(session: Session, org_id: uuid.UUID, kind: str) -> ScoringVersion | None:
    return session.scalars(
        select(ScoringVersion).where(
            ScoringVersion.org_id == org_id,
            ScoringVersion.kind == kind,
            ScoringVersion.status == "active",
        )
    ).first()


def run_production_daily(
    session: Session,
    *,
    clock: Clock,
    shadow: ShadowScheduler | None = None,
) -> ProductionResult:
    """生产重算：健康分 + 生命周期动作 + 当天新增需求卡的前 N 匹配。"""
    today = clock.today()
    companies = session.scalars(
        select(Company).where(Company.deleted_at.is_(None)).order_by(Company.name, Company.id)
    ).all()
    result = ProductionResult(run_date=today, companies_scored=len(companies))
    if not companies:
        return result

    org_id = companies[0].org_id
    health_version = _active_version(session, org_id, "health")
    health_weights = normalize_health_weights(
        health_version.weights if health_version else DEFAULT_HEALTH_WEIGHTS
    )
    thresholds = {**DEFAULT_LIFECYCLE_THRESHOLDS, **((health_version.thresholds if health_version else {}) or {})}
    result.weights_label = health_version.version_label if health_version else "builtin-default"

    transitions = TransitionOutcome()
    for company in companies:
        score = score_company(company, health_weights)
        company.health_score = score
        company.health_scored_on = today
        new_state = lifecycle_state(score, thresholds)
        outcome = apply_transition(
            session,
            company,
            new_state,
            org_id=company.org_id,
            reason=f"daily_recalc:{result.weights_label}",
            today=today,
        )
        transitions.merge(outcome)
    session.flush()

    result.transitions = transitions.actions
    result.todos = transitions.todos
    result.notifications = transitions.notifications
    result.reviews = transitions.reviews

    cards = session.scalars(
        select(DemandCard)
        .where(DemandCard.org_id == org_id, DemandCard.published_on == today, DemandCard.status == "open")
        .order_by(DemandCard.title, DemandCard.id)
    ).all()
    match_version = _active_version(session, org_id, "match")
    match_weights = normalize_match_weights(
        match_version.weights if match_version else DEFAULT_MATCH_WEIGHTS
    )
    for card in cards:
        # 重跑幂等：同一张卡当天只保留一份生产匹配结果
        session.execute(delete(MatchResult).where(MatchResult.demand_card_id == card.id))
        ranked = rank_candidates(companies, card, match_weights, top_n=10)
        for candidate in ranked:
            session.add(
                MatchResult(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    demand_card_id=card.id,
                    company_id=candidate.company_id,
                    rank=candidate.rank,
                    score=candidate.score,
                    weights_version_id=match_version.id if match_version else None,
                    match_date=today,
                )
            )
            result.match_rows += 1
    result.demand_cards = len(cards)
    session.commit()

    # 生产已提交，影子作业进入独立队列；任何影子异常都被 ShadowScheduler 收敛。
    if shadow is not None:
        try:
            result.shadow = shadow.dispatch(today)
        except Exception as exc:  # 兜底：调度层自身出错也不得影响已提交的生产结果
            result.notes.append(f"shadow_dispatch_failed: {type(exc).__name__}: {exc}")
    return result
