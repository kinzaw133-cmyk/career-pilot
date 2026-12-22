"""Service layer for per-user job applications, CV attachments, approvals, and submissions."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from config.settings import get_settings
from database.models import Application, CVDocument, Job, JobAnalysis, Profile
from services.audit_service import log_activity
from services.safety_service import (
    DuplicateApplicationError,
    SafetyPolicyError,
    check_cv_not_outdated,
    check_duplicate_application,
    compute_application_dedup_signature,
    is_auto_action_permitted,
    verify_grounded_content,
)


def create_application_draft(
    db: Session,
    job: Job,
    profile: Profile,
    customized_cv_markdown: str,
    cover_letter: str,
    application_answers: Optional[Dict[str, str]] = None,
    selected_cv_id: Optional[int] = None,
    cv_selection_reason: str = "",
    recommended_projects: Optional[List[Dict[str, Any]]] = None,
    portfolio_links_included: Optional[List[str]] = None,
    submission_method: str = "manual_assisted",
    notes: str = "",
    missing_skills: Optional[List[str]] = None,
) -> Application:
    """Create a grounded application draft pending explicit user approval."""
    uid = profile.user_id
    is_dup, reason, existing_id = check_duplicate_application(
        db, job, profile.id, user_id=uid
    )
    if is_dup:
        log_activity(
            db,
            agent_name="ApplicationAgent",
            action="duplicate_blocked",
            status="blocked",
            entity_type="application",
            entity_id=existing_id,
            summary=reason,
            user_id=uid,
        )
        db.commit()
        raise DuplicateApplicationError(reason)

    combined_text = f"{customized_cv_markdown}\n\n{cover_letter}"
    grounding = verify_grounded_content(
        combined_text, profile, missing_skills=missing_skills
    )
    if not grounding["grounded"]:
        log_activity(
            db,
            agent_name="ApplicationAgent",
            action="grounding_warning",
            status="warning",
            entity_type="job",
            entity_id=job.id,
            summary="Potential ungrounded claims flagged during safety verification.",
            details=grounding,
            user_id=uid,
        )

    settings = get_settings()
    sig = compute_application_dedup_signature(job.company, job.title, profile.id)

    app = Application(
        user_id=uid,
        job_id=job.id,
        profile_id=profile.id,
        selected_cv_id=selected_cv_id,
        cv_selection_reason=cv_selection_reason,
        manual_cv_override=False,
        dedup_signature=sig,
        status="pending_approval",
        customized_cv_markdown=customized_cv_markdown,
        cover_letter=cover_letter,
        application_answers=application_answers or {},
        recommended_projects=recommended_projects or [],
        portfolio_links_included=portfolio_links_included or [],
        grounded_facts_used=grounding,
        submission_method=submission_method,
        approval_required=settings.require_application_approval,
        approved_by_user=False,
        deadline_at=job.deadline_at,
        notes=notes,
    )
    db.add(app)
    db.flush()

    log_activity(
        db,
        agent_name="ApplicationAgent",
        action="create_application_draft",
        summary=(
            f"Prepared grounded application draft #{app.id} for {job.title} at {job.company} "
            f"(CV #{selected_cv_id or 'none'}, awaiting approval)."
        ),
        entity_type="application",
        entity_id=app.id,
        details={
            "selected_cv_id": selected_cv_id,
            "verified_projects": grounding.get("verified_projects", []),
        },
        user_id=uid,
    )
    db.commit()
    db.refresh(app)
    return app


def get_application_detail(
    db: Session, application_id: int, user_id: Optional[int] = None
) -> Optional[Application]:
    """Fetch a single application with job, selected CV, and profile, scoped by user_id."""
    q = (
        db.query(Application)
        .options(
            joinedload(Application.job),
            joinedload(Application.selected_cv),
            joinedload(Application.profile),
        )
        .filter(Application.id == application_id)
    )
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    return q.first()


def select_application_cv(
    db: Session,
    application_id: int,
    cv_id: int,
    reason: str = "Manual user CV selection",
    user_id: Optional[int] = None,
) -> Optional[Application]:
    """Allow manual CV document selection override on a user's application."""
    q = db.query(Application).filter(Application.id == application_id)
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    app = q.first()
    if app is None:
        return None
    cv = (
        db.query(CVDocument)
        .filter(CVDocument.id == cv_id, CVDocument.user_id == app.user_id)
        .first()
    )
    if cv is None:
        raise SafetyPolicyError(f"CV #{cv_id} not found for this user.")

    app.selected_cv_id = cv.id
    app.cv_selection_reason = reason
    app.manual_cv_override = True
    log_activity(
        db,
        agent_name="UserApproval",
        action="select_application_cv",
        summary=f"Manually selected CV #{cv.id} ('{cv.title}') for application #{app.id}.",
        entity_type="application",
        entity_id=app.id,
        user_id=app.user_id,
    )
    db.commit()
    db.refresh(app)
    return app


def approve_application(
    db: Session,
    application_id: int,
    customized_cv_markdown: Optional[str] = None,
    cover_letter: Optional[str] = None,
    application_answers: Optional[Dict[str, str]] = None,
    selected_cv_id: Optional[int] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Optional[Application]:
    """Approve a pending application (with optional final edits by user)."""
    q = db.query(Application).filter(Application.id == application_id)
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    app = q.first()
    if app is None:
        return None

    if customized_cv_markdown is not None:
        app.customized_cv_markdown = customized_cv_markdown
    if cover_letter is not None:
        app.cover_letter = cover_letter
    if application_answers is not None:
        app.application_answers = application_answers
    if selected_cv_id is not None:
        cv = (
            db.query(CVDocument)
            .filter(CVDocument.id == selected_cv_id, CVDocument.user_id == app.user_id)
            .first()
        )
        if cv is None:
            raise SafetyPolicyError(f"CV #{selected_cv_id} not found for this user.")
        app.selected_cv_id = selected_cv_id
        app.manual_cv_override = True
    if notes is not None:
        app.notes = notes

    profile = db.query(Profile).filter(Profile.id == app.profile_id).first()
    if profile is not None:
        analysis = (
            db.query(JobAnalysis)
            .filter(
                JobAnalysis.user_id == app.user_id,
                JobAnalysis.job_id == app.job_id,
                JobAnalysis.profile_id == app.profile_id,
            )
            .first()
        )
        answers_blob = "\n".join(
            str(v) for v in (app.application_answers or {}).values() if v
        )
        combined = "\n\n".join(
            part
            for part in (app.customized_cv_markdown, app.cover_letter, answers_blob)
            if part
        )
        grounding = verify_grounded_content(
            combined,
            profile,
            missing_skills=list(analysis.missing_skills or []) if analysis else None,
        )
        app.grounded_facts_used = grounding
        if not grounding["grounded"]:
            log_activity(
                db,
                agent_name="UserApproval",
                action="grounding_warning",
                status="warning",
                entity_type="application",
                entity_id=app.id,
                summary="Potential ungrounded claims flagged while approving edited application.",
                details=grounding,
                user_id=app.user_id,
            )

    app.approved_by_user = True
    app.approved_at = datetime.now(timezone.utc)
    if app.status in ("draft", "pending_approval"):
        app.status = "approved"

    log_activity(
        db,
        agent_name="UserApproval",
        action="approve_application",
        summary=f"User approved application #{app.id}.",
        entity_type="application",
        entity_id=app.id,
        user_id=app.user_id,
    )
    db.commit()
    db.refresh(app)
    return app


def reject_application(
    db: Session,
    application_id: int,
    reason: str = "Rejected by user",
    user_id: Optional[int] = None,
) -> Optional[Application]:
    """Withdraw/reject a drafted application so it is never submitted."""
    q = db.query(Application).filter(Application.id == application_id)
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    app = q.first()
    if app is None:
        return None
    app.status = "withdrawn"
    app.approved_by_user = False
    app.notes = reason
    log_activity(
        db,
        agent_name="UserApproval",
        action="reject_application",
        summary=f"User withdrew/rejected application #{app.id}: {reason}",
        entity_type="application",
        entity_id=app.id,
        user_id=app.user_id,
    )
    db.commit()
    db.refresh(app)
    return app


def submit_application(
    db: Session,
    application_id: int,
    compatibility_score: Optional[float] = None,
    acknowledge_outdated_cv: bool = False,
    user_id: Optional[int] = None,
) -> Optional[Application]:
    """
    Submit an application ONLY after explicit user approval or an explicitly
    enabled automation rule, AND never submit an outdated CV without checking.
    """
    q = (
        db.query(Application)
        .options(joinedload(Application.job))
        .filter(Application.id == application_id)
    )
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    app = q.first()
    if app is None:
        return None

    if app.status == "submitted":
        raise DuplicateApplicationError(
            f"Application #{app.id} has already been submitted."
        )
    if app.status == "withdrawn":
        raise SafetyPolicyError(
            f"Application #{app.id} is withdrawn and cannot be submitted."
        )

    cv_ok, cv_msg = check_cv_not_outdated(db, app.selected_cv_id, user_id=app.user_id)
    if not cv_ok and not acknowledge_outdated_cv:
        log_activity(
            db,
            agent_name="SafetyGate",
            action="outdated_cv_blocked",
            status="blocked",
            entity_type="application",
            entity_id=app.id,
            summary=f"Blocked submission of application #{app.id}: {cv_msg}",
            user_id=app.user_id,
        )
        db.commit()
        raise SafetyPolicyError(cv_msg)

    if not app.approved_by_user:
        permitted, reason = is_auto_action_permitted(
            db,
            "auto_submit_applications",
            compatibility_score=compatibility_score,
            source=app.job.source if app.job else None,
            user_id=app.user_id,
        )
        if not permitted:
            log_activity(
                db,
                agent_name="SafetyGate",
                action="submit_blocked",
                status="blocked",
                entity_type="application",
                entity_id=app.id,
                summary=f"Blocked unapproved submission of application #{app.id}: {reason}",
                user_id=app.user_id,
            )
            db.commit()
            raise SafetyPolicyError(reason)

    now = datetime.now(timezone.utc)
    app.status = "submitted"
    app.submitted_at = now
    app.last_contact_at = now
    if app.job:
        app.job.status = "applied"

    log_activity(
        db,
        agent_name="ApplicationAgent",
        action="submit_application",
        summary=f"Submitted application #{app.id} for {app.job.title if app.job else 'job'} with CV #{app.selected_cv_id or 'none'}.",
        entity_type="application",
        entity_id=app.id,
        user_id=app.user_id,
    )
    db.commit()
    db.refresh(app)
    return app


def update_application_status(
    db: Session,
    application_id: int,
    status: str,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Optional[Application]:
    """Update lifecycle status (e.g., interviewing, offer, rejected, withdrawn)."""
    q = db.query(Application).filter(Application.id == application_id)
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    app = q.first()
    if app is None:
        return None
    old_status = app.status
    app.status = status
    if notes is not None:
        app.notes = notes
    if status in ("interviewing", "assessment", "offer", "rejected"):
        app.last_contact_at = datetime.now(timezone.utc)

    log_activity(
        db,
        agent_name="ApplicationService",
        action="update_status",
        summary=f"Application #{app.id} status changed {old_status} -> {status}",
        entity_type="application",
        entity_id=app.id,
        user_id=app.user_id,
    )
    db.commit()
    db.refresh(app)
    return app


def list_applications(
    db: Session,
    status: Optional[str] = None,
    limit: int = 100,
    user_id: Optional[int] = None,
) -> List[Application]:
    """List applications eagerly joined with Job and selected CV, scoped per user."""
    query = db.query(Application).options(
        joinedload(Application.job),
        joinedload(Application.selected_cv),
    )
    if user_id is not None:
        query = query.filter(Application.user_id == user_id)
    if status:
        query = query.filter(Application.status == status)
    return (
        query.order_by(Application.created_at.desc(), Application.id.desc())
        .limit(limit)
        .all()
    )
