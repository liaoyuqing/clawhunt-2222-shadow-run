"""生成演示数据（PostgreSQL 16）：python scripts/seed_demo.py --schema demo --date 2026-01-05

连接串从 DATABASE_URL 读取；演示数据全部虚构，仅供本地演示与证据采集。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.config import database_url_from_env
from app.db.base import Base
from app.db.session import build_engine, build_session_factory
from tests.factories import seed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成演示数据")
    parser.add_argument("--schema", default="demo", help="演示数据落库的 schema 名")
    parser.add_argument("--date", default="2026-01-05", help="影子窗口起始日 YYYY-MM-DD")
    args = parser.parse_args(argv)
    engine = build_engine(database_url_from_env(), schema=args.schema)
    with engine.begin() as connection:
        connection.execute(text('CREATE SCHEMA IF NOT EXISTS "' + args.schema + '"'))
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    with factory() as session:
        seed(session, date.fromisoformat(args.date), with_shadow=True)
    print(f"seeded schema={args.schema} start={args.date}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
