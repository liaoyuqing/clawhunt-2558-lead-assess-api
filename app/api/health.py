"""Operational health endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import text

from app import __version__
from app.scorecard import SCORECARD_VERSION

router = APIRouter(tags=["ops"])


@router.get("/healthz")
def healthz(request: Request) -> dict:
    engine = request.app.state.engine
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    return {
        "status": "ok" if database == "ok" else "degraded",
        "service": "sai-lead-assessment",
        "version": __version__,
        "database": database,
        "scorecard_version": SCORECARD_VERSION,
    }
