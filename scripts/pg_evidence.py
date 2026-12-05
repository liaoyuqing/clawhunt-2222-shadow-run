"""采集 PostgreSQL 16 侧证据：版本行、迁移版本、calib schema 的表/列/索引。

用法（连接串只从环境变量读）：
    export DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<db>
    python scripts/pg_evidence.py                 # 版本 + 迁移版本 + 结构
    python scripts/pg_evidence.py --section version
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.config import database_url_from_env
from app.db.session import build_engine

SCHEMA = "calib"


def show_version(connection) -> None:
    print("## 服务端版本")
    print("version()          :", connection.execute(text("SELECT version()")).scalar_one())
    print("current_database() :", connection.execute(text("SELECT current_database()")).scalar_one())
    print("current_user       :", connection.execute(text("SELECT current_user")).scalar_one())
    print("server_version_num :", connection.execute(text("SHOW server_version_num")).scalar_one())
    print("alembic_version     :", connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none())
    print()


def show_tables(connection) -> None:
    print("## schema 与表")
    schemas = connection.execute(
        text("SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' AND nspname <> 'information_schema' ORDER BY 1")
    ).scalars().all()
    print("schemas:", ", ".join(schemas))
    tables = connection.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = :schema ORDER BY table_name"
        ),
        {"schema": SCHEMA},
    ).scalars().all()
    print(f"{SCHEMA} 表:", ", ".join(tables))
    print()


def show_columns(connection) -> None:
    print(f"## {SCHEMA} 表结构")
    rows = connection.execute(
        text(
            "SELECT table_name, column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_schema = :schema "
            "ORDER BY table_name, ordinal_position"
        ),
        {"schema": SCHEMA},
    ).all()
    current = None
    for table, column, data_type, nullable, default in rows:
        if table != current:
            print(f"\n[{SCHEMA}.{table}]")
            current = table
        default_text = f" default {default}" if default else ""
        print(f"  {column:<26} {data_type:<22} null={nullable:<3}{default_text}")
    print()


def show_indexes(connection) -> None:
    print(f"## {SCHEMA} 索引与唯一约束")
    rows = connection.execute(
        text(
            "SELECT tablename, indexname, indexdef FROM pg_indexes "
            "WHERE schemaname = :schema ORDER BY tablename, indexname"
        ),
        {"schema": SCHEMA},
    ).all()
    for table, index, definition in rows:
        print(f"  {table}.{index}: {definition}")
    print("index_total:", len(rows))
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--section", choices=("all", "version", "tables", "columns", "indexes"), default="all")
    args = parser.parse_args(argv)
    engine = build_engine(database_url_from_env())
    with engine.connect() as connection:
        if args.section in ("all", "version"):
            show_version(connection)
        if args.section in ("all", "tables"):
            show_tables(connection)
        if args.section in ("all", "columns"):
            show_columns(connection)
        if args.section in ("all", "indexes"):
            show_indexes(connection)
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
