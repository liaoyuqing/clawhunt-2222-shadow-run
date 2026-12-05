"""打印演示 schema 的各表行数：python scripts/demo_counts.py --schema demo"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.config import database_url_from_env
from app.db.session import build_engine

TABLES = (
    "company",
    "todo_item",
    "notification",
    "match_result",
    "scoring_version",
    "calibration_run",
    "shadow_health_score",
    "shadow_match_result",
    "shadow_daily_diff",
    "shadow_job",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", default="demo")
    args = parser.parse_args()
    engine = build_engine(database_url_from_env(), schema=args.schema)
    with engine.connect() as connection:
        for table in TABLES:
            count = connection.execute(text(f'SELECT count(*) FROM "{args.schema}"."{table}"')).scalar_one()
            print(f"{table}\t{count}")
        rows = connection.execute(
            text(f'SELECT kind, status, days_completed, stop_reason FROM "{args.schema}".calibration_run ORDER BY kind')
        ).all()
    for row in rows:
        print("calibration_run\t" + "/".join(str(value) for value in row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
