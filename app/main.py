"""FastAPI application factory for the SAI lead assessment service."""
from __future__ import annotations

from fastapi import FastAPI

from app import __version__
from app.api import crm_stub, health, sai
from app.config import Settings, load_settings
from app.crm.publisher import CrmEventPublisher
from app.db import build_engine, build_session_factory
from app.errors import install_error_handlers

DESCRIPTION = (
    "线索初判服务：手动触发、CRM 事件自动触发、企业信息补全采纳后复算、"
    "程序评分与分档、L1 复核队列、业务员改档与 CRM 写回。"
)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or load_settings()
    application = FastAPI(
        title="SAI 线索初判服务",
        description=DESCRIPTION,
        version=__version__,
    )
    engine = build_engine(resolved.database_url)
    application.state.settings = resolved
    application.state.engine = engine
    application.state.session_factory = build_session_factory(engine)
    application.state.event_publisher = CrmEventPublisher(application, resolved)
    install_error_handlers(application)
    application.include_router(health.router)
    application.include_router(sai.router)
    application.include_router(crm_stub.router)
    return application


app = create_app()
