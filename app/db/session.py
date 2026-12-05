"""引擎与会话工厂：只支持 PostgreSQL 16（连接串校验见 app/core/config.py）。"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import validate_database_url


def build_engine(database_url: str, *, echo: bool = False, schema: str | None = None) -> Engine:
    """建立 PostgreSQL 引擎；非 PostgreSQL 连接串会在此处直接报错。

    schema 非空时把 calib.* 映射到该 schema，并把 search_path 指向它，
    用于同一 PostgreSQL 实例内多 schema 隔离（测试与多租户部署共用同一条路径）。
    """
    kwargs: dict = {"echo": echo, "future": True, "pool_pre_ping": True, "pool_recycle": 1800}
    if schema:
        kwargs["connect_args"] = {"options": f"-csearch_path={schema},public"}
    engine = create_engine(validate_database_url(database_url), **kwargs)
    if schema:
        engine = engine.execution_options(schema_translate_map={"calib": schema})
    return engine


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
