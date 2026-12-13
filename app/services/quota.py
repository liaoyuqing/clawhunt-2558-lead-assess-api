"""Per-org daily limit for automatic assessment triggers."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AutoTriggerCounter
from app.util import utcnow

AVAILABLE_HINT = "今日自动触发已用 {used}/{limit} 次，剩余 {remaining} 次。"
MANUAL_ONLY_HINT = (
    "今日自动触发已用 {used}/{limit} 次，自动初判已停用；"
    "请在线索详情页点击「立即评估」手动触发。"
)


@dataclass(frozen=True)
class QuotaSnapshot:
    limit: int
    used: int
    remaining: int
    auto_allowed: bool
    manual_allowed: bool
    stat_date: date
    hint: str


def stat_date_for(moment: datetime, timezone_name: str) -> date:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ZoneInfo(timezone_name)).date()


def snapshot(
    session: Session,
    org_id: uuid.UUID,
    settings: Settings,
    now: datetime | None = None,
) -> QuotaSnapshot:
    moment = now or utcnow()
    day = stat_date_for(moment, settings.quota_timezone)
    used = session.scalar(
        select(AutoTriggerCounter.used).where(
            AutoTriggerCounter.org_id == org_id,
            AutoTriggerCounter.stat_date == day,
            AutoTriggerCounter.deleted_at.is_(None),
        )
    )
    used = int(used or 0)
    limit = settings.daily_limit
    remaining = max(limit - used, 0)
    auto_allowed = used < limit
    hint = (
        AVAILABLE_HINT.format(used=used, limit=limit, remaining=remaining)
        if auto_allowed
        else MANUAL_ONLY_HINT.format(used=used, limit=limit)
    )
    return QuotaSnapshot(
        limit=limit,
        used=used,
        remaining=remaining,
        auto_allowed=auto_allowed,
        manual_allowed=True,
        stat_date=day,
        hint=hint,
    )


def _ensure_counter_row(session: Session, org_id: uuid.UUID, day: date) -> None:
    existing = session.scalar(
        select(AutoTriggerCounter.id).where(
            AutoTriggerCounter.org_id == org_id,
            AutoTriggerCounter.stat_date == day,
        )
    )
    if existing is not None:
        return
    try:
        with session.begin_nested():
            session.add(AutoTriggerCounter(org_id=org_id, stat_date=day, used=0))
            session.flush()
    except IntegrityError:
        # Another request created the row first; the conditional update below
        # is still the single source of truth for quota consumption.
        return


def try_consume(
    session: Session,
    org_id: uuid.UUID,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[bool, QuotaSnapshot]:
    """Atomically consume one automatic trigger slot.

    The conditional UPDATE only matches while used < limit, so concurrent
    deliveries cannot exceed the daily limit.
    """
    moment = now or utcnow()
    day = stat_date_for(moment, settings.quota_timezone)
    _ensure_counter_row(session, org_id, day)
    result = session.execute(
        update(AutoTriggerCounter)
        .where(
            AutoTriggerCounter.org_id == org_id,
            AutoTriggerCounter.stat_date == day,
            AutoTriggerCounter.deleted_at.is_(None),
            AutoTriggerCounter.used < settings.daily_limit,
        )
        .values(used=AutoTriggerCounter.used + 1, updated_at=moment)
        .execution_options(synchronize_session=False)
    )
    allowed = result.rowcount == 1
    session.flush()
    return allowed, snapshot(session, org_id, settings, moment)
