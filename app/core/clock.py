"""可注入时钟。生产使用系统时间，测试使用冻结时钟。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone


class Clock:
    def today(self) -> date:
        return datetime.now(timezone.utc).date()

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


@dataclass
class FrozenClock(Clock):
    """冻在某一天的时钟；advance() 用于模拟 14 天影子窗口。"""

    current: date
    _frozen_at: datetime = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._frozen_at = datetime.combine(self.current, time(9, 0), tzinfo=timezone.utc)

    def today(self) -> date:
        return self.current

    def now(self) -> datetime:
        return datetime.combine(self.current, time(9, 0), tzinfo=timezone.utc)

    def advance(self, days: int = 1) -> date:
        self.current = self.current + timedelta(days=days)
        return self.current

    def set(self, value: date) -> None:
        self.current = value
