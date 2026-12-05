"""内部运维接口：健康检查与手动触发影子运行（只入队 + 本进程消费）。"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

router = APIRouter()


class ShadowRunRequest(BaseModel):
    run_date: str | None = None


@router.get("/healthz")
def healthz(request: Request) -> dict:
    settings = request.app.state.settings
    return {"status": "ok", "shadow_days": settings.shadow_days, "shadow_dispatch": settings.shadow_dispatch}


@router.post("/internal/shadow/run")
def trigger_shadow_run(
    request: Request,
    payload: ShadowRunRequest | None = None,
    x_internal_token: str | None = Header(default=None),
) -> dict:
    settings = request.app.state.settings
    if not settings.internal_api_token:
        raise HTTPException(status_code=503, detail="INTERNAL_API_TOKEN 未配置，内部接口不可用")
    if not x_internal_token or not hmac.compare_digest(x_internal_token, settings.internal_api_token):
        raise HTTPException(status_code=401, detail="内部令牌无效")

    from datetime import date as date_cls

    clock = request.app.state.clock
    run_date = clock.today()
    if payload and payload.run_date:
        run_date = date_cls.fromisoformat(payload.run_date)
    queue = request.app.state.queue
    enqueued = queue.enqueue(run_date)
    results = queue.run_pending(run_date=run_date, timeout_seconds=settings.shadow_timeout_seconds) if enqueued else []
    return {
        "run_date": run_date.isoformat(),
        "enqueued": enqueued,
        "results": [
            {"job_id": str(item.job_id), "status": item.status, "rows_written": item.rows_written, "error": item.error}
            for item in results
        ],
    }
