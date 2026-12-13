"""Environment parsing and configuration guards."""
from __future__ import annotations

import uuid

import pytest

from app.config import (
    DEFAULT_DAILY_LIMIT,
    DEFAULT_TIMEZONE,
    ConfigError,
    load_settings,
    parse_daily_limit,
    parse_optional_uuid,
    parse_timezone,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, DEFAULT_DAILY_LIMIT),
        ("", DEFAULT_DAILY_LIMIT),
        ("abc", DEFAULT_DAILY_LIMIT),
        ("0", DEFAULT_DAILY_LIMIT),
        ("-3", DEFAULT_DAILY_LIMIT),
        ("100001", DEFAULT_DAILY_LIMIT),
        ("12", 12),
        (" 300 ", 300),
    ],
)
def test_parse_daily_limit(raw, expected):
    assert parse_daily_limit(raw) == expected


def test_parse_timezone_falls_back():
    assert parse_timezone("UTC") == "UTC"
    assert parse_timezone("Mars/Olympus") == DEFAULT_TIMEZONE
    assert parse_timezone(None) == DEFAULT_TIMEZONE


def test_optional_uuid():
    assert parse_optional_uuid(None, "SAI_BD_SUPERVISOR_ID") is None
    value = uuid.uuid4()
    assert parse_optional_uuid(str(value), "SAI_BD_SUPERVISOR_ID") == value
    with pytest.raises(ConfigError):
        parse_optional_uuid("not-a-uuid", "SAI_BD_SUPERVISOR_ID")


def test_missing_signing_secret_rejected(monkeypatch):
    monkeypatch.delenv("CRM_EVENT_SIGNING_SECRET", raising=False)
    with pytest.raises(ConfigError):
        load_settings()


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("CRM_EVENT_SIGNING_SECRET", "another-secret")
    monkeypatch.setenv("SAI_ASSESS_DAILY_LIMIT", "7")
    monkeypatch.setenv("SAI_QUOTA_TIMEZONE", "UTC")
    monkeypatch.setenv("SAI_DATABASE_URL", "sqlite:///./var/custom.db")
    settings = load_settings()
    assert settings.event_signing_secret == "another-secret"
    assert settings.daily_limit == 7
    assert settings.quota_timezone == "UTC"
    assert settings.database_url == "sqlite:///./var/custom.db"
