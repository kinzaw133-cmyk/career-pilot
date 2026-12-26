"""Pydantic v2 request and response schemas for CareerPilot AI API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Authentication, User & Onboarding Schemas
# ---------------------------------------------------------------------------
class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=8)
    full_name: str = Field(..., min_length=2)
    profession: str = ""
    location: str = ""
    work_preference: str = "remote"
    salary_expectation: str = ""
    experience_years: float = 0.0
    desired_roles: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    github_username: str = ""
    portfolio_url: str = ""
    linkedin_url: str = ""


class UserLoginRequest(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str = "user"
    is_active: bool
    is_verified: bool
    created_at: datetime


class GoogleOAuthStatusResponse(BaseModel):
    provider: str = "google"
    connected: bool
    account_email: str = ""
    scopes: List[str] = Field(default_factory=list)
    updated_at: Optional[datetime] = None
    oauth_client_configured: bool = False


class OnboardingRequest(BaseModel):
    full_name: Optional[str] = None
    headline: Optional[str] = None
    profession: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    work_preference: Optional[str] = None
    salary_expectation: Optional[str] = None
    experience_years: Optional[float] = None
    desired_roles: Optional[List[str]] = None
    github_username: Optional[str] = None
    portfolio_url: Optional[str] = None
    summary: Optional[str] = None
    skills: Optional[List[str]] = None
    experience: Optional[List[Dict[str, Any]]] = None
    education: Optional[List[Dict[str, Any]]] = None
    certifications: Optional[List[Dict[str, Any]]] = None
    projects: Optional[List[Dict[str, Any]]] = None
    preferences: Optional[Dict[str, Any]] = None
    links: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Profile & Knowledge Base Schemas
# ---------------------------------------------------------------------------
class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    headline: Optional[str] = None
    profession: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    work_preference: Optional[str] = None
    salary_expectation: Optional[str] = None
    experience_years: Optional[float] = None
    desired_roles: Optional[List[str]] = None
    github_username: Optional[str] = None
    portfolio_url: Optional[str] = None
    summary: Optional[str] = None
    skills: Optional[List[str]] = None
    experience: Optional[List[Dict[str, Any]]] = None
    education: Optional[List[Dict[str, Any]]] = None
    certifications: Optional[List[Dict[str, Any]]] = None
    projects: Optional[List[Dict[str, Any]]] = None
    preferences: Optional[Dict[str, Any]] = None
    links: Optional[Dict[str, Any]] = None
    onboarding_completed: Optional[bool] = None


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    full_name: str
    headline: str
    profession: str = ""
    email: str
    phone: str
    location: str
    work_preference: str = "remote"
    salary_expectation: str = ""
    experience_years: float = 0.0
    desired_roles: List[str] = Field(default_factory=list)
    github_username: str
    portfolio_url: str
    summary: str
    skills: List[str]
    experience: List[Dict[str, Any]]
    education: List[Dict[str, Any]]
    certifications: List[Dict[str, Any]]
    projects: List[Dict[str, Any]]
    preferences: Dict[str, Any]
    links: Dict[str, Any]
    onboarding_completed: bool = False
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
    profile: ProfileResponse


# ---------------------------------------------------------------------------
# CV Management & GitHub Portfolio Schemas
# ---------------------------------------------------------------------------
class CVDocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version_group: str
    version_number: int
    title: str
    role_focus: str
    original_filename: str
    file_format: str
    file_size_bytes: int
    skills: List[str]
    projects: List[Dict[str, Any]]
    is_latest: bool
    is_default: bool
    is_archived: bool
    replaced_by_id: Optional[int]
    notes: str
    uploaded_at: datetime
    updated_at: datetime


class CVDocumentDetailResponse(CVDocumentSummary):
    stored_path: str
    file_hash: str
    extracted_text: str
    parsed_sections: Dict[str, Any]


class CVUpdateMetadataRequest(BaseModel):
    title: Optional[str] = None
    role_focus: Optional[str] = None
    is_default: Optional[bool] = None
    is_archived: Optional[bool] = None
    notes: Optional[str] = None


class CVExtractedProfileResponse(BaseModel):
    cv_id: int
    title: str
    original_filename: str
    full_name: str = ""
    headline: str = ""
    profession: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    github_username: str = ""
    portfolio_url: str = ""
    links: Dict[str, str] = Field(default_factory=dict)
    summary: str = ""
    skills: List[str] = Field(default_factory=list)
    education: List[Dict[str, Any]] = Field(default_factory=list)
    certifications: List[Dict[str, Any]] = Field(default_factory=list)
    experience: List[Dict[str, Any]] = Field(default_factory=list)
    projects: List[Dict[str, Any]] = Field(default_factory=list)


class ApplyCVToProfileRequest(BaseModel):
    full_name: Optional[str] = None
    headline: Optional[str] = None
    profession: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    github_username: Optional[str] = None
    portfolio_url: Optional[str] = None
    links: Optional[Dict[str, str]] = None
    summary: Optional[str] = None
    skills: Optional[List[str]] = None
    education: Optional[List[Dict[str, Any]]] = None
    certifications: Optional[List[Dict[str, Any]]] = None
    experience: Optional[List[Dict[str, Any]]] = None
    projects: Optional[List[Dict[str, Any]]] = None
    replace_lists: bool = False


class GitHubRepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    github_username: str
    repo_name: str
    full_name: str
    html_url: str
    homepage_url: str
    description: str
    primary_language: str
    languages: List[str]
    topics: List[str]
    stars_count: int
    forks_count: int
    is_fork: bool
    pushed_at: Optional[datetime]
    synced_at: datetime


class PortfolioIntelligenceResponse(BaseModel):
    profile: ProfileResponse
    portfolio_url: str
    github_profile_url: str
    repositories: List[GitHubRepositoryResponse]
    cvs: List[CVDocumentSummary]


# ---------------------------------------------------------------------------
# Job & Analysis Schemas
# ---------------------------------------------------------------------------
class JobCreateRequest(BaseModel):
    title: str = Field(..., min_length=2)
    company: str = Field(..., min_length=1)
    source: str = "manual"
    source_url: str = ""
    external_id: Optional[str] = None
    location: str = "Remote"
    remote_type: str = "remote"
    experience_level: str = "entry-level"
    employment_type: str = "Full-time"
    salary_range: Optional[str] = None
    description: str = ""
    requirements: List[str] = Field(default_factory=list)
    skills_required: List[str] = Field(default_factory=list)
    deadline_at: Optional[datetime] = None


class JobDiscoverRequest(BaseModel):
    sources: Optional[List[str]] = None
    query: str = "Junior Full-Stack Developer"
    remote_only: bool = True
    limit_per_source: int = Field(default=10, ge=1, le=50)
    custom_urls: List[str] = Field(default_factory=list)
    auto_analyze: bool = True


class JobStatusUpdateRequest(BaseModel):
    status: str = Field(..., pattern="^(discovered|analyzed|shortlisted|applied|archived)$")


class JobAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    profile_id: int
    recommended_cv_id: Optional[int]
    compatibility_score: float
    recommendation: str
    cv_selection_reason: str
    outdated_cv_warning: str
    matching_skills: List[str]
    missing_skills: List[str]
    relevant_projects: List[str]
    strengths: List[str]
    gaps: List[str]
    job_requirements: Dict[str, Any] = Field(default_factory=dict)
    score_breakdown: Dict[str, Any] = Field(default_factory=dict)
    improvement_suggestions: List[str] = Field(default_factory=list)
    reasoning: str
    model_used: str
    analyzed_at: datetime


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_hash: str
    external_id: Optional[str]
    source: str
    source_url: str
    title: str
    company: str
    location: str
    remote_type: str
    experience_level: str
    employment_type: str
    salary_range: Optional[str]
    description: str
    requirements: List[str]
    skills_required: List[str]
    status: str
    posted_at: Optional[datetime]
    deadline_at: Optional[datetime] = None
    discovered_at: datetime


class ApplicationSummaryInline(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    selected_cv_id: Optional[int]
    approved_by_user: bool
    submitted_at: Optional[datetime]


class JobWithDetailsResponse(BaseModel):
    job: JobResponse
    analysis: Optional[JobAnalysisResponse] = None
    application: Optional[ApplicationSummaryInline] = None


# ---------------------------------------------------------------------------
# Application Schemas
# ---------------------------------------------------------------------------
class ApplicationPrepareRequest(BaseModel):
    job_id: int
    screening_questions: List[str] = Field(default_factory=list)
    preferred_cv_id: Optional[int] = None
    role_category: Optional[str] = None
    submission_method: str = "manual_assisted"
    notes: str = ""
    customized_cv_markdown: Optional[str] = None
    cover_letter: Optional[str] = None
    application_answers: Optional[Dict[str, str]] = None


class CustomCVPreviewRequest(BaseModel):
    job_id: int
    preferred_cv_id: Optional[int] = None
    role_category: Optional[str] = None
    regenerate: bool = False
    screening_questions: List[str] = Field(default_factory=list)


class CustomCVPreviewResponse(BaseModel):
    job_id: int
    job_title: str
    company: str
    job_category: str = "Software Developer"
    available_categories: List[str] = Field(default_factory=list)
    model_used: str = "heuristic_offline"
    existing_application_id: Optional[int] = None
    selected_cv_id: Optional[int] = None
    selected_cv_title: Optional[str] = None
    cv_selection_reason: str = ""
    outdated_warning: str = ""
    customized_cv_markdown: str
    cover_letter: str
    application_answers: Dict[str, str] = Field(default_factory=dict)
    prioritized_projects: List[Dict[str, Any]] = Field(default_factory=list)
    matching_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    portfolio_links_included: List[str] = Field(default_factory=list)
    grounding: Dict[str, Any] = Field(default_factory=dict)
    analysis: Dict[str, Any] = Field(default_factory=dict)


class ApplicationSelectCVRequest(BaseModel):
    cv_id: int
    reason: str = "Manually selected by user"


class ApplicationApproveRequest(BaseModel):
    customized_cv_markdown: Optional[str] = None
    cover_letter: Optional[str] = None
    application_answers: Optional[Dict[str, str]] = None
    selected_cv_id: Optional[int] = None
    notes: Optional[str] = None


class ApplicationRejectRequest(BaseModel):
    reason: str = "Rejected by user"


class ApplicationSubmitRequest(BaseModel):
    acknowledge_outdated_cv: bool = False


class ApplicationStatusUpdateRequest(BaseModel):
    status: str = Field(
        ...,
        pattern="^(discovered|matched|ready_to_apply|draft|pending_approval|approved|submitted|interviewing|assessment|offer|rejected|withdrawn)$",
    )
    notes: Optional[str] = None


class ApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    profile_id: int
    selected_cv_id: Optional[int]
    status: str
    cv_selection_reason: str
    manual_cv_override: bool
    customized_cv_markdown: str
    cover_letter: str
    application_answers: Dict[str, str]
    recommended_projects: List[Dict[str, Any]]
    portfolio_links_included: List[str]
    grounded_facts_used: Dict[str, Any]
    submission_method: str
    approval_required: bool
    approved_by_user: bool
    approved_at: Optional[datetime]
    submitted_at: Optional[datetime]
    deadline_at: Optional[datetime] = None
    last_contact_at: Optional[datetime]
    notes: str
    created_at: datetime
    updated_at: datetime
    job: Optional[JobResponse] = None
    selected_cv: Optional[CVDocumentSummary] = None


# ---------------------------------------------------------------------------
# Recruiter Messages, Threading & Notifications Schemas
# ---------------------------------------------------------------------------
class MessageIngestRequest(BaseModel):
    sender_name: str = ""
    sender_email: str
    recipient_email: str = ""
    subject: str
    body: str
    gmail_message_id: Optional[str] = None
    gmail_thread_id: Optional[str] = None
    rfc_message_id: Optional[str] = None
    list_unsubscribe: str = ""
    application_id: Optional[int] = None
    auto_draft: bool = True


class MessageApproveSendRequest(BaseModel):
    edited_reply: Optional[str] = None
    attach_cv: bool = True


class ConfirmInterviewSlotRequest(BaseModel):
    slot_start: datetime
    slot_end: datetime
    meeting_link: str = ""
    sync_to_calendar: bool = True


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: Optional[int]
    attached_cv_id: Optional[int]
    gmail_message_id: Optional[str]
    gmail_thread_id: Optional[str]
    rfc_message_id: Optional[str]
    direction: str
    sender_name: str
    sender_email: str
    recipient_email: str
    subject: str
    body: str
    is_job_related: bool
    relevance_reason: str
    classification: str
    urgency: str
    requires_attention: bool
    requested_documents: List[str]
    attached_portfolio_links: List[str]
    thread_summary: str
    ai_reasoning: str
    suggested_followup_days: Optional[int]
    draft_reply: str
    proposed_slots: List[Dict[str, Any]]
    status: str
    approval_required: bool
    approved_by_user: bool
    is_routine_auto_eligible: bool
    auto_sent: bool
    received_at: datetime
    sent_at: Optional[datetime]
    attached_cv: Optional[CVDocumentSummary] = None


class EmailNotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    message_id: int
    application_id: Optional[int]
    priority: str
    category: str
    title: str
    summary: str
    requires_attention: bool
    is_read: bool
    is_resolved: bool
    created_at: datetime
    read_at: Optional[datetime]


# ---------------------------------------------------------------------------
# Interview & Availability Schemas
# ---------------------------------------------------------------------------
class InterviewCreateRequest(BaseModel):
    application_id: int
    job_id: int
    title: str
    interviewer_name: str = ""
    interviewer_email: str = ""
    meeting_link: str = ""
    scheduled_start: Optional[datetime] = None
    scheduled_end: Optional[datetime] = None
    timezone: str = "UTC"
    proposed_slots: List[Dict[str, Any]] = Field(default_factory=list)
    status: str = "proposed"
    notes: str = ""
    sync_to_calendar: bool = False


class InterviewUpdateRequest(BaseModel):
    title: Optional[str] = None
    interviewer_name: Optional[str] = None
    interviewer_email: Optional[str] = None
    meeting_link: Optional[str] = None
    scheduled_start: Optional[datetime] = None
    scheduled_end: Optional[datetime] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class InterviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    job_id: int
    calendar_event_id: Optional[str]
    title: str
    interviewer_name: str
    interviewer_email: str
    meeting_link: str
    scheduled_start: Optional[datetime]
    scheduled_end: Optional[datetime]
    timezone: str
    proposed_slots: List[Dict[str, Any]]
    status: str
    notes: str
    created_at: datetime
    job: Optional[JobResponse] = None


# ---------------------------------------------------------------------------
# Follow-Up Schemas
# ---------------------------------------------------------------------------
class FollowUpApproveSendRequest(BaseModel):
    edited_message: Optional[str] = None
    recipient_email: Optional[str] = None


class FollowUpResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    due_at: datetime
    days_since_activity: int
    subject: str
    draft_message: str
    status: str
    approval_required: bool
    approved_by_user: bool
    sent_at: Optional[datetime]
    created_at: datetime


# ---------------------------------------------------------------------------
# Orchestration & Automation Rules Schemas
# ---------------------------------------------------------------------------
class OrchestrateRequest(BaseModel):
    workflow: str = Field(
        default="full_cycle",
        pattern="^(full_cycle|discover_and_analyze|prepare_top_matches|sync_inbox|followup_sweep)$",
    )
    query: str = "Junior Full-Stack Developer"
    sources: Optional[List[str]] = None
    min_score: float = Field(default=75.0, ge=0, le=100)
    max_applications: int = Field(default=3, ge=1, le=20)


class AutomationRuleUpdateRequest(BaseModel):
    enabled: Optional[bool] = None
    require_approval: Optional[bool] = None
    min_compatibility_score: Optional[float] = Field(default=None, ge=0, le=100)
    max_daily_actions: Optional[int] = Field(default=None, ge=0, le=100)
    allowed_sources: Optional[List[str]] = None
    config: Optional[Dict[str, Any]] = None


class AutomationRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_name: str
    description: str
    enabled: bool
    require_approval: bool
    min_compatibility_score: float
    max_daily_actions: int
    allowed_sources: List[str]
    config: Dict[str, Any]
    updated_at: datetime


class ActivityLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    workflow_run_id: Optional[str]
    agent_name: str
    action: str
    status: str
    entity_type: Optional[str]
    entity_id: Optional[int]
    summary: str
    details: Dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------------------
# Health & Dashboard Schemas
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    database: Dict[str, Any]
    integrations: Dict[str, Any]
    safety: Dict[str, Any]


class DashboardStatsResponse(BaseModel):
    total_jobs: int
    analyzed_jobs: int
    high_match_jobs: int
    avg_compatibility_score: float
    total_applications: int
    pending_application_approvals: int
    submitted_applications: int
    interviewing_applications: int
    offers_count: int
    rejected_count: int
    total_messages: int
    ignored_non_job_messages: int
    pending_message_approvals: int
    interview_invites_count: int
    unread_notifications_count: int
    urgent_notifications_count: int
    upcoming_interviews_count: int
    pending_followups_count: int


class DashboardSummaryResponse(BaseModel):
    stats: DashboardStatsResponse
    matched_jobs: List[JobWithDetailsResponse]
    recent_applications: List[ApplicationResponse]
    recent_messages: List[MessageResponse]
    notifications: List[EmailNotificationResponse]
    upcoming_interviews: List[InterviewResponse]
    pending_followups: List[FollowUpResponse]
    recent_activity: List[ActivityLogResponse]
