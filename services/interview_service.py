"""Service layer for managing per-user interview slots and calendar synchronization."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from database.models import Application, Interview
from services.audit_service import log_activity
from services.profile_service import resolve_user_id


def create_interview(
    db: Session,
    application_id: int,
    job_id: int,
    title: str,
    interviewer_name: str = "",
    interviewer_email: str = "",
    meeting_link: str = "",
    scheduled_start: Optional[datetime] = None,
    scheduled_end: Optional[datetime] = None,
    timezone_str: str = "UTC",
    proposed_slots: Optional[List[Dict[str, Any]]] = None,
    calendar_event_id: Optional[str] = None,
    status: str = "proposed",
    notes: str = "",
    user_id: Optional[int] = None,
) -> Interview:
    """Create a user-scoped proposed or scheduled interview record."""
    app = db.query(Application).filter(Application.id == application_id).first()
    uid = user_id if user_id is not None else (app.user_id if app else resolve_user_id(db))
    if app is not None:
        if app.user_id != uid:
            raise ValueError(
                f"Cross-tenant interview blocked: application #{application_id} does not belong to user #{uid}."
            )
        if app.job_id != job_id:
            raise ValueError(
                f"Interview mismatch: job #{job_id} does not match application #{application_id}."
            )

    interview = Interview(
        user_id=uid,
        application_id=application_id,
        job_id=job_id,
        calendar_event_id=calendar_event_id,
        title=title,
        interviewer_name=interviewer_name,
        interviewer_email=interviewer_email,
        meeting_link=meeting_link,
        scheduled_start=scheduled_start,
        scheduled_end=scheduled_end,
        timezone=timezone_str,
        proposed_slots=proposed_slots or [],
        status=status,
        notes=notes,
    )
    db.add(interview)
    if status == "scheduled" and app and app.status in ("approved", "submitted", "pending_approval"):
        app.status = "interviewing"
        app.last_contact_at = datetime.now(timezone.utc)

    db.flush()
    log_activity(
        db,
        agent_name="AvailabilityAgent",
        action="create_interview",
        summary=f"Created interview #{interview.id} ({title}) with status '{status}'.",
        entity_type="interview",
        entity_id=interview.id,
        user_id=uid,
    )
    db.commit()
    db.refresh(interview)
    return interview


def update_interview(
    db: Session,
    interview_id: int,
    updates: Dict[str, Any],
    user_id: Optional[int] = None,
) -> Optional[Interview]:
    """Update interview details, time slots, or status for the owning user."""
    q = db.query(Interview).filter(Interview.id == interview_id)
    if user_id is not None:
        q = q.filter(Interview.user_id == user_id)
    interview = q.first()
    if interview is None:
        return None

    allowed = {
        "title",
        "interviewer_name",
        "interviewer_email",
        "meeting_link",
        "scheduled_start",
        "scheduled_end",
        "timezone",
        "proposed_slots",
        "calendar_event_id",
        "status",
        "notes",
    }
    for key, val in updates.items():
        if key in allowed and val is not None:
            setattr(interview, key, val)

    if updates.get("status") == "scheduled":
        app = (
            db.query(Application)
            .filter(
                Application.id == interview.application_id,
                Application.user_id == interview.user_id,
            )
            .first()
        )
        if app and app.status in ("approved", "submitted"):
            app.status = "interviewing"

    log_activity(
        db,
        agent_name="AvailabilityAgent",
        action="update_interview",
        summary=f"Updated interview #{interview.id} (status: {interview.status}).",
        entity_type="interview",
        entity_id=interview.id,
        user_id=interview.user_id,
    )
    db.commit()
    db.refresh(interview)
    return interview


def list_interviews(
    db: Session,
    status: Optional[str] = None,
    limit: int = 50,
    user_id: Optional[int] = None,
) -> List[Interview]:
    """List interviews eagerly joined with Job and Application, scoped to user_id."""
    query = db.query(Interview).options(
        joinedload(Interview.job), joinedload(Interview.application)
    )
    if user_id is not None:
        query = query.filter(Interview.user_id == user_id)
    if status:
        query = query.filter(Interview.status == status)
    return (
        query.order_by(Interview.scheduled_start.asc(), Interview.created_at.desc())
        .limit(limit)
        .all()
    )
