"""Shared helpers for identifiers and timestamps."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime | None) -> str | None:
    """Serialize a timestamp as UTC ISO-8601 with a trailing Z."""
    if value is None:
        return None
    moment = ensure_utc(value)
    assert moment is not None
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
