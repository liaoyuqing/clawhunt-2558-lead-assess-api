"""FastAPI dependencies: database sessions, org and actor identity."""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError

ALLOWED_ROLES = ("sales", "bd_supervisor", "admin")


@dataclass(frozen=True)
class Actor:
    """Caller identity resolved from the IAM stub headers."""

    actor_id: uuid.UUID
    role: str
    org_id: uuid.UUID
    site_id: uuid.UUID | None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.rollback()
        session.close()


def _header_uuid(request: Request, name: str, missing_code: str) -> uuid.UUID:
    raw = request.headers.get(name, "").strip()
    if not raw:
        raise ApiError(401, missing_code, f"缺少请求头 {name}")
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise ApiError(400, "invalid_header", f"请求头 {name} 不是合法 UUID") from exc


def get_org_id(request: Request) -> uuid.UUID:
    return _header_uuid(request, "X-Org-Id", "org_header_required")


def get_actor(
    request: Request, org_id: uuid.UUID = Depends(get_org_id)
) -> Actor:
    actor_id = _header_uuid(request, "X-Actor-Id", "actor_header_required")
    role = (request.headers.get("X-Actor-Role", "sales").strip() or "sales")
    if role not in ALLOWED_ROLES:
        raise ApiError(
            400,
            "invalid_role",
            f"X-Actor-Role 只支持 {', '.join(ALLOWED_ROLES)}",
        )
    site_raw = request.headers.get("X-Site-Id", "").strip()
    site_id: uuid.UUID | None = None
    if site_raw:
        try:
            site_id = uuid.UUID(site_raw)
        except ValueError as exc:
            raise ApiError(400, "invalid_header", "请求头 X-Site-Id 不是合法 UUID") from exc
    return Actor(actor_id=actor_id, role=role, org_id=org_id, site_id=site_id)
