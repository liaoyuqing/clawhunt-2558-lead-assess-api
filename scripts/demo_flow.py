"""In-process end-to-end demo: auto trigger, manual trigger, confirm, write-back.

Runs through the FastAPI test client so no listening socket or external
service is required. All identifiers and company data in this demo are
fictional. Run with: python scripts/demo_flow.py
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("CRM_EVENT_SIGNING_SECRET", "demo-signing-secret")

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Base

ORG_ID = uuid.UUID("1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a60")
OWNER_ID = uuid.UUID("1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a61")


def _headers() -> dict:
    return {
        "X-Org-Id": str(ORG_ID),
        "X-Actor-Id": str(OWNER_ID),
        "X-Actor-Role": "sales",
    }


def _show(title: str, payload: dict) -> None:
    print(f"\n## {title}")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> int:
    db_path = Path("var") / "demo_flow.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        event_signing_secret="demo-signing-secret",
        daily_limit=300,
        quota_timezone="Asia/Shanghai",
    )
    application = create_app(settings)
    Base.metadata.create_all(application.state.engine)

    with TestClient(application) as client:
        created = client.post(
            "/api/crm/leads",
            headers=_headers(),
            json={
                "name": "星澜智造科技有限公司",
                "industry": "智能制造",
                "region": "华东",
                "employee_count": 420,
                "annual_revenue_cents": 5_200_000_000,
                "intent_level": "high",
                "source_channel": "industry_expo",
                "contact_title": "副总经理",
                "owner_id": str(OWNER_ID),
                "external_ref": "CRM-DEMO-0001",
            },
        )
        created.raise_for_status()
        lead = created.json()["lead"]
        lead_id = lead["lead_id"]
        _show(
            "1. CRM stub created a lead and delivered lead.created",
            {
                "lead_id": lead_id,
                "event_id": created.json()["event_id"],
                "delivery": created.json()["delivery"],
                "ai_grade_before_confirm": lead["ai_grade"],
            },
        )

        auto_view = client.get(
            f"/api/sai/leads/{lead_id}/assessment", headers=_headers()
        ).json()
        auto = auto_view["assessment"]
        _show(
            "2. Automatic assessment produced by the event subscription",
            {
                "trigger_type": auto["trigger_type"],
                "scorecard_version": auto["scorecard_version"],
                "score": auto["score"],
                "grade": auto["grade"],
                "grade_label": auto["grade_label"],
                "levels": {
                    item["key"]: item["level"] for item in auto["dimensions"]
                },
                "review": auto["review"],
            },
        )

        manual = client.post(
            f"/api/sai/leads/{lead_id}/assess", headers=_headers()
        ).json()
        _show(
            "3. Manual trigger appended a new AI version",
            {
                "task_id": manual["task_id"],
                "trigger_type": manual["trigger_type"],
                "version_no": manual["assessment"]["version_no"],
                "score": manual["assessment"]["score"],
                "quota": manual["quota"],
            },
        )

        task_id = manual["assessment"]["task_id"]
        confirmed = client.post(
            f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm",
            headers=_headers(),
            json={
                "reason": "现场核实经营与涉诉情况正常，风险可控",
                "dimensions": [{"key": "risk_control", "level": "A"}],
            },
        )
        confirmed.raise_for_status()
        confirm_body = confirmed.json()
        _show(
            "4. L1 confirmation with one dimension edit",
            {
                "human_edit_version_created": confirm_body[
                    "human_edit_version_created"
                ],
                "version_no": confirm_body["assessment"]["version_no"],
                "source": confirm_body["assessment"]["source"],
                "score": confirm_body["assessment"]["score"],
                "writeback": confirm_body["writeback"],
                "review_status": confirm_body["review"]["status"],
            },
        )

        lead_after = client.get(
            f"/api/crm/leads/{lead_id}", headers=_headers()
        ).json()
        _show(
            "5. CRM lead fields after write-back",
            {
                "ai_grade": lead_after["ai_grade"],
                "ai_score": lead_after["ai_score"],
                "ai_assessed_at": lead_after["ai_assessed_at"],
            },
        )

        quota = client.get("/api/sai/assess-quota", headers=_headers()).json()
        _show("6. Daily automatic-trigger quota", quota)

    application.state.engine.dispose()
    print("\nDEMO_FLOW_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
