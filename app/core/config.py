"""运行配置：全部来自环境变量，代码中不保存任何密钥或账号。

本服务只支持 PostgreSQL 16（订单统一技术约定）。DATABASE_URL 必须由环境变量注入，
缺失或不是 PostgreSQL 连接串时直接报错，绝不回落到 SQLite 等本地文件库。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

DATABASE_URL_ENV = "DATABASE_URL"
REQUIRED_DRIVER_PREFIX = "postgresql"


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


def validate_database_url(url: str) -> str:
    """只接受 PostgreSQL 连接串，其余一律拒绝（含 sqlite、mysql、空串）。"""
    candidate = (url or "").strip()
    if not candidate:
        raise ValueError(
            f"{DATABASE_URL_ENV} 为空：本服务只在 PostgreSQL 16 上运行，"
            "请导出 DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<db>"
        )
    try:
        parsed = make_url(candidate)
    except ArgumentError as exc:
        raise ValueError(f"{DATABASE_URL_ENV} 不是合法连接串：{candidate!r}（{exc}）") from exc
    if not parsed.drivername.startswith(REQUIRED_DRIVER_PREFIX):
        raise ValueError(
            f"{DATABASE_URL_ENV} 必须使用 PostgreSQL 驱动（postgresql+psycopg），"
            f"当前为 {parsed.drivername!r}；本服务不提供 SQLite 等其他后端"
        )
    return candidate


def database_url_from_env() -> str:
    """从环境变量读取连接串，缺失即抛错（没有默认值，也没有本地文件回退）。"""
    raw = os.environ.get(DATABASE_URL_ENV)
    if raw is None or raw.strip() == "":
        raise RuntimeError(
            f"未设置 {DATABASE_URL_ENV}：本服务只在 PostgreSQL 16 上运行，不提供 SQLite 回退。"
            f"请先 export {DATABASE_URL_ENV}=postgresql+psycopg://<user>:<password>@<host>:5432/<db>"
        )
    return validate_database_url(raw)


@dataclass(frozen=True)
class Settings:
    """进程级配置。所有值均可由环境变量覆盖，见 .env.example。"""

    database_url: str
    # 仅用于「同一库内多 schema 隔离」的部署/测试形态：把 calib.* 映射到指定 schema，
    # 并把 search_path 指向它；生产单库单 schema 时保持 None 即可。
    db_schema: str | None = None
    shadow_days: int = 14
    shadow_timeout_seconds: int = 1800
    shadow_match_top_n: int = 10
    shadow_dispatch: str = "inline"
    shadow_poll_interval_seconds: int = 300
    internal_api_token: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "database_url", validate_database_url(self.database_url))
        if self.db_schema is not None:
            cleaned = self.db_schema.strip()
            if not cleaned or not all(part.isidentifier() for part in cleaned.split(".")):
                raise ValueError(f"db_schema 必须是合法 schema 名，当前为 {self.db_schema!r}")
            object.__setattr__(self, "db_schema", cleaned)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=database_url_from_env(),
            shadow_days=_env_int("SHADOW_RUN_DAYS", 14, minimum=1),
            shadow_timeout_seconds=_env_int("SHADOW_RUN_TIMEOUT_SECONDS", 1800, minimum=1),
            shadow_match_top_n=_env_int("SHADOW_MATCH_TOP_N", 10, minimum=1),
            shadow_dispatch=os.environ.get("SHADOW_DISPATCH", "inline").strip().lower(),
            shadow_poll_interval_seconds=_env_int("SHADOW_POLL_INTERVAL_SECONDS", 300, minimum=1),
            internal_api_token=os.environ.get("INTERNAL_API_TOKEN") or None,
            db_schema=os.environ.get("DB_SCHEMA") or None,
        )

    @property
    def dispatch_inline(self) -> bool:
        """inline：生产任务提交后由本进程消费队列；queue：由独立 worker 进程消费。"""
        return self.shadow_dispatch == "inline"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
