"""生产生命周期动作：状态迁移时写动作、待办、通知与复核队列。

影子运行绝不调用本模块（写入护栏会在 flush 阶段拦截）。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.crm import Company
from app.models.ops import LifecycleAction, Notification, ReviewQueueItem, TodoItem


@dataclass
class TransitionOutcome:
    actions: int = 0
    todos: int = 0
    notifications: int = 0
    reviews: int = 0

    def merge(self, other: "TransitionOutcome") -> None:
        self.actions += other.actions
        self.todos += other.todos
        self.notifications += other.notifications
        self.reviews += other.reviews


@dataclass
class _Pending:
    actions: list[LifecycleAction] = field(default_factory=list)
    todos: list[TodoItem] = field(default_factory=list)
    notifications: list[Notification] = field(default_factory=list)
    reviews: list[ReviewQueueItem] = field(default_factory=list)


def apply_transition(
    session: Session,
    company: Company,
    new_state: str,
    *,
    org_id: uuid.UUID,
    reason: str,
    today: date,
) -> TransitionOutcome:
    """记录一次生产状态迁移及其副作用；调用方负责提交。"""
    if company.lifecycle_state == new_state:
        return TransitionOutcome()

    pending = _Pending()
    pending.actions.append(
        LifecycleAction(
            id=uuid.uuid4(),
            org_id=org_id,
            company_id=company.id,
            from_state=company.lifecycle_state,
            to_state=new_state,
            reason=reason,
            occurred_on=today,
        )
    )
    pending.todos.append(
        TodoItem(
            id=uuid.uuid4(),
            org_id=org_id,
            company_id=company.id,
            kind="lifecycle_followup",
            title=f"{company.name} 状态由 {company.lifecycle_state} 变为 {new_state}",
            due_on=today + timedelta(days=3),
        )
    )
    if new_state in {"at_risk", "dormant"}:
        pending.notifications.append(
            Notification(
                id=uuid.uuid4(),
                org_id=org_id,
                company_id=company.id,
                channel="inapp",
                template="lifecycle_risk_alert",
                payload={"from": company.lifecycle_state, "to": new_state},
                sent_on=today,
            )
        )
    if new_state == "active":
        pending.reviews.append(
            ReviewQueueItem(
                id=uuid.uuid4(),
                org_id=org_id,
                company_id=company.id,
                reason="upgrade_to_active",
                queued_on=today,
            )
        )

    for obj in (*pending.actions, *pending.todos, *pending.notifications, *pending.reviews):
        session.add(obj)

    company.lifecycle_state = new_state
    return TransitionOutcome(
        actions=len(pending.actions),
        todos=len(pending.todos),
        notifications=len(pending.notifications),
        reviews=len(pending.reviews),
    )
