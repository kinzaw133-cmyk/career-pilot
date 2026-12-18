"""Add email_notifications table and thread/relevance/duplicate-guard columns to recruiter_messages.

Revision ID: 0002_email_intelligence_upgrade
Revises: 0001_initial_schema
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from database.models import PKType

revision: str = "0002_email_intelligence_upgrade"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "recruiter_messages" in existing_tables:
        cols = {c["name"] for c in inspector.get_columns("recruiter_messages")}
        new_columns = [
            ("rfc_message_id", sa.Column("rfc_message_id", sa.Text(), nullable=True)),
            ("is_job_related", sa.Column("is_job_related", sa.Boolean(), nullable=False, server_default=sa.true())),
            ("relevance_reason", sa.Column("relevance_reason", sa.Text(), nullable=False, server_default="")),
            ("urgency", sa.Column("urgency", sa.Text(), nullable=False, server_default="normal")),
            ("requires_attention", sa.Column("requires_attention", sa.Boolean(), nullable=False, server_default=sa.true())),
            ("thread_summary", sa.Column("thread_summary", sa.Text(), nullable=False, server_default="")),
            ("ai_reasoning", sa.Column("ai_reasoning", sa.Text(), nullable=False, server_default="")),
            ("suggested_followup_days", sa.Column("suggested_followup_days", sa.Integer(), nullable=True)),
            ("reply_hash", sa.Column("reply_hash", sa.Text(), nullable=True)),
            ("is_routine_auto_eligible", sa.Column("is_routine_auto_eligible", sa.Boolean(), nullable=False, server_default=sa.false())),
            ("auto_sent", sa.Column("auto_sent", sa.Boolean(), nullable=False, server_default=sa.false())),
        ]
        with op.batch_alter_table("recruiter_messages") as batch_op:
            for col_name, col_def in new_columns:
                if col_name not in cols:
                    batch_op.add_column(col_def)

        existing_indexes = {idx["name"] for idx in inspector.get_indexes("recruiter_messages")}
        for idx_name, idx_cols in [
            ("ix_recruiter_messages_thread_id", ["gmail_thread_id"]),
            ("ix_recruiter_messages_urgency", ["urgency"]),
            ("ix_recruiter_messages_reply_hash", ["reply_hash"]),
            ("ix_recruiter_messages_is_job_related", ["is_job_related"]),
            ("ix_recruiter_messages_requires_attention", ["requires_attention"]),
        ]:
            if idx_name not in existing_indexes:
                op.create_index(idx_name, "recruiter_messages", idx_cols)

    if "email_notifications" not in existing_tables:
        op.create_table(
            "email_notifications",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column(
                "message_id",
                PKType,
                sa.ForeignKey("recruiter_messages.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "application_id",
                PKType,
                sa.ForeignKey("applications.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("priority", sa.Text(), nullable=False, server_default="normal"),
            sa.Column("category", sa.Text(), nullable=False, server_default="recruiter_inquiry"),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("requires_attention", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_email_notifications_message_id", "email_notifications", ["message_id"])
        op.create_index("ix_email_notifications_application_id", "email_notifications", ["application_id"])
        op.create_index("ix_email_notifications_unread", "email_notifications", ["is_read", "priority"])


def downgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(inspect(bind).get_table_names())
    if "email_notifications" in existing_tables:
        op.drop_table("email_notifications")
    if "recruiter_messages" in existing_tables:
        cols = {c["name"] for c in inspect(bind).get_columns("recruiter_messages")}
        with op.batch_alter_table("recruiter_messages") as batch_op:
            for col_name in [
                "auto_sent",
                "is_routine_auto_eligible",
                "reply_hash",
                "suggested_followup_days",
                "ai_reasoning",
                "thread_summary",
                "requires_attention",
                "urgency",
                "relevance_reason",
                "is_job_related",
                "rfc_message_id",
            ]:
                if col_name in cols:
                    batch_op.drop_column(col_name)
