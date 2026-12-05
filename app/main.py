"""FastAPI 应用入口（内部运维面）。生产业务 API 由其他工单提供。"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import router
from app.core.clock import Clock
from app.core.config import Settings, get_settings
from app.db.session import build_engine, build_session_factory
from app.services.shadow_queue import ShadowQueue


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = build_engine(settings.database_url, schema=settings.db_schema)
    factory = build_session_factory(engine)
    clock = Clock()
    application = FastAPI(title="会员空间平台 · 权重影子运行", version="1.0.0")
    application.state.settings = settings
    application.state.engine = engine
    application.state.session_factory = factory
    application.state.clock = clock
    application.state.queue = ShadowQueue(factory, clock=clock, settings=settings)
    application.include_router(router)
    return application


app = create_app()
