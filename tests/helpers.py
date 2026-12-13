"""Shared constants and request helpers for the API tests."""
from __future__ import annotations

import json
import uuid

from app.crm.events import sign_body

ORG_A = uuid.UUID("0f0e7d4a-1c2b-4a5e-9f10-1a2b3c4d5e60")
ORG_B = uuid.UUID("0f0e7d4a-1c2b-4a5e-9f10-1a2b3c4d5e61")
SALES_A = uuid.UUID("0f0e7d4a-1c2b-4a5e-9f10-1a2b3c4d5e62")
SALES_B = uuid.UUID("0f0e7d4a-1c2b-4a5e-9f10-1a2b3c4d5e63")
SITE_A = uuid.UUID("0f0e7d4a-1c2b-4a5e-9f10-1a2b3c4d5e64")


def headers(
    org_id: uuid.UUID = ORG_A,
    actor_id: uuid.UUID = SALES_A,
    role: str = "sales",
    site_id: uuid.UUID | None = None,
) -> dict:
    result = {
        "X-Org-Id": str(org_id),
        "X-Actor-Id": str(actor_id),
        "X-Actor-Role": role,
    }
    if site_id is not None:
        result["X-Site-Id"] = str(site_id)
    return result


def lead_payload(owner_id: uuid.UUID | None = SALES_A, **overrides) -> dict:
    body = {
        "name": "星澜智造科技有限公司",
        "industry": "智能制造",
        "region": "华东",
        "employee_count": 420,
        "annual_revenue_cents": 5_200_000_000,
        "intent_level": "high",
        "source_channel": "industry_expo",
        "contact_title": "副总经理",
        "owner_id": str(owner_id) if owner_id else None,
        "external_ref": "CRM-DEMO-0001",
    }
    body.update(overrides)
    return body


def create_lead(client, request_headers: dict | None = None, **overrides) -> dict:
    response = client.post(
        "/api/crm/leads",
        json=lead_payload(**overrides),
        headers=request_headers or headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def assess(client, lead_id: str, request_headers: dict | None = None) -> dict:
    response = client.post(
        f"/api/sai/leads/{lead_id}/assess",
        headers=request_headers or headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def get_assessment(client, lead_id: str, request_headers: dict | None = None) -> dict:
    response = client.get(
        f"/api/sai/leads/{lead_id}/assessment",
        headers=request_headers or headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm(
    client,
    lead_id: str,
    task_id: str,
    reason: str,
    dimensions: list | None = None,
    request_headers: dict | None = None,
) -> dict:
    response = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm",
        json={"reason": reason, "dimensions": dimensions or []},
        headers=request_headers or headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def post_signed_event(client, secret: str, envelope: dict, signature: str | None = None):
    body = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
    headers_out = {"Content-Type": "application/json"}
    if signature is None:
        signature = sign_body(secret, body)
    if signature != "":
        headers_out["X-CRM-Signature"] = signature
    return client.post("/api/sai/events/crm", content=body, headers=headers_out)
