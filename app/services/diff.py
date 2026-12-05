"""影子差异统计：纯函数，便于单元测试与离线复算。

统计口径（README 同步说明）：
- health_mad：|影子分 - 生产分| 的均值；
- delta_p50 / delta_p90 / delta_max：绝对差的分位数与最大值（线性插值）；
- status_changed_ratio：状态变化企业数 / 参与计算企业数；
- status_up_count / status_down_count 按 LIFECYCLE_ORDER 方向分组；
- match_overlap_ratio：影子前 N 与生产前 N 的交集 / min(生产前 N 数量, N)；
- kendall_tau_median：每张需求卡在「两边都出现的企业」上计算 tau，再取中位数；
- top1_changed_ratio：Top-1 变化的需求卡数 / 有生产结果的需求卡数。
"""

from __future__ import annotations

import uuid
from statistics import median
from typing import Iterable, Mapping, Sequence

from app.services.health import change_direction


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def percentile(values: Sequence[float], p: float) -> float | None:
    """线性插值分位数，p 取 0-100。"""
    if not values:
        return None
    if not 0 <= p <= 100:
        raise ValueError(f"分位数必须在 0-100 之间：{p}")
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    position = (len(ordered) - 1) * p / 100.0
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction, 4)


def absolute_delta_stats(deltas: Iterable[float]) -> dict[str, float | None]:
    values = [abs(float(d)) for d in deltas]
    return {
        "mad": round(sum(values) / len(values), 4) if values else None,
        "p50": percentile(values, 50),
        "p90": percentile(values, 90),
        "max": round(max(values), 4) if values else None,
    }


def kendall_tau(base_order: Sequence[uuid.UUID], shadow_order: Sequence[uuid.UUID]) -> float | None:
    """两边都出现的实体上计算 Kendall tau-a；样本不足 2 个返回 None。"""
    base_rank = {entity: index for index, entity in enumerate(base_order)}
    common = [entity for entity in shadow_order if entity in base_rank]
    if len(common) < 2:
        return None
    concordant = 0
    discordant = 0
    for i in range(len(common)):
        for j in range(i + 1, len(common)):
            left = base_rank[common[i]] - base_rank[common[j]]
            right = i - j
            if left * right > 0:
                concordant += 1
            elif left * right < 0:
                discordant += 1
    pairs = len(common) * (len(common) - 1) / 2
    return round((concordant - discordant) / pairs, 4) if pairs else None


def overlap_ratio(base_ids: Sequence[uuid.UUID], shadow_ids: Sequence[uuid.UUID]) -> float | None:
    denominator = min(len(base_ids), len(shadow_ids))
    if denominator == 0:
        return None
    overlap = len(set(base_ids) & set(shadow_ids))
    return round(overlap / denominator, 4)


def summarize_health(
    pairs: Iterable[tuple[float, float, str, str]],
) -> dict[str, float | int | None]:
    """pairs: (base_score, shadow_score, base_state, shadow_state)。"""
    rows = list(pairs)
    deltas = [shadow - base for base, shadow, _, _ in rows]
    stats = absolute_delta_stats(deltas)
    changed = [row for row in rows if row[2] != row[3]]
    up = sum(1 for row in changed if change_direction(row[2], row[3]) == "up")
    down = sum(1 for row in changed if change_direction(row[2], row[3]) == "down")
    ratio = round(len(changed) / len(rows), 4) if rows else None
    return {
        "company_count": len(rows),
        "health_mad": stats["mad"],
        "delta_p50": stats["p50"],
        "delta_p90": stats["p90"],
        "delta_max": stats["max"],
        "status_changed_count": len(changed),
        "status_changed_ratio": ratio,
        "status_up_count": up,
        "status_down_count": down,
    }


def summarize_match(
    per_card: Iterable[tuple[Sequence[uuid.UUID], Sequence[uuid.UUID]]],
) -> dict[str, float | int | None]:
    """per_card: (生产前 N 企业 id 序列, 影子前 N 企业 id 序列)。"""
    cards = list(per_card)
    if not cards:
        return {
            "demand_count": 0,
            "match_overlap_ratio": None,
            "kendall_tau_median": None,
            "top1_changed_ratio": None,
        }
    overlaps = [value for base, shadow in cards if (value := overlap_ratio(list(base), list(shadow))) is not None]
    taus = [value for base, shadow in cards if (value := kendall_tau(list(base), list(shadow))) is not None]
    top1_changed = sum(1 for base, shadow in cards if base and shadow and base[0] != shadow[0])
    return {
        "demand_count": len(cards),
        "match_overlap_ratio": round(mean(overlaps), 4) if overlaps else None,
        "kendall_tau_median": round(float(median(taus)), 4) if taus else None,
        "top1_changed_ratio": round(top1_changed / len(cards), 4),
    }


def aggregate_summary(diff_rows: Sequence[Mapping[str, object]], *, meta: Mapping[str, object]) -> dict:
    """到期摘要：把窗口内每日差异聚合成一份可读的运行摘要。"""
    health_rows = [row for row in diff_rows if row.get("kind") == "health"]
    match_rows = [row for row in diff_rows if row.get("kind") == "match"]

    def _numbers(rows: Sequence[Mapping[str, object]], key: str) -> list[float]:
        return [float(row[key]) for row in rows if row.get(key) is not None]

    health = {
        "days": len(health_rows),
        "company_days": sum(int(row.get("company_count") or 0) for row in health_rows),
        "health_mad_mean": round(mean(_numbers(health_rows, "health_mad")) or 0.0, 4) if health_rows else None,
        "delta_p90_max": max(_numbers(health_rows, "delta_p90"), default=None),
        "status_changed_total": sum(int(row.get("status_changed_count") or 0) for row in health_rows),
        "status_up_total": sum(int(row.get("status_up_count") or 0) for row in health_rows),
        "status_down_total": sum(int(row.get("status_down_count") or 0) for row in health_rows),
        "status_changed_ratio_mean": None,
    }
    health_ratios = _numbers(health_rows, "status_changed_ratio")
    if health_ratios:
        health["status_changed_ratio_mean"] = round(mean(health_ratios) or 0.0, 4)

    match = {
        "days": len(match_rows),
        "demand_cards_total": sum(int(row.get("demand_count") or 0) for row in match_rows),
        "match_overlap_ratio_mean": None,
        "kendall_tau_median": None,
        "top1_changed_ratio_mean": None,
    }
    overlap_values = _numbers(match_rows, "match_overlap_ratio")
    tau_values = _numbers(match_rows, "kendall_tau_median")
    top1_values = _numbers(match_rows, "top1_changed_ratio")
    if overlap_values:
        match["match_overlap_ratio_mean"] = round(mean(overlap_values) or 0.0, 4)
    if tau_values:
        match["kendall_tau_median"] = round(float(median(tau_values)), 4)
    if top1_values:
        match["top1_changed_ratio_mean"] = round(mean(top1_values) or 0.0, 4)

    summary = dict(meta)
    summary["health"] = health
    summary["match"] = match
    return summary
