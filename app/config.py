"""Runtime configuration, read only from environment variables."""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_DAILY_LIMIT = 300
DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_DATABASE_URL = "sqlite:///./sai_dev.db"


class ConfigError(RuntimeError):
    """Raised when a required environment variable is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    event_signing_secret: str
    daily_limit: int = DEFAULT_DAILY_LIMIT
    quota_timezone: str = DEFAULT_TIMEZONE
    bd_supervisor_id: uuid.UUID | None = None
    environment: str = "dev"


def parse_daily_limit(raw: str | None) -> int:
    """Parse SAI_ASSESS_DAILY_LIMIT; invalid values fall back to 300."""
    if raw is None or raw.strip() == "":
        return DEFAULT_DAILY_LIMIT
    try:
        value = int(raw.strip())
    except ValueError:
        return DEFAULT_DAILY_LIMIT
    if value < 1 or value > 100000:
        return DEFAULT_DAILY_LIMIT
    return value


def parse_timezone(raw: str | None) -> str:
    if raw is None or raw.strip() == "":
        return DEFAULT_TIMEZONE
    name = raw.strip()
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_TIMEZONE
    return name


def parse_optional_uuid(raw: str | None, variable: str) -> uuid.UUID | None:
    if raw is None or raw.strip() == "":
        return None
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{variable} 必须是合法的 UUID") from exc


def load_settings() -> Settings:
    secret = os.getenv("CRM_EVENT_SIGNING_SECRET", "").strip()
    if not secret:
        raise ConfigError(
            "缺少环境变量 CRM_EVENT_SIGNING_SECRET：CRM 事件订阅必须校验签名"
        )
    return Settings(
        database_url=os.getenv("SAI_DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL,
        event_signing_secret=secret,
        daily_limit=parse_daily_limit(os.getenv("SAI_ASSESS_DAILY_LIMIT")),
        quota_timezone=parse_timezone(os.getenv("SAI_QUOTA_TIMEZONE")),
        bd_supervisor_id=parse_optional_uuid(
            os.getenv("SAI_BD_SUPERVISOR_ID"), "SAI_BD_SUPERVISOR_ID"
        ),
        environment=os.getenv("SAI_ENV", "dev").strip() or "dev",
    )
