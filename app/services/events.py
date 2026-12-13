"""CRM event subscription handling with inbox idempotency and quota gating."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError
from app.models import CrmLead, EventInbox
from app.schemas import EventEnvelope
from app.services import quota as quota_service
from app.services.assessment import (
    TRIGGER_ENRICHMENT_ACCEPTED,
    TRIGGER_LEAD_CREATED,
    AssessmentService,
)
from app.util import utcnow

SUPPORTED_EVENT_TYPES = {
    "lead.created": TRIGGER_LEAD_CREATED,
    "company.enrichment.accepted": TRIGGER_ENRICHMENT_ACCEPTED,
}


@dataclass(frozen=True)
class EventOutcome:
    event_id: str
    result: str
    detail: str | None = None
    task_id: uuid.UUID | None = None
    duplicate: bool = False


class CrmEventService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def _finish(
        self,
        inbox: EventInbox,
        status: str,
        detail: str | None,
        result: str,
        task_id: uuid.UUID | None = None,
    ) -> EventOutcome:
        inbox.status = status
        inbox.detail = (detail or "")[:500] or None
        inbox.processed_at = utcnow()
        self.session.flush()
        return EventOutcome(
            event_id=inbox.event_id,
            result=result,
            detail=inbox.detail,
            task_id=task_id,
        )

    def _apply_enrichment(self, lead: CrmLead, payload: dict) -> None:
        enrichment = payload.get("enrichment")
        if not isinstance(enrichment, dict) or not enrichment:
            return
        merged = dict(lead.enrichment or {})
        merged.update(enrichment)
        lead.enrichment = merged
        lead.updated_at = utcnow()
        self.session.flush()

    def _lead_id(self, payload: dict) -> uuid.UUID | None:
        raw = payload.get("lead_id")
        if raw is None:
            return None
        try:
            return uuid.UUID(str(raw))
        except ValueError:
            return None

    def handle(self, envelope: EventEnvelope) -> EventOutcome:
        existing = self.session.scalar(
            select(EventInbox.id).where(EventInbox.event_id == envelope.event_id)
        )
        if existing is not None:
            return EventOutcome(
                event_id=envelope.event_id,
                result="duplicate",
                detail="同一 event_id 已处理，未重复触发",
                duplicate=True,
            )

        inbox = EventInbox(
            org_id=envelope.org_id,
            site_id=envelope.site_id,
            event_id=envelope.event_id,
            event_type=envelope.event_type,
            event_version=envelope.event_version,
            producer=envelope.producer,
            occurred_at=envelope.occurred_at,
            payload=envelope.payload,
            status="received",
        )
        try:
            with self.session.begin_nested():
                self.session.add(inbox)
                self.session.flush()
        except IntegrityError:
            return EventOutcome(
                event_id=envelope.event_id,
                result="duplicate",
                detail="同一 event_id 已处理，未重复触发",
                duplicate=True,
            )

        trigger_type = SUPPORTED_EVENT_TYPES.get(envelope.event_type)
        if trigger_type is None:
            return self._finish(
                inbox, "ignored", "unsupported_event_type", "ignored_event_type"
            )

        lead_id = self._lead_id(envelope.payload)
        if lead_id is None:
            self._finish(inbox, "failed", "payload_missing_lead_id", "invalid_payload")
            raise ApiError(
                400,
                "invalid_event_payload",
                "事件 payload 缺少合法的 lead_id",
            )

        lead = self.session.scalar(
            select(CrmLead).where(
                CrmLead.id == lead_id,
                CrmLead.org_id == envelope.org_id,
                CrmLead.deleted_at.is_(None),
            )
        )
        if lead is None:
            return self._finish(inbox, "ignored", "lead_not_found", "lead_not_found")

        if trigger_type == TRIGGER_ENRICHMENT_ACCEPTED:
            self._apply_enrichment(lead, envelope.payload)

        allowed, quota = quota_service.try_consume(
            self.session, lead.org_id, self.settings
        )
        if not allowed:
            self._finish(inbox, "throttled", "daily_limit_reached", "daily_limit_reached")
            return EventOutcome(
                event_id=envelope.event_id,
                result="daily_limit_reached",
                detail=quota.hint,
            )

        service = AssessmentService(self.session, self.settings)
        task = service.create_task(
            lead, trigger_type, envelope.event_id, inbox.created_by
        )
        try:
            service.run(task, lead)
        except ApiError as exc:
            self._finish(inbox, "failed", exc.code, "assessment_failed")
            raise
        return self._finish(
            inbox, "processed", f"task:{task.id}", "assessed", task_id=task.id
        )
