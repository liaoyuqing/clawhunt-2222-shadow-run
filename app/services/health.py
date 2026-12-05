"""健康分与生命周期状态计算（生产与影子共用同一套纯函数）。"""

from __future__ import annotations

from typing import Mapping, Protocol

HEALTH_FACTORS = ("activity", "engagement", "commercial", "renewal")

DEFAULT_HEALTH_WEIGHTS: dict[str, float] = {
    "activity": 0.40,
    "engagement": 0.25,
    "commercial": 0.25,
    "renewal": 0.10,
}

# 阈值从高到低：>= active 为 active，>= watch 为 watch，>= at_risk 为 at_risk，其余 dormant。
DEFAULT_LIFECYCLE_THRESHOLDS: dict[str, float] = {"active": 78.0, "watch": 58.0, "at_risk": 38.0}

LIFECYCLE_ORDER: dict[str, int] = {"dormant": 0, "at_risk": 1, "watch": 2, "active": 3}


class ScoredCompany(Protocol):
    activity_score: float
    engagement_score: float
    commercial_score: float
    renewal_score: float


def normalize_health_weights(raw: Mapping[str, float] | None) -> dict[str, float]:
    """校验并归一化权重：缺失分项按 0 处理，总和必须为正。"""
    weights: dict[str, float] = {}
    for factor in HEALTH_FACTORS:
        value = float((raw or {}).get(factor, 0.0))
        if value < 0:
            raise ValueError(f"健康分权重不能为负：{factor}={value}")
        weights[factor] = value
    if sum(weights.values()) <= 0:
        return dict(DEFAULT_HEALTH_WEIGHTS)
    return weights


def score_company(company: ScoredCompany, weights: Mapping[str, float]) -> float:
    """加权平均，返回两位小数；权重和不为 1 时自动归一。"""
    total = 0.0
    weight_sum = 0.0
    for factor, weight in weights.items():
        total += float(weight) * float(getattr(company, f"{factor}_score"))
        weight_sum += float(weight)
    if weight_sum <= 0:
        return 0.0
    return round(total / weight_sum, 2)


def lifecycle_state(score: float, thresholds: Mapping[str, float] | None = None) -> str:
    limits = dict(DEFAULT_LIFECYCLE_THRESHOLDS)
    limits.update({k: float(v) for k, v in (thresholds or {}).items() if k in limits})
    if score >= limits["active"]:
        return "active"
    if score >= limits["watch"]:
        return "watch"
    if score >= limits["at_risk"]:
        return "at_risk"
    return "dormant"


def state_rank(state: str) -> int:
    return LIFECYCLE_ORDER.get(state, -1)


def change_direction(base_state: str, shadow_state: str) -> str:
    """up=影子版本把企业往上抬（更健康），down=往下压，same=不变。"""
    base_rank, shadow_rank = state_rank(base_state), state_rank(shadow_state)
    if shadow_rank > base_rank:
        return "up"
    if shadow_rank < base_rank:
        return "down"
    return "same"
