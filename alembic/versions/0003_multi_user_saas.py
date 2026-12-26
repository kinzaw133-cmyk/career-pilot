"""Multi-user SaaS upgrade: users, encrypted OAuth tokens, profile fields, and per-user tenant isolation.

Revision ID: 0003_multi_user_saas
Revises: 0002_email_intelligence_upgrade
Create Date: 2026-12-18
"""

import logging
import secrets
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

from database.models import JSONType, PKType
from services.auth_service import hash_password

revision: str = "0003_multi_user_saas"
down_revision: Union[str, None] = "0002_email_intelligence_upgrade"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = (
    "profiles",
    "cv_documents",
    "github_repositories",
    "jobs",
    "job_analyses",
    "applications",
    "recruiter_messages",
    "email_notifications",
    "interviews",
    "follow_ups",
    "automation_rules",
    "activity_logs",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "users" not in existing_tables:
        op.create_table(
            "users",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("email", sa.Text(), nullable=False, unique=True),
            sa.Column("password_hash", sa.Text(), nullable=False),
            sa.Column("full_name", sa.Text(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_users_email", "users", ["email"])

    if "user_oauth_tokens" not in existing_tables:
        op.create_table(
            "user_oauth_tokens",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("user_id", PKType, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.Text(), nullable=False, server_default="google"),
            sa.Column("google_email", sa.Text(), nullable=False, server_default=""),
            sa.Column("encrypted_token_json", sa.Text(), nullable=False),
            sa.Column("scopes", JSONType, nullable=False),
            sa.Column("gmail_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("calendar_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "provider", name="uq_user_oauth_user_provider"),
        )
        op.create_index("ix_user_oauth_tokens_user_id", "user_oauth_tokens", ["user_id"])

    # Only create a fallback owner if pre-existing legacy rows actually need user_id backfill.
    # On a fresh empty database (including fresh production deploys), create NO demo users.
    tables_needing_owner = []
    for table in TENANT_TABLES:
        if table not in existing_tables:
            continue
        cols = {c["name"] for c in inspector.get_columns(table)}
        if "user_id" not in cols:
            if bind.execute(text(f"SELECT 1 FROM {table} LIMIT 1")).first() is not None:
                tables_needing_owner.append(table)
        elif (
            bind.execute(text(f"SELECT 1 FROM {table} WHERE user_id IS NULL LIMIT 1")).first()
            is not None
        ):
            tables_needing_owner.append(table)

    default_user_id = bind.execute(text("SELECT id FROM users ORDER BY id ASC LIMIT 1")).scalar()
    if default_user_id is None and tables_needing_owner:
        profile_email = "legacy-owner@localhost.invalid"
        profile_name = "Legacy Account Owner"
        if "profiles" in existing_tables:
            row = bind.execute(text("SELECT email, full_name FROM profiles ORDER BY id ASC LIMIT 1")).first()
            if row:
                profile_email = (row[0] or profile_email).strip().lower()
                profile_name = row[1] or profile_name
        bind.execute(
            text(
                "INSERT INTO users (email, password_hash, full_name, is_active, is_verified) "
                "VALUES (:email, :pw, :name, :active, :verified)"
            ),
            {
                "email": profile_email,
                "pw": hash_password(secrets.token_urlsafe(32)),
                "name": profile_name,
                "active": True,
                "verified": True,
            },
        )
        default_user_id = bind.execute(text("SELECT id FROM users ORDER BY id ASC LIMIT 1")).scalar()
        logging.getLogger("alembic.runtime.migration").warning(
            "Created legacy owner user (%s) with a random password to backfill pre-existing rows "
            "in %s; reset credentials before sign-in.",
            profile_email,
            ", ".join(tables_needing_owner),
        )

    # Add user_id to every tenant-scoped table cleanly
    for table in TENANT_TABLES:
        if table not in existing_tables:
            continue
        cols = {c["name"] for c in inspector.get_columns(table)}
        if "user_id" not in cols:
            with op.batch_alter_table(table) as batch_op:
                batch_op.add_column(sa.Column("user_id", PKType, nullable=True))
            if default_user_id is not None and table in tables_needing_owner:
                bind.execute(
                    text(f"UPDATE {table} SET user_id = :uid WHERE user_id IS NULL"),
                    {"uid": default_user_id},
                )
            with op.batch_alter_table(table) as batch_op:
                batch_op.alter_column("user_id", existing_type=PKType, nullable=False)
                batch_op.create_foreign_key(
                    f"fk_{table}_user_id", "users", ["user_id"], ["id"], ondelete="CASCADE"
                )
            existing_idxs = {i["name"] for i in inspector.get_indexes(table)}
            idx_name = f"ix_{table}_user_id"
            if idx_name not in existing_idxs:
                op.create_index(idx_name, table, ["user_id"])

    # Add multi-user profile SaaS fields
    if "profiles" in existing_tables:
        p_cols = {c["name"] for c in inspector.get_columns("profiles")}
        add_profile_cols = [
            ("profession", sa.Column("profession", sa.Text(), nullable=False, server_default="")),
            ("work_preference", sa.Column("work_preference", sa.Text(), nullable=False, server_default="remote")),
            ("salary_expectation", sa.Column("salary_expectation", sa.Text(), nullable=False, server_default="")),
            ("experience_years", sa.Column("experience_years", sa.Numeric(4, 1), nullable=False, server_default="0.0")),
            ("desired_roles", sa.Column("desired_roles", JSONType, nullable=False, server_default="[]")),
            ("onboarding_completed", sa.Column("onboarding_completed", sa.Boolean(), nullable=False, server_default=sa.false())),
        ]
        with op.batch_alter_table("profiles") as batch_op:
            for col_name, col_def in add_profile_cols:
                if col_name not in p_cols:
                    batch_op.add_column(col_def)

    # Add deadline_at to jobs & applications
    for tbl in ("jobs", "applications"):
        if tbl in existing_tables:
            t_cols = {c["name"] for c in inspector.get_columns(tbl)}
            if "deadline_at" not in t_cols:
                with op.batch_alter_table(tbl) as batch_op:
                    batch_op.add_column(sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    pass
