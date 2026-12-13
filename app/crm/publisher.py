"""Signed HTTP delivery of CRM events into the SAI subscription endpoint.

The local stub delivers through an in-process ASGI transport, so the tests
exercise the real HTTP route, signature check and status codes. Replacing the
transport with an external CRM webhook caller needs no change in the service.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import httpx
from fastapi import FastAPI

from app.config import Settings
from app.crm.events import sign_body

SUBSCRIPTION_PATH = "/api/sai/events/crm"


@dataclass(frozen=True)
class EventDelivery:
    status_code: int
    result: str
    detail: str | None = None


class CrmEventPublisher:
    def __init__(self, app: FastAPI, settings: Settings) -> None:
        self._app = app
        self._secret = settings.event_signing_secret

    async def publish(self, event: dict) -> EventDelivery:
        body = json.dumps(
            event, ensure_ascii=False, separators=(",", ":"), default=str
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-CRM-Signature": sign_body(self._secret, body),
            "X-CRM-Event-Id": str(event.get("event_id", "")),
        }
        transport = httpx.ASGITransport(app=self._app)
        try:
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://crm-event-bus",
                timeout=20.0,
            ) as client:
                response = await client.post(
                    SUBSCRIPTION_PATH, content=body, headers=headers
                )
        except Exception as exc:
            return EventDelivery(
                status_code=0,
                result="delivery_error",
                detail=str(exc)[:200],
            )

        payload: dict = {}
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                payload = parsed
        except ValueError:
            payload = {}
        result = str(payload.get("result") or f"http_{response.status_code}")
        raw_detail = payload.get("detail")
        detail = str(raw_detail)[:200] if raw_detail is not None else None
        if response.status_code >= 400:
            error = payload.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or "")[:200]
            else:
                detail = response.text[:200]
        return EventDelivery(
            status_code=response.status_code,
            result=result,
            detail=detail,
        )
