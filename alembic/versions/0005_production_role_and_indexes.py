"""Add User.role RBAC column and composite multi-tenant query indexes.

Revision ID: 0005_production_role_and_indexes
Revises: 0004_match_analysis_suggestions
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0005_production_role_and_indexes"
down_revision: Union[str, None] = "0004_match_analysis_suggestions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COMPOSITE_INDEXES = (
    ("ix_jobs_user_status_discovered", "jobs", ["user_id", "status", "discovered_at"]),
    ("ix_job_analyses_user_score", "job_analyses", ["user_id", "compatibility_score"]),
    ("ix_applications_user_status_created", "applications", ["user_id", "status", "created_at"]),
    ("ix_messages_user_status_received", "recruiter_messages", ["user_id", "status", "received_at"]),
    ("ix_notifications_user_read_created", "email_notifications", ["user_id", "is_read", "created_at"]),
    ("ix_interviews_user_status_start", "interviews", ["user_id", "status", "scheduled_start"]),
    ("ix_followups_user_status_due", "follow_ups", ["user_id", "status", "due_at"]),
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())

    if "users" in tables:
        cols = {c["name"] for c in inspector.get_columns("users")}
        if "role" not in cols:
            with op.batch_alter_table("users") as batch_op:
                batch_op.add_column(
                    sa.Column("role", sa.Text(), nullable=False, server_default="user")
                )
        user_indexes = {idx["name"] for idx in inspector.get_indexes("users")}
        if "ix_users_role" not in user_indexes:
            op.create_index("ix_users_role", "users", ["role"], unique=False)

    for idx_name, table_name, columns in _COMPOSITE_INDEXES:
        if table_name not in tables:
            continue
        existing = {idx["name"] for idx in inspector.get_indexes(table_name)}
        if idx_name not in existing:
            op.create_index(idx_name, table_name, columns, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    for idx_name, table_name, _ in reversed(_COMPOSITE_INDEXES):
        if table_name not in tables:
            continue
        existing = {idx["name"] for idx in inspector.get_indexes(table_name)}
        if idx_name in existing:
            op.drop_index(idx_name, table_name=table_name)
    if "users" in tables:
        user_indexes = {idx["name"] for idx in inspector.get_indexes("users")}
        if "ix_users_role" in user_indexes:
            op.drop_index("ix_users_role", table_name="users")
        cols = {c["name"] for c in inspector.get_columns("users")}
        if "role" in cols:
            with op.batch_alter_table("users") as batch_op:
                batch_op.drop_column("role")
