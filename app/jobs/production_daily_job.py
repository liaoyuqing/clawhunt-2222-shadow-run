"""生产每日任务 CLI：健康分重算 + 当天匹配 + 影子作业入队。

用法：python -m app.jobs.production_daily_job [--date 2026-01-01] [--no-shadow]
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import date

from app.core.clock import Clock, FrozenClock
from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.services.production_daily import run_production_daily
from app.services.shadow_queue import ShadowScheduler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生产每日健康分与匹配任务")
    parser.add_argument("--date", help="冻结日期，格式 YYYY-MM-DD（默认使用系统日期）")
    parser.add_argument("--no-shadow", action="store_true", help="不调度影子运行")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    clock = FrozenClock(date.fromisoformat(args.date)) if args.date else Clock()
    engine = build_engine(settings.database_url, schema=settings.db_schema)
    factory = build_session_factory(engine)
    shadow = None if args.no_shadow else ShadowScheduler(factory, clock=clock, settings=settings)
    with factory() as session:
        result = run_production_daily(session, clock=clock, shadow=shadow)
    print(json.dumps(asdict(result), ensure_ascii=False, default=str, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
