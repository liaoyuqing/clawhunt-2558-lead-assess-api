"""L1 review queue: reviewer resolution and enqueueing."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.config import Settings
from app.iam.stub import IamStub
from app.models import AssessmentTask, AssessmentVersion, CrmLead, ReviewQueueItem
from app.util import utcnow


@dataclass(frozen=True)
class ReviewAssignment:
    reviewer_id: uuid.UUID
    reviewer_role: str


def resolve_reviewer(lead: CrmLead, settings: Settings) -> ReviewAssignment:
    """Lead owner when assigned, otherwise the BD supervisor from IAM."""
    if lead.owner_id is not None:
        return ReviewAssignment(lead.owner_id, "lead_owner")
    return ReviewAssignment(IamStub(settings).bd_supervisor_id(lead.org_id), "bd_supervisor")


def enqueue(
    session: Session,
    task: AssessmentTask,
    version: AssessmentVersion,
    lead: CrmLead,
    settings: Settings,
    now: datetime | None = None,
) -> ReviewQueueItem:
    assignment = resolve_reviewer(lead, settings)
    item = ReviewQueueItem(
        org_id=lead.org_id,
        site_id=lead.site_id,
        lead_id=lead.id,
        task_id=task.id,
        version_id=version.id,
        level="L1",
        reviewer_id=assignment.reviewer_id,
        reviewer_role=assignment.reviewer_role,
        status="pending",
        queued_at=now or utcnow(),
        created_by=task.requested_by,
    )
    session.add(item)
    session.flush()
    return item
