"""生产匹配：需求卡 → 前 N 家企业。影子用候选权重重排同一批企业。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Iterable, Mapping, Protocol, Sequence

DEFAULT_MATCH_WEIGHTS: dict[str, float] = {
    "industry": 0.35,
    "tier": 0.20,
    "activity": 0.30,
    "renewal": 0.15,
}

TIER_FIT: dict[str, float] = {"diamond": 100.0, "gold": 85.0, "silver": 70.0, "standard": 55.0}


class MatchCompany(Protocol):
    id: uuid.UUID
    name: str
    industry: str
    member_tier: str
    activity_score: float
    renewal_score: float


class MatchDemand(Protocol):
    industry: str


@dataclass(frozen=True)
class RankedCandidate:
    rank: int
    company_id: uuid.UUID
    score: float


def normalize_match_weights(raw: Mapping[str, float] | None) -> dict[str, float]:
    weights: dict[str, float] = {}
    for factor, default in DEFAULT_MATCH_WEIGHTS.items():
        value = float((raw or {}).get(factor, default))
        if value < 0:
            raise ValueError(f"匹配权重不能为负：{factor}={value}")
        weights[factor] = value
    return weights


def match_score(company: MatchCompany, demand: MatchDemand, weights: Mapping[str, float]) -> float:
    industry_fit = 100.0 if company.industry == demand.industry else 40.0
    tier_fit = TIER_FIT.get(company.member_tier, 55.0)
    score = (
        weights["industry"] * industry_fit
        + weights["tier"] * tier_fit
        + weights["activity"] * float(company.activity_score)
        + weights["renewal"] * float(company.renewal_score)
    )
    weight_sum = sum(weights.values()) or 1.0
    return round(score / weight_sum, 4)


def rank_candidates(
    companies: Iterable[MatchCompany],
    demand: MatchDemand,
    weights: Mapping[str, float],
    *,
    top_n: int = 10,
) -> list[RankedCandidate]:
    scored = [(match_score(c, demand, weights), c) for c in companies]
    # 同分时按企业名与 id 排序，保证跨进程、跨数据库的确定性。
    scored.sort(key=lambda item: (-item[0], item[1].name, str(item[1].id)))
    return [
        RankedCandidate(rank=index, company_id=company.id, score=score)
        for index, (score, company) in enumerate(scored[:top_n], start=1)
    ]


def top_ids(ranked: Sequence[RankedCandidate]) -> list[uuid.UUID]:
    return [item.company_id for item in ranked]
