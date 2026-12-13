"""Initial SAI lead assessment schema."""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    ]


def upgrade() -> None:
    op.create_table(
        "crm_leads",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("industry", sa.String(length=60), nullable=False),
        sa.Column("region", sa.String(length=60), nullable=False),
        sa.Column("employee_count", sa.Integer(), nullable=False),
        sa.Column("annual_revenue_cents", sa.BigInteger(), nullable=False),
        sa.Column("intent_level", sa.String(length=16), nullable=False),
        sa.Column("source_channel", sa.String(length=32), nullable=False),
        sa.Column("contact_title", sa.String(length=40), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("enrichment", sa.JSON(), nullable=True),
        sa.Column("ai_grade", sa.String(length=8), nullable=True),
        sa.Column("ai_score", sa.Integer(), nullable=True),
        sa.Column("ai_assessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_ref", sa.String(length=64), nullable=True),
        *_audit_columns(),
    )
    op.create_index("ix_crm_leads_org_id", "crm_leads", ["org_id"])

    op.create_table(
        "sai_assessment_tasks",
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("trigger_type", sa.String(length=32), nullable=False),
        sa.Column("trigger_ref", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("scorecard_version", sa.String(length=32), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_audit_columns(),
        sa.ForeignKeyConstraint(["lead_id"], ["crm_leads.id"]),
    )
    op.create_index("ix_sai_assessment_tasks_org_id", "sai_assessment_tasks", ["org_id"])
    op.create_index("ix_sai_assessment_tasks_lead_id", "sai_assessment_tasks", ["lead_id"])

    op.create_table(
        "sai_assessment_versions",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("grade", sa.String(length=4), nullable=False),
        sa.Column("scorecard_version", sa.String(length=32), nullable=False),
        sa.Column("dimensions", sa.JSON(), nullable=False),
        sa.Column("gateway", sa.JSON(), nullable=False),
        sa.Column("base_version_id", sa.Uuid(), nullable=True),
        sa.Column("edit_reason", sa.String(length=100), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        *_audit_columns(),
        sa.ForeignKeyConstraint(["lead_id"], ["crm_leads.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["sai_assessment_tasks.id"]),
        sa.UniqueConstraint("lead_id", "version_no", name="uq_sai_version_lead_no"),
    )
    op.create_index("ix_sai_assessment_versions_org_id", "sai_assessment_versions", ["org_id"])
    op.create_index("ix_sai_assessment_versions_lead_id", "sai_assessment_versions", ["lead_id"])
    op.create_index("ix_sai_assessment_versions_task_id", "sai_assessment_versions", ["task_id"])

    op.create_table(
        "sai_review_queue",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_role", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("confirm_reason", sa.String(length=100), nullable=True),
        *_audit_columns(),
        sa.ForeignKeyConstraint(["lead_id"], ["crm_leads.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["sai_assessment_tasks.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["sai_assessment_versions.id"]),
    )
    op.create_index("ix_sai_review_queue_org_id", "sai_review_queue", ["org_id"])
    op.create_index("ix_sai_review_queue_lead_id", "sai_review_queue", ["lead_id"])
    op.create_index("ix_sai_review_queue_task_id", "sai_review_queue", ["task_id"])

    op.create_table(
        "sai_writeback_log",
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("target", sa.String(length=40), nullable=False),
        sa.Column("field", sa.String(length=32), nullable=False),
        sa.Column("old_value", sa.String(length=64), nullable=True),
        sa.Column("new_value", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=True),
        *_audit_columns(),
        sa.ForeignKeyConstraint(["lead_id"], ["crm_leads.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["sai_assessment_tasks.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["sai_assessment_versions.id"]),
    )
    op.create_index("ix_sai_writeback_log_org_id", "sai_writeback_log", ["org_id"])
    op.create_index("ix_sai_writeback_log_lead_id", "sai_writeback_log", ["lead_id"])
    op.create_index("ix_sai_writeback_log_batch_id", "sai_writeback_log", ["batch_id"])

    op.create_table(
        "sai_auto_trigger_counters",
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False),
        *_audit_columns(),
        sa.UniqueConstraint("org_id", "stat_date", name="uq_sai_counter_org_day"),
    )
    op.create_index("ix_sai_auto_trigger_counters_org_id", "sai_auto_trigger_counters", ["org_id"])

    op.create_table(
        "sai_event_inbox",
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("event_version", sa.Integer(), nullable=False),
        sa.Column("producer", sa.String(length=32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        *_audit_columns(),
    )
    op.create_index("ix_sai_event_inbox_org_id", "sai_event_inbox", ["org_id"])
    op.create_index("ix_sai_event_inbox_event_id", "sai_event_inbox", ["event_id"], unique=True)


def downgrade() -> None:
    op.drop_table("sai_event_inbox")
    op.drop_table("sai_auto_trigger_counters")
    op.drop_table("sai_writeback_log")
    op.drop_table("sai_review_queue")
    op.drop_table("sai_assessment_versions")
    op.drop_table("sai_assessment_tasks")
    op.drop_table("crm_leads")
