"""独立影子 worker：消费 calib.shadow_job，可选常驻轮询。

用法：
  python -m app.jobs.shadow_worker --date 2026-01-01   # 当天入队并消费一轮
  python -m app.jobs.shadow_worker --loop               # 常驻消费（默认每 300 秒一轮）
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict
from datetime import date

from app.core.clock import Clock
from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.services.shadow_queue import ShadowQueue

logger = logging.getLogger(__name__)


def _build(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="影子运行独立 worker")
    parser.add_argument("--date", help="只处理指定日期 YYYY-MM-DD")
    parser.add_argument("--loop", action="store_true", help="常驻轮询")
    parser.add_argument("--poll", type=int, default=None, help="轮询间隔秒数")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _build(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    clock = Clock()
    engine = build_engine(settings.database_url, schema=settings.db_schema)
    factory = build_session_factory(engine)
    queue = ShadowQueue(factory, clock=clock, settings=settings)
    poll = args.poll or settings.shadow_poll_interval_seconds

    if args.date:
        run_date = date.fromisoformat(args.date)
        enqueued = queue.enqueue(run_date)
        results = queue.run_pending(run_date=run_date, timeout_seconds=settings.shadow_timeout_seconds)
        print(json.dumps({"enqueued": enqueued, "results": [asdict(item) for item in results]}, ensure_ascii=False, default=str))
        return 0

    if not args.loop:
        results = queue.run_pending(timeout_seconds=settings.shadow_timeout_seconds)
        print(json.dumps({"results": [asdict(item) for item in results]}, ensure_ascii=False, default=str))
        return 0

    while True:  # pragma: no cover - 常驻进程
        results = queue.run_pending(timeout_seconds=settings.shadow_timeout_seconds)
        for item in results:
            logger.info("影子作业 %s -> %s rows=%s", item.job_id, item.status, item.rows_written)
        time.sleep(poll)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
