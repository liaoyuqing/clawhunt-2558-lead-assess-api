"""Daily automatic-trigger quota: timezone boundary, consumption and reset."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.models import AutoTriggerCounter
from app.services import quota as quota_service
from tests.helpers import ORG_A, ORG_B


def test_stat_date_follows_quota_timezone():
    moment = datetime(2026, 1, 1, 15, 59, 59, tzinfo=timezone.utc)
    assert quota_service.stat_date_for(moment, "Asia/Shanghai").isoformat() == "2026-01-01"
    edge = datetime(2026, 1, 1, 16, 0, 0, tzinfo=timezone.utc)
    assert quota_service.stat_date_for(edge, "Asia/Shanghai").isoformat() == "2026-01-02"
    assert quota_service.stat_date_for(edge, "UTC").isoformat() == "2026-01-01"


def test_snapshot_initial_state(app_factory):
    application = app_factory(daily_limit=3)
    with application.state.session_factory() as session:
        snapshot = quota_service.snapshot(session, ORG_A, application.state.settings)
        assert snapshot.limit == 3
        assert snapshot.used == 0
        assert snapshot.remaining == 3
        assert snapshot.auto_allowed is True
        assert snapshot.manual_allowed is True
        assert snapshot.hint == "今日自动触发已用 0/3 次，剩余 3 次。"


def test_try_consume_stops_at_limit(app_factory):
    application = app_factory(daily_limit=2)
    settings = application.state.settings
    with application.state.session_factory() as session:
        first, first_snapshot = quota_service.try_consume(session, ORG_A, settings)
        second, second_snapshot = quota_service.try_consume(session, ORG_A, settings)
        third, third_snapshot = quota_service.try_consume(session, ORG_A, settings)
        session.commit()
    assert first is True and first_snapshot.used == 1
    assert second is True and second_snapshot.used == 2
    assert third is False
    assert third_snapshot.used == 2
    assert third_snapshot.auto_allowed is False
    assert third_snapshot.manual_allowed is True
    assert "手动触发" in third_snapshot.hint


def test_consumption_is_per_org(app_factory):
    application = app_factory(daily_limit=1)
    settings = application.state.settings
    with application.state.session_factory() as session:
        assert quota_service.try_consume(session, ORG_A, settings)[0] is True
        assert quota_service.try_consume(session, ORG_A, settings)[0] is False
        allowed, snapshot = quota_service.try_consume(session, ORG_B, settings)
        session.commit()
    assert allowed is True
    assert snapshot.used == 1


def test_new_day_resets_usage(app_factory):
    application = app_factory(daily_limit=5)
    settings = application.state.settings
    now = datetime.now(tz=timezone.utc)
    today = quota_service.stat_date_for(now, settings.quota_timezone)
    with application.state.session_factory() as session:
        session.add(
            AutoTriggerCounter(
                org_id=ORG_A,
                stat_date=today - timedelta(days=1),
                used=5,
            )
        )
        session.commit()
        snapshot = quota_service.snapshot(session, ORG_A, settings, now)
    assert snapshot.used == 0
    assert snapshot.remaining == 5


def test_snapshot_reports_exhausted_counter(app_factory):
    application = app_factory(daily_limit=2)
    settings = application.state.settings
    now = datetime.now(tz=timezone.utc)
    day = quota_service.stat_date_for(now, settings.quota_timezone)
    with application.state.session_factory() as session:
        session.add(AutoTriggerCounter(org_id=ORG_A, stat_date=day, used=2))
        session.commit()
        snapshot = quota_service.snapshot(session, ORG_A, settings, now)
    assert snapshot.used == 2
    assert snapshot.auto_allowed is False
