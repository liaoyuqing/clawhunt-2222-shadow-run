"""S2-CRM 对接点：企业主数据与健康分字段（本工单只读消费 + 生产侧写入）。"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, BusinessMixin


class Company(BusinessMixin, Base):
    """会员企业。四个分项分（0-100）是健康分的输入，由 CRM 行为数据计算。"""

    __tablename__ = "company"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    industry: Mapped[str] = mapped_column(String(40), nullable=False)
    member_tier: Mapped[str] = mapped_column(String(20), nullable=False, default="standard")
    activity_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    engagement_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    commercial_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    renewal_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    health_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    lifecycle_state: Mapped[str] = mapped_column(String(20), nullable=False, default="watch")
    health_scored_on: Mapped[date | None] = mapped_column(Date, nullable=True)
