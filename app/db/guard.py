"""影子会话写隔离护栏。

影子运行只允许写 calib.shadow_health_score / calib.shadow_match_result /
calib.shadow_daily_diff，以及它自己的运行记录与作业行。任何对生产表
(company、todo_item、notification、lifecycle_action、review_queue_item、
match_result) 的写入都会在 flush 阶段直接抛错，而不是等到事后对比才发现。
"""

from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.orm import Session


SHADOW_WRITE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "calib.shadow_health_score",
        "calib.shadow_match_result",
        "calib.shadow_daily_diff",
        "calib.calibration_run",
        "calib.shadow_job",
    }
)


class ShadowIsolationError(RuntimeError):
    """影子运行试图写生产表时抛出。"""


def table_key(obj: object) -> str:
    table = getattr(obj, "__table__", None)
    if table is None:
        return type(obj).__name__
    return f"{table.schema}.{table.name}" if table.schema else table.name


def install_shadow_write_guard(session: Session) -> None:
    session.info["shadow_write_guard"] = True


def _collect_pending(session: Session) -> list[object]:
    return [*session.new, *session.dirty, *session.deleted]


@event.listens_for(Session, "after_flush")
def _verify_shadow_writes(session: Session, flush_context) -> None:  # noqa: ANN001, ARG001
    if not session.info.get("shadow_write_guard"):
        return
    for obj in _collect_pending(session):
        key = table_key(obj)
        if key not in SHADOW_WRITE_ALLOWLIST:
            raise ShadowIsolationError(
                f"影子运行禁止写生产表 {key}；允许写入的表为 {sorted(SHADOW_WRITE_ALLOWLIST)}"
            )


def assert_shadow_only(session: Session, objects: list[object]) -> None:
    """显式校验（供测试与离线排查复用）。"""
    for obj in objects:
        key = table_key(obj)
        if key not in SHADOW_WRITE_ALLOWLIST:
            raise ShadowIsolationError(f"影子运行禁止写生产表 {key}")
