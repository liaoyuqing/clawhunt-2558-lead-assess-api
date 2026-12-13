"""CRM event envelope contract v1: build, sign and verify deliveries."""
from __future__ import annotations

import hashlib
import hmac
import uuid

from app.models import CrmLead
from app.util import utcnow

EVENT_VERSION = 1
LEAD_CREATED = "lead.created"
ENRICHMENT_ACCEPTED = "company.enrichment.accepted"


def sign_body(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_signature(secret: str, body: bytes, provided: str | None) -> bool:
    if not provided:
        return False
    expected = sign_body(secret, body)
    return hmac.compare_digest(expected, provided.strip())


def build_lead_created_event(lead: CrmLead) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": LEAD_CREATED,
        "event_version": EVENT_VERSION,
        "occurred_at": utcnow().isoformat(),
        "org_id": str(lead.org_id),
        "site_id": str(lead.site_id) if lead.site_id else None,
        "producer": "crm",
        "payload": {
            "lead_id": str(lead.id),
            "owner_id": str(lead.owner_id) if lead.owner_id else None,
            "company": {
                "name": lead.name,
                "industry": lead.industry,
                "region": lead.region,
                "employee_count": lead.employee_count,
                "annual_revenue_cents": lead.annual_revenue_cents,
            },
        },
    }


def build_enrichment_accepted_event(
    lead: CrmLead, accepted_by: uuid.UUID | None
) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": ENRICHMENT_ACCEPTED,
        "event_version": EVENT_VERSION,
        "occurred_at": utcnow().isoformat(),
        "org_id": str(lead.org_id),
        "site_id": str(lead.site_id) if lead.site_id else None,
        "producer": "crm",
        "payload": {
            "lead_id": str(lead.id),
            "accepted_by": str(accepted_by) if accepted_by else None,
            "enrichment": dict(lead.enrichment or {}),
        },
    }
