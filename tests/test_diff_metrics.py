"""差异统计纯函数：分位数、MAD、Kendall tau、重合率、方向分组。"""

from __future__ import annotations

import uuid

import pytest

from app.services.diff import (
    absolute_delta_stats,
    aggregate_summary,
    kendall_tau,
    mean,
    overlap_ratio,
    percentile,
    summarize_health,
    summarize_match,
)


def _ids(*keys: str) -> list[uuid.UUID]:
    return [uuid.uuid5(uuid.NAMESPACE_URL, f"clawhunt2222/test/{key}") for key in keys]


def test_percentile_linear_interpolation():
    values = [1.0, 2.0, 3.0, 4.0]
    assert percentile(values, 0) == 1.0
    assert percentile(values, 50) == 2.5
    assert percentile(values, 100) == 4.0
    assert percentile([7.5], 90) == 7.5
    assert percentile([], 50) is None
    with pytest.raises(ValueError):
        percentile(values, 101)


def test_absolute_delta_stats():
    stats = absolute_delta_stats([-2.0, 4.0, -6.0])
    assert stats == {"mad": 4.0, "p50": 4.0, "p90": 5.6, "max": 6.0}


def test_health_summary_directions_and_ratio():
    pairs = [
        (60.0, 70.0, "watch", "active"),
        (50.0, 40.0, "watch", "at_risk"),
        (30.0, 30.0, "at_risk", "at_risk"),
        (20.0, 20.0, "at_risk", "at_risk"),
    ]
    summary = summarize_health(pairs)
    assert summary["company_count"] == 4
    assert summary["status_changed_count"] == 2
    assert summary["status_up_count"] == 1
    assert summary["status_down_count"] == 1
    assert summary["status_changed_ratio"] == 0.5
    assert summary["health_mad"] == 5.0
    assert summary["delta_p50"] == 5.0
    assert summary["delta_max"] == 10.0


def test_kendall_tau_orders():
    ids = _ids("a", "b", "c", "d")
    assert kendall_tau(ids, ids) == 1.0
    assert kendall_tau(ids, list(reversed(ids))) == -1.0
    assert kendall_tau(ids[:1], ids[:1]) is None
    partial = kendall_tau([ids[0], ids[1], ids[2]], [ids[1], ids[0], ids[3]])
    assert partial == -1.0


def test_overlap_ratio():
    base = _ids("a", "b", "c")
    assert overlap_ratio(base, base) == 1.0
    assert overlap_ratio(base, [base[0], base[1], _ids("d")[0]]) == pytest.approx(0.6667, abs=1e-4)
    assert overlap_ratio([], base) is None


def test_match_summary_counts_top1_changes():
    ids = _ids("a", "b", "c")
    other = _ids("x", "y", "z")
    summary = summarize_match([(ids, ids), (ids, other)])
    assert summary["demand_count"] == 2
    assert summary["match_overlap_ratio"] == 0.5
    assert summary["top1_changed_ratio"] == 0.5
    assert summary["kendall_tau_median"] == 1.0


def test_aggregate_summary_handles_empty_windows():
    summary = aggregate_summary([], meta={"planned_days": 14, "days_completed": 0})
    assert summary["planned_days"] == 14
    assert summary["health"]["health_mad_mean"] is None
    assert summary["health"]["days"] == 0
    assert summary["match"]["demand_cards_total"] == 0
    assert mean([]) is None
