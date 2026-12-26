"""Replace legacy single-user global UNIQUE constraints from 0001 with per-user composite UNIQUE constraints.

Revision ID: 0006_multi_tenant_unique_constraints
Revises: 0005_production_role_and_indexes
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0006_multi_tenant_unique_constraints"
down_revision: Union[str, None] = "0005_production_role_and_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (table_name, legacy_single_unique_col, new_composite_constraint_name)
_MULTI_TENANT_UNIQUES = (
    ("github_repositories", "full_name", "uq_github_repos_user_fullname"),
    ("jobs", "external_hash", "uq_jobs_user_external_hash"),
    ("recruiter_messages", "gmail_message_id", "uq_recruiter_messages_user_gmail_id"),
    ("interviews", "calendar_event_id", "uq_interviews_user_cal_event"),
    ("automation_rules", "rule_name", "uq_automation_rules_user_rule"),
)


def _upgrade_postgres(bind, table_name: str, legacy_col: str, new_uc_name: str) -> None:
    inspector = inspect(bind)
    ucs = inspector.get_unique_constraints(table_name)
    has_composite = any(
        uc.get("name") == new_uc_name or set(uc.get("column_names") or []) == {"user_id", legacy_col}
        for uc in ucs
    )
    for uc in ucs:
        if uc.get("column_names") == [legacy_col] and uc.get("name"):
            op.drop_constraint(uc["name"], table_name, type_="unique")
    if not has_composite:
        op.create_unique_constraint(new_uc_name, table_name, ["user_id", legacy_col])


def _upgrade_sqlite(bind, table_name: str, legacy_col: str, new_uc_name: str) -> None:
    inspector = inspect(bind)
    existing_ucs = inspector.get_unique_constraints(table_name)
    has_legacy = any(uc.get("column_names") == [legacy_col] for uc in existing_ucs)
    has_composite = any(
        uc.get("name") == new_uc_name or set(uc.get("column_names") or []) == {"user_id", legacy_col}
        for uc in existing_ucs
    )
    if not has_legacy and has_composite:
        return

    src_meta = sa.MetaData()
    src_table = sa.Table(table_name, src_meta, autoload_with=bind)
    existing_indexes = [
        idx
        for idx in inspector.get_indexes(table_name)
        if not idx.get("unique") or idx.get("column_names") != [legacy_col]
    ]

    dst_meta = sa.MetaData()
    new_cols = []
    for col in src_table.columns:
        col_copy = sa.Column(
            col.name,
            col.type,
            primary_key=col.primary_key,
            nullable=col.nullable,
            server_default=col.server_default,
            autoincrement=col.autoincrement if col.primary_key else "auto",
        )
        new_cols.append(col_copy)

    # Preserve non-legacy constraints & all foreign keys cleanly
    new_constraints = []
    for fk in src_table.foreign_keys:
        new_constraints.append(
            sa.ForeignKeyConstraint(
                [fk.parent.name],
                [fk.target_fullname],
                name=fk.constraint.name,
                ondelete=fk.ondelete,
            )
        )
    for uc in existing_ucs:
        cols = uc.get("column_names") or []
        if cols == [legacy_col] or set(cols) == {"user_id", legacy_col}:
            continue
        new_constraints.append(sa.UniqueConstraint(*cols, name=uc.get("name")))
    new_constraints.append(sa.UniqueConstraint("user_id", legacy_col, name=new_uc_name))

    dst_table = sa.Table(table_name, dst_meta, *new_cols, *new_constraints)
    with op.batch_alter_table(table_name, copy_from=dst_table, recreate="always"):
        pass

    # Re-create any non-legacy indexes that table recreation dropped
    refreshed_indexes = {idx["name"] for idx in inspect(bind).get_indexes(table_name)}
    for idx in existing_indexes:
        idx_name = idx.get("name")
        idx_cols = idx.get("column_names") or []
        if idx_name and idx_cols and idx_name not in refreshed_indexes:
            op.create_index(
                idx_name, table_name, idx_cols, unique=bool(idx.get("unique"))
            )


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    is_sqlite = bind.dialect.name == "sqlite"

    for table_name, legacy_col, new_uc_name in _MULTI_TENANT_UNIQUES:
        if table_name not in tables:
            continue
        cols = {c["name"] for c in inspect(bind).get_columns(table_name)}
        if "user_id" not in cols or legacy_col not in cols:
            continue
        if is_sqlite:
            _upgrade_sqlite(bind, table_name, legacy_col, new_uc_name)
        else:
            _upgrade_postgres(bind, table_name, legacy_col, new_uc_name)


def downgrade() -> None:
    pass
