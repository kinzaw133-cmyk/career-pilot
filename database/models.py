"""SQLAlchemy ORM models for multi-user CareerPilot AI SaaS (PostgreSQL/Supabase & SQLite compatible)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    JSON,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

PKType = BigInteger().with_variant(Integer, "sqlite")
JSONType = JSONB().with_variant(JSON, "sqlite")


class Base(DeclarativeBase):
    """Declarative base for all CareerPilot AI models."""


class User(Base):
    """Registered CareerPilot AI user account for multi-tenant isolation."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(
        Text, nullable=False, default="user", server_default="user", index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    profile: Mapped[Optional["Profile"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    oauth_token: Mapped[Optional["UserOAuthToken"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class UserOAuthToken(Base):
    """Encrypted per-user Google OAuth 2.0 credentials for Gmail and Google Calendar."""

    __tablename__ = "user_oauth_tokens"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_user_oauth_user_provider"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False, default="google")
    google_email: Mapped[str] = mapped_column(Text, nullable=False, default="")
    encrypted_token_json: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    gmail_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    calendar_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped["User"] = relationship(back_populates="oauth_token")


class Profile(Base):
    """Per-user career knowledge base holding verified skills, education, experience, projects, and preferences."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    headline: Mapped[str] = mapped_column(Text, nullable=False, default="")
    profession: Mapped[str] = mapped_column(Text, nullable=False, default="")
    email: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str] = mapped_column(Text, nullable=False, default="")
    location: Mapped[str] = mapped_column(Text, nullable=False, default="")
    work_preference: Mapped[str] = mapped_column(Text, nullable=False, default="remote")
    salary_expectation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    experience_years: Mapped[float] = mapped_column(
        Numeric(4, 1), nullable=False, default=0.0
    )
    desired_roles: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    github_username: Mapped[str] = mapped_column(Text, nullable=False, default="")
    portfolio_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    skills: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    experience: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    education: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    certifications: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    projects: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    preferences: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    links: Mapped[Dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped["User"] = relationship(back_populates="profile")
    cv_documents: Mapped[List["CVDocument"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    github_repositories: Mapped[List["GitHubRepository"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    analyses: Mapped[List["JobAnalysis"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    applications: Mapped[List["Application"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class CVDocument(Base):
    """Per-user versioned CV document preserving original uploaded PDF/DOCX files."""

    __tablename__ = "cv_documents"

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    profile_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_group: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    role_focus: Mapped[str] = mapped_column(
        Text, nullable=False, default="Full-Stack Developer", index=True
    )
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_format: Mapped[str] = mapped_column(Text, nullable=False, default="pdf")
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    file_hash: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parsed_sections: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    skills: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    projects: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    is_latest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    replaced_by_id: Mapped[Optional[int]] = mapped_column(
        PKType,
        ForeignKey("cv_documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    profile: Mapped["Profile"] = relationship(back_populates="cv_documents")


class GitHubRepository(Base):
    """Per-user synced public GitHub repository intelligence."""

    __tablename__ = "github_repositories"
    __table_args__ = (
        UniqueConstraint("user_id", "full_name", name="uq_github_repos_user_fullname"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    profile_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    github_username: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    repo_name: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    html_url: Mapped[str] = mapped_column(Text, nullable=False)
    homepage_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    primary_language: Mapped[str] = mapped_column(Text, nullable=False, default="")
    languages: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    topics: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    stars_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    forks_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_fork: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pushed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    profile: Mapped["Profile"] = relationship(back_populates="github_repositories")


class Job(Base):
    """Per-user discovered job opportunity deduplicated via (user_id, external_hash)."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "external_hash", name="uq_jobs_user_external_hash"),
        Index("ix_jobs_user_status_discovered", "user_id", "status", "discovered_at"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    external_hash: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    title: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    company: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    location: Mapped[str] = mapped_column(Text, nullable=False, default="Remote")
    remote_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="remote", index=True
    )
    experience_level: Mapped[str] = mapped_column(
        Text, nullable=False, default="entry-level", index=True
    )
    employment_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="Full-time"
    )
    salary_range: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    requirements: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    skills_required: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    raw_data: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="discovered", index=True
    )
    posted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deadline_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    analyses: Mapped[List["JobAnalysis"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    application: Mapped[Optional["Application"]] = relationship(
        back_populates="job", uselist=False, cascade="all, delete-orphan"
    )
    interviews: Mapped[List["Interview"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class JobAnalysis(Base):
    """Per-user compatibility evaluation linking a Job to the user's Profile and recommended CV."""

    __tablename__ = "job_analyses"
    __table_args__ = (
        UniqueConstraint("job_id", "profile_id", name="uq_job_analysis_job_profile"),
        Index("ix_job_analyses_user_score", "user_id", "compatibility_score"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    profile_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recommended_cv_id: Mapped[Optional[int]] = mapped_column(
        PKType,
        ForeignKey("cv_documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    compatibility_score: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, index=True
    )
    recommendation: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    cv_selection_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    outdated_cv_warning: Mapped[str] = mapped_column(Text, nullable=False, default="")
    matching_skills: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    missing_skills: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    relevant_projects: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    strengths: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    gaps: Mapped[List[str]] = mapped_column(JSONType, nullable=False, default=list)
    job_requirements: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    score_breakdown: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    improvement_suggestions: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    reasoning: Mapped[str] = mapped_column(Text, nullable=False, default="")
    model_used: Mapped[str] = mapped_column(Text, nullable=False, default="heuristic")
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    job: Mapped["Job"] = relationship(back_populates="analyses")
    profile: Mapped["Profile"] = relationship(back_populates="analyses")
    recommended_cv: Mapped[Optional["CVDocument"]] = relationship()


class Application(Base):
    """Per-user job application lifecycle with duplicate prevention, CV attachment, and approval gates."""

    __tablename__ = "applications"
    __table_args__ = (
        Index("ix_applications_user_status_created", "user_id", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[int] = mapped_column(
        PKType,
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    profile_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    selected_cv_id: Mapped[Optional[int]] = mapped_column(
        PKType,
        ForeignKey("cv_documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dedup_signature: Mapped[str] = mapped_column(
        Text, nullable=False, unique=True, index=True
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending_approval", index=True
    )
    cv_selection_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    manual_cv_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    customized_cv_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover_letter: Mapped[str] = mapped_column(Text, nullable=False, default="")
    application_answers: Mapped[Dict[str, str]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    recommended_projects: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    portfolio_links_included: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    grounded_facts_used: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    submission_method: Mapped[str] = mapped_column(
        Text, nullable=False, default="manual_assisted"
    )
    approval_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    approved_by_user: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_contact_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    deadline_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    job: Mapped["Job"] = relationship(back_populates="application")
    profile: Mapped["Profile"] = relationship(back_populates="applications")
    selected_cv: Mapped[Optional["CVDocument"]] = relationship()
    messages: Mapped[List["RecruiterMessage"]] = relationship(
        back_populates="application"
    )
    interviews: Mapped[List["Interview"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    followups: Mapped[List["FollowUp"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )


class RecruiterMessage(Base):
    """Per-user inbound and outbound recruiter emails with thread tracking and safety gates."""

    __tablename__ = "recruiter_messages"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "gmail_message_id", name="uq_recruiter_messages_user_gmail_id"
        ),
        Index("ix_messages_user_status_received", "user_id", "status", "received_at"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        PKType,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    attached_cv_id: Mapped[Optional[int]] = mapped_column(
        PKType,
        ForeignKey("cv_documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    gmail_message_id: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, index=True
    )
    gmail_thread_id: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, index=True
    )
    rfc_message_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    direction: Mapped[str] = mapped_column(
        Text, nullable=False, default="inbound", index=True
    )
    sender_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sender_email: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    recipient_email: Mapped[str] = mapped_column(Text, nullable=False, default="")
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_job_related: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    relevance_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    classification: Mapped[str] = mapped_column(
        Text, nullable=False, default="recruiter_inquiry", index=True
    )
    urgency: Mapped[str] = mapped_column(
        Text, nullable=False, default="normal", index=True
    )
    requires_attention: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    requested_documents: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    attached_portfolio_links: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    thread_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_reasoning: Mapped[str] = mapped_column(Text, nullable=False, default="")
    suggested_followup_days: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    draft_reply: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reply_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    proposed_slots: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="received", index=True
    )
    approval_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    approved_by_user: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    is_routine_auto_eligible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    auto_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    application: Mapped[Optional["Application"]] = relationship(
        back_populates="messages"
    )
    attached_cv: Mapped[Optional["CVDocument"]] = relationship()
    notifications: Mapped[List["EmailNotification"]] = relationship(
        back_populates="message", cascade="all, delete-orphan"
    )


class EmailNotification(Base):
    """Per-user urgent and high-priority notifications surfaced from incoming recruiter emails."""

    __tablename__ = "email_notifications"
    __table_args__ = (
        Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message_id: Mapped[int] = mapped_column(
        PKType,
        ForeignKey("recruiter_messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        PKType,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    priority: Mapped[str] = mapped_column(
        Text, nullable=False, default="normal", index=True
    )
    category: Mapped[str] = mapped_column(
        Text, nullable=False, default="recruiter_inquiry", index=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    requires_attention: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    is_resolved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    message: Mapped["RecruiterMessage"] = relationship(back_populates="notifications")


class Interview(Base):
    """Per-user interview slots, calendar synchronization, and scheduled interviews."""

    __tablename__ = "interviews"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "calendar_event_id", name="uq_interviews_user_cal_event"
        ),
        Index("ix_interviews_user_status_start", "user_id", "status", "scheduled_start"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[int] = mapped_column(
        PKType,
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    calendar_event_id: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    interviewer_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    interviewer_email: Mapped[str] = mapped_column(Text, nullable=False, default="")
    meeting_link: Mapped[str] = mapped_column(Text, nullable=False, default="")
    scheduled_start: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    scheduled_end: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    timezone: Mapped[str] = mapped_column(Text, nullable=False, default="UTC")
    proposed_slots: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="proposed", index=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    application: Mapped["Application"] = relationship(back_populates="interviews")
    job: Mapped["Job"] = relationship(back_populates="interviews")


class FollowUp(Base):
    """Per-user follow-up reminders and draft messages for pending submitted applications."""

    __tablename__ = "follow_ups"
    __table_args__ = (
        Index("ix_followups_user_status_due", "user_id", "status", "due_at"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[int] = mapped_column(
        PKType,
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    days_since_activity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    draft_message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending_approval", index=True
    )
    approval_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    approved_by_user: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    application: Mapped["Application"] = relationship(back_populates="followups")


class AutomationRule(Base):
    """Per-user controlled governance rules for autonomous tasks."""

    __tablename__ = "automation_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "rule_name", name="uq_automation_rules_user_rule"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_name: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    require_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    min_compatibility_score: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, default=75.0
    )
    max_daily_actions: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    allowed_sources: Mapped[List[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    config: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ActivityLog(Base):
    """Per-user audit trail of agent runs, safety checks, approvals, and integration actions."""

    __tablename__ = "activity_logs"
    __table_args__ = (
        Index("ix_activity_logs_user_created", "user_id", "created_at"),
        Index("ix_activity_logs_agent_created", "agent_name", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        PKType, Identity(always=False), primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        PKType, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workflow_run_id: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, index=True
    )
    agent_name: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    action: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="success", index=True
    )
    entity_type: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, index=True
    )
    entity_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
