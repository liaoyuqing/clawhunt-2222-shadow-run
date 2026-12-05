"""生成演示数据库：python scripts/seed_demo.py --db demo.db --date 2026-01-05

仅用于本地演示与证据采集，数据全部虚构。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.base import Base
from app.db.session import build_engine, build_session_factory
from tests.factories import seed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成演示数据")
    parser.add_argument("--db", required=True, help="SQLite 文件路径")
    parser.add_argument("--date", default="2026-01-05", help="影子窗口起始日 YYYY-MM-DD")
    args = parser.parse_args(argv)
    engine = build_engine(f"sqlite+pysqlite:///{args.db}")
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    with factory() as session:
        seed(session, date.fromisoformat(args.date), with_shadow=True)
    print(f"seeded {args.db} start={args.date}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
