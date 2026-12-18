"""Add structured job_requirements, score_breakdown, and improvement_suggestions to job_analyses.

Revision ID: 0004_match_analysis_suggestions
Revises: 0003_multi_user_saas
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from database.models import JSONType

revision: str = "0004_match_analysis_suggestions"
down_revision: Union[str, None] = "0003_multi_user_saas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "job_analyses" not in set(inspector.get_table_names()):
        return

    cols = {c["name"] for c in inspector.get_columns("job_analyses")}
    with op.batch_alter_table("job_analyses") as batch_op:
        if "job_requirements" not in cols:
            batch_op.add_column(
                sa.Column("job_requirements", JSONType, nullable=False, server_default="{}")
            )
        if "score_breakdown" not in cols:
            batch_op.add_column(
                sa.Column("score_breakdown", JSONType, nullable=False, server_default="{}")
            )
        if "improvement_suggestions" not in cols:
            batch_op.add_column(
                sa.Column(
                    "improvement_suggestions", JSONType, nullable=False, server_default="[]"
                )
            )


def downgrade() -> None:
    pass
