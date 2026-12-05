"""打印演示库行数：python scripts/demo_counts.py --db demo.db"""

from __future__ import annotations

import argparse
import sqlite3


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    conn = sqlite3.connect(args.db)
    for table in ("company", "todo_item", "notification", "match_result", "shadow_health_score", "shadow_match_result", "shadow_daily_diff", "shadow_job"):
        print(f"{table}\t{conn.execute(f'select count(*) from {table}').fetchone()[0]}")
    for row in conn.execute("select kind, status, days_completed, stop_reason from calibration_run"):
        print("calibration_run\t" + "/".join(str(value) for value in row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
