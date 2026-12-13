"""CRM stub data access."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CrmLead


def get_lead(session: Session, org_id: uuid.UUID, lead_id: uuid.UUID) -> CrmLead | None:
    return session.scalar(
        select(CrmLead).where(
            CrmLead.id == lead_id,
            CrmLead.org_id == org_id,
            CrmLead.deleted_at.is_(None),
        )
    )
