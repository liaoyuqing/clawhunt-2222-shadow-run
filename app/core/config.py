"""运行配置：全部来自环境变量，代码中不保存任何密钥或账号。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


DEFAULT_DATABASE_URL = "sqlite+pysqlite:///./clawhunt2222.db"


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:  # pragma: no cover - 配置错误直接拒绝启动
        raise ValueError(f"{name} 必须是整数，当前值为 {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} 不能小于 {minimum}，当前值为 {value}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """进程级配置。所有值均可由环境变量覆盖，见 .env.example。"""

    database_url: str = DEFAULT_DATABASE_URL
    shadow_days: int = 14
    shadow_timeout_seconds: int = 1800
    shadow_match_top_n: int = 10
    shadow_dispatch: str = "inline"
    shadow_poll_interval_seconds: int = 300
    internal_api_token: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
            shadow_days=_env_int("SHADOW_RUN_DAYS", 14, minimum=1),
            shadow_timeout_seconds=_env_int("SHADOW_RUN_TIMEOUT_SECONDS", 1800, minimum=1),
            shadow_match_top_n=_env_int("SHADOW_MATCH_TOP_N", 10, minimum=1),
            shadow_dispatch=os.environ.get("SHADOW_DISPATCH", "inline").strip().lower(),
            shadow_poll_interval_seconds=_env_int("SHADOW_POLL_INTERVAL_SECONDS", 300, minimum=1),
            internal_api_token=os.environ.get("INTERNAL_API_TOKEN") or None,
        )

    @property
    def dispatch_inline(self) -> bool:
        """inline：生产任务提交后由本进程消费队列；queue：由独立 worker 进程消费。"""
        return self.shadow_dispatch == "inline"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
