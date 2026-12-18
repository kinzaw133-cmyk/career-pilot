"""Initial CareerPilot AI core schema (profiles, CVs, GitHub repos, jobs, applications, messages, interviews, follow-ups, rules, logs).

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from database.models import JSONType, PKType

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(inspect(bind).get_table_names())

    if "profiles" not in existing_tables:
        op.create_table(
            "profiles",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("full_name", sa.Text(), nullable=False),
            sa.Column("headline", sa.Text(), nullable=False),
            sa.Column("email", sa.Text(), nullable=False),
            sa.Column("phone", sa.Text(), nullable=False, server_default=""),
            sa.Column("location", sa.Text(), nullable=False, server_default=""),
            sa.Column("github_username", sa.Text(), nullable=False, server_default=""),
            sa.Column("portfolio_url", sa.Text(), nullable=False, server_default=""),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("skills", JSONType, nullable=False),
            sa.Column("experience", JSONType, nullable=False),
            sa.Column("education", JSONType, nullable=False),
            sa.Column("certifications", JSONType, nullable=False),
            sa.Column("projects", JSONType, nullable=False),
            sa.Column("preferences", JSONType, nullable=False),
            sa.Column("links", JSONType, nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_profiles_is_active", "profiles", ["is_active"])

    if "cv_documents" not in existing_tables:
        op.create_table(
            "cv_documents",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("profile_id", PKType, sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version_group", sa.Text(), nullable=False),
            sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("role_focus", sa.Text(), nullable=False, server_default="Full-Stack Developer"),
            sa.Column("original_filename", sa.Text(), nullable=False),
            sa.Column("stored_path", sa.Text(), nullable=False),
            sa.Column("file_format", sa.Text(), nullable=False, server_default="pdf"),
            sa.Column("file_size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("file_hash", sa.Text(), nullable=False),
            sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("parsed_sections", JSONType, nullable=False),
            sa.Column("skills", JSONType, nullable=False),
            sa.Column("projects", JSONType, nullable=False),
            sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("replaced_by_id", PKType, sa.ForeignKey("cv_documents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_cv_documents_profile_id", "cv_documents", ["profile_id"])
        op.create_index("ix_cv_documents_version_group", "cv_documents", ["version_group"])
        op.create_index("ix_cv_documents_is_latest", "cv_documents", ["is_latest"])

    if "github_repositories" not in existing_tables:
        op.create_table(
            "github_repositories",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("profile_id", PKType, sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
            sa.Column("github_username", sa.Text(), nullable=False),
            sa.Column("repo_name", sa.Text(), nullable=False),
            sa.Column("full_name", sa.Text(), nullable=False, unique=True),
            sa.Column("html_url", sa.Text(), nullable=False),
            sa.Column("homepage_url", sa.Text(), nullable=False, server_default=""),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("primary_language", sa.Text(), nullable=False, server_default=""),
            sa.Column("languages", JSONType, nullable=False),
            sa.Column("topics", JSONType, nullable=False),
            sa.Column("stars_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("forks_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_fork", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("pushed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_github_repositories_profile_id", "github_repositories", ["profile_id"])

    if "jobs" not in existing_tables:
        op.create_table(
            "jobs",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("external_hash", sa.Text(), nullable=False, unique=True),
            sa.Column("external_id", sa.Text(), nullable=True),
            sa.Column("source", sa.Text(), nullable=False),
            sa.Column("source_url", sa.Text(), nullable=False, server_default=""),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("company", sa.Text(), nullable=False),
            sa.Column("location", sa.Text(), nullable=False, server_default="Remote"),
            sa.Column("remote_type", sa.Text(), nullable=False, server_default="remote"),
            sa.Column("experience_level", sa.Text(), nullable=False, server_default="entry-level"),
            sa.Column("employment_type", sa.Text(), nullable=False, server_default="Full-time"),
            sa.Column("salary_range", sa.Text(), nullable=True),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("requirements", JSONType, nullable=False),
            sa.Column("skills_required", JSONType, nullable=False),
            sa.Column("raw_data", JSONType, nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="discovered"),
            sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_jobs_status", "jobs", ["status"])

    if "job_analyses" not in existing_tables:
        op.create_table(
            "job_analyses",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("job_id", PKType, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("profile_id", PKType, sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
            sa.Column("recommended_cv_id", PKType, sa.ForeignKey("cv_documents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("compatibility_score", sa.Numeric(5, 2), nullable=False),
            sa.Column("recommendation", sa.Text(), nullable=False),
            sa.Column("cv_selection_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("outdated_cv_warning", sa.Text(), nullable=False, server_default=""),
            sa.Column("matching_skills", JSONType, nullable=False),
            sa.Column("missing_skills", JSONType, nullable=False),
            sa.Column("relevant_projects", JSONType, nullable=False),
            sa.Column("strengths", JSONType, nullable=False),
            sa.Column("gaps", JSONType, nullable=False),
            sa.Column("reasoning", sa.Text(), nullable=False, server_default=""),
            sa.Column("model_used", sa.Text(), nullable=False, server_default="heuristic"),
            sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("job_id", "profile_id", name="uq_job_analysis_job_profile"),
        )
        op.create_index("ix_job_analyses_job_id", "job_analyses", ["job_id"])
        op.create_index("ix_job_analyses_profile_id", "job_analyses", ["profile_id"])

    if "applications" not in existing_tables:
        op.create_table(
            "applications",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("job_id", PKType, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("profile_id", PKType, sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
            sa.Column("selected_cv_id", PKType, sa.ForeignKey("cv_documents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("dedup_signature", sa.Text(), nullable=False, unique=True),
            sa.Column("status", sa.Text(), nullable=False, server_default="pending_approval"),
            sa.Column("cv_selection_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("manual_cv_override", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("customized_cv_markdown", sa.Text(), nullable=False, server_default=""),
            sa.Column("cover_letter", sa.Text(), nullable=False, server_default=""),
            sa.Column("application_answers", JSONType, nullable=False),
            sa.Column("recommended_projects", JSONType, nullable=False),
            sa.Column("portfolio_links_included", JSONType, nullable=False),
            sa.Column("grounded_facts_used", JSONType, nullable=False),
            sa.Column("submission_method", sa.Text(), nullable=False, server_default="manual_assisted"),
            sa.Column("approval_required", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("approved_by_user", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_contact_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_applications_profile_id", "applications", ["profile_id"])
        op.create_index("ix_applications_status", "applications", ["status"])

    if "recruiter_messages" not in existing_tables:
        op.create_table(
            "recruiter_messages",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("application_id", PKType, sa.ForeignKey("applications.id", ondelete="SET NULL"), nullable=True),
            sa.Column("attached_cv_id", PKType, sa.ForeignKey("cv_documents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("gmail_message_id", sa.Text(), nullable=True, unique=True),
            sa.Column("gmail_thread_id", sa.Text(), nullable=True),
            sa.Column("direction", sa.Text(), nullable=False, server_default="inbound"),
            sa.Column("sender_name", sa.Text(), nullable=False, server_default=""),
            sa.Column("sender_email", sa.Text(), nullable=False),
            sa.Column("recipient_email", sa.Text(), nullable=False, server_default=""),
            sa.Column("subject", sa.Text(), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("classification", sa.Text(), nullable=False, server_default="general"),
            sa.Column("requested_documents", JSONType, nullable=False),
            sa.Column("attached_portfolio_links", JSONType, nullable=False),
            sa.Column("draft_reply", sa.Text(), nullable=False, server_default=""),
            sa.Column("proposed_slots", JSONType, nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="received"),
            sa.Column("approval_required", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("approved_by_user", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_recruiter_messages_status", "recruiter_messages", ["status"])

    if "interviews" not in existing_tables:
        op.create_table(
            "interviews",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("application_id", PKType, sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", PKType, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("calendar_event_id", sa.Text(), nullable=True, unique=True),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("interviewer_name", sa.Text(), nullable=False, server_default=""),
            sa.Column("interviewer_email", sa.Text(), nullable=False, server_default=""),
            sa.Column("meeting_link", sa.Text(), nullable=False, server_default=""),
            sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=True),
            sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=True),
            sa.Column("timezone", sa.Text(), nullable=False, server_default="UTC"),
            sa.Column("proposed_slots", JSONType, nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="proposed"),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_interviews_application_id", "interviews", ["application_id"])

    if "follow_ups" not in existing_tables:
        op.create_table(
            "follow_ups",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("application_id", PKType, sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("days_since_activity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("subject", sa.Text(), nullable=False),
            sa.Column("draft_message", sa.Text(), nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="pending_approval"),
            sa.Column("approval_required", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("approved_by_user", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_follow_ups_application_id", "follow_ups", ["application_id"])

    if "automation_rules" not in existing_tables:
        op.create_table(
            "automation_rules",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("rule_name", sa.Text(), nullable=False, unique=True),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("require_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("min_compatibility_score", sa.Numeric(5, 2), nullable=False, server_default="75.00"),
            sa.Column("max_daily_actions", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("allowed_sources", JSONType, nullable=False),
            sa.Column("config", JSONType, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )

    if "activity_logs" not in existing_tables:
        op.create_table(
            "activity_logs",
            sa.Column("id", PKType, sa.Identity(always=False), primary_key=True, autoincrement=True),
            sa.Column("workflow_run_id", sa.Text(), nullable=True),
            sa.Column("agent_name", sa.Text(), nullable=False),
            sa.Column("action", sa.Text(), nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="success"),
            sa.Column("entity_type", sa.Text(), nullable=True),
            sa.Column("entity_id", sa.BigInteger(), nullable=True),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("details", JSONType, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_activity_logs_agent_created", "activity_logs", ["agent_name", "created_at"])


def downgrade() -> None:
    pass
