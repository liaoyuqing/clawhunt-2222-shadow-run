"""S3-MATCH 对接点：需求卡与生产匹配结果。"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, BusinessMixin


class DemandCard(BusinessMixin, Base):
    __tablename__ = "demand_card"

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    industry: Mapped[str] = mapped_column(String(40), nullable=False)
    budget_band: Mapped[str] = mapped_column(String(20), nullable=False, default="mid")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    published_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)


class MatchResult(Base):
    """生产匹配结果：需求卡当天的前 N 候选，影子只读它做对比。"""

    __tablename__ = "match_result"
    __table_args__ = (UniqueConstraint("demand_card_id", "rank", name="uq_match_result_card_rank"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    demand_card_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("demand_card.id"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    weights_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    match_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
