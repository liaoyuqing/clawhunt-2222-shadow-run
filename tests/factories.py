"""固定种子：虚构会员企业、需求卡、评分版本与校准运行。"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.calib import CalibrationRun, ScoringVersion
from app.models.crm import Company
from app.models.match import DemandCard

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")

INDUSTRIES = ["manufacturing", "trade", "logistics", "tech", "finance"]
TIERS = ["diamond", "gold", "silver", "standard"]

ACTIVE_HEALTH_WEIGHTS = {"activity": 0.55, "engagement": 0.15, "commercial": 0.20, "renewal": 0.10}
CANDIDATE_HEALTH_WEIGHTS = {"activity": 0.20, "engagement": 0.15, "commercial": 0.25, "renewal": 0.40}

ACTIVE_MATCH_WEIGHTS = {"industry": 0.40, "tier": 0.25, "activity": 0.25, "renewal": 0.10}
CANDIDATE_MATCH_WEIGHTS = {"industry": 0.20, "tier": 0.15, "activity": 0.25, "renewal": 0.40}


def stable_uuid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"clawhunt2222/{kind}/{key}")


def seed_env(env, start: date, *, with_shadow: bool = True, shadow_days: int = 14) -> dict:
    with env.factory() as session:
        return seed(session, start, with_shadow=with_shadow, shadow_days=shadow_days)


def seed(session: Session, start: date, *, with_shadow: bool = True, shadow_days: int = 14) -> dict:
    """24 家企业 + 6 张需求卡；with_shadow=False 时只建 active 版本（对照组）。"""
    companies: list[Company] = []
    for index in range(24):
        company = Company(
            id=stable_uuid("company", f"{index:02d}"),
            org_id=ORG_ID,
            site_id=SITE_ID,
            name=f"虚构企业{index:02d}",
            industry=INDUSTRIES[index % len(INDUSTRIES)],
            member_tier=TIERS[index % len(TIERS)],
            activity_score=float(20 + (index * 7) % 75),
            engagement_score=float(30 + (index * 11) % 65),
            commercial_score=float(25 + (index * 13) % 70),
            renewal_score=float(15 + (index * 17) % 80),
            lifecycle_state="watch",
        )
        session.add(company)
        companies.append(company)

    health_active = ScoringVersion(
        id=stable_uuid("version", "health-active"),
        org_id=ORG_ID,
        kind="health",
        version_label="health-2025q4",
        status="active",
        weights=ACTIVE_HEALTH_WEIGHTS,
        thresholds={"active": 78.0, "watch": 58.0, "at_risk": 38.0},
    )
    match_active = ScoringVersion(
        id=stable_uuid("version", "match-active"),
        org_id=ORG_ID,
        kind="match",
        version_label="match-2025q4",
        status="active",
        weights=ACTIVE_MATCH_WEIGHTS,
        thresholds={},
    )
    session.add_all([health_active, match_active])

    cards: list[DemandCard] = []
    for index, offset in enumerate([0, 0, 1, 3, 5, 7]):
        card = DemandCard(
            id=stable_uuid("card", f"{index:02d}"),
            org_id=ORG_ID,
            site_id=SITE_ID,
            title=f"虚构需求{index:02d}",
            industry=INDUSTRIES[index % len(INDUSTRIES)],
            budget_band=["low", "mid", "high"][index % 3],
            status="open",
            published_on=start + timedelta(days=offset),
        )
        session.add(card)
        cards.append(card)

    info: dict = {"companies": companies, "cards": cards}
    if with_shadow:
        health_shadow = ScoringVersion(
            id=stable_uuid("version", "health-shadow"),
            org_id=ORG_ID,
            kind="health",
            version_label="health-candidate-r1",
            status="shadow",
            weights=CANDIDATE_HEALTH_WEIGHTS,
            thresholds={"active": 78.0, "watch": 58.0, "at_risk": 38.0},
            shadow_started_on=start,
            shadow_days=shadow_days,
        )
        match_shadow = ScoringVersion(
            id=stable_uuid("version", "match-shadow"),
            org_id=ORG_ID,
            kind="match",
            version_label="match-candidate-r1",
            status="shadow",
            weights=CANDIDATE_MATCH_WEIGHTS,
            thresholds={},
            shadow_started_on=start,
            shadow_days=shadow_days,
        )
        session.add_all([health_shadow, match_shadow])
        session.flush()
        health_run = CalibrationRun(
            id=stable_uuid("run", "health"),
            org_id=ORG_ID,
            version_id=health_shadow.id,
            kind="health",
            started_on=start,
            planned_days=shadow_days,
            days_completed=0,
            status="running",
        )
        match_run = CalibrationRun(
            id=stable_uuid("run", "match"),
            org_id=ORG_ID,
            version_id=match_shadow.id,
            kind="match",
            started_on=start,
            planned_days=shadow_days,
            days_completed=0,
            status="running",
        )
        session.add_all([health_run, match_run])
        info.update({"health_shadow": health_shadow, "match_shadow": match_shadow, "health_run": health_run, "match_run": match_run})

    session.commit()
    return info
