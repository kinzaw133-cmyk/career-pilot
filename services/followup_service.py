"""Service layer for per-user pending applications and follow-up reminders."""

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from config.settings import get_settings
from database.models import Application, FollowUp
from services.audit_service import log_activity
from services.profile_service import resolve_user_id
from services.safety_service import SafetyPolicyError


def find_applications_needing_followup(
    db: Session,
    after_days: Optional[int] = None,
    user_id: Optional[int] = None,
) -> List[Application]:
    """Identify submitted applications for a user needing follow-up reminders."""
    days = after_days if after_days is not None else get_settings().followup_after_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    q = (
        db.query(Application)
        .options(joinedload(Application.job), joinedload(Application.followups))
        .filter(Application.status == "submitted")
    )
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    submitted_apps = q.all()

    needing: List[Application] = []
    for app in submitted_apps:
        anchor = app.last_contact_at or app.submitted_at or app.created_at
        if anchor is None:
            continue
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=timezone.utc)
        if anchor > cutoff:
            continue

        has_active_followup = any(
            fu.status in ("pending_approval", "approved") for fu in app.followups
        )
        if not has_active_followup:
            needing.append(app)

    return needing


def create_followup_reminder(
    db: Session,
    application_id: int,
    days_since_activity: int,
    subject: str,
    draft_message: str,
    due_at: Optional[datetime] = None,
    user_id: Optional[int] = None,
) -> FollowUp:
    """Create a user-scoped follow-up reminder queued for explicit user approval."""
    app = db.query(Application).filter(Application.id == application_id).first()
    uid = user_id if user_id is not None else (app.user_id if app else resolve_user_id(db))

    followup = FollowUp(
        user_id=uid,
        application_id=application_id,
        due_at=due_at or datetime.now(timezone.utc),
        days_since_activity=days_since_activity,
        subject=subject,
        draft_message=draft_message,
        status="pending_approval",
        approval_required=True,
        approved_by_user=False,
    )
    db.add(followup)
    db.flush()
    log_activity(
        db,
        agent_name="FollowUpAgent",
        action="create_followup",
        summary=f"Created follow-up reminder #{followup.id} for application #{application_id}.",
        entity_type="followup",
        entity_id=followup.id,
        user_id=uid,
    )
    db.commit()
    db.refresh(followup)
    return followup


def approve_and_send_followup(
    db: Session,
    followup_id: int,
    edited_message: Optional[str] = None,
    recipient_email: Optional[str] = None,
    send_callback: Optional[Callable[[str, str, str, Optional[str]], Dict[str, Any]]] = None,
    user_id: Optional[int] = None,
) -> Optional[FollowUp]:
    """Approve and send (or record) a follow-up message for the owning user."""
    q = (
        db.query(FollowUp)
        .options(joinedload(FollowUp.application))
        .filter(FollowUp.id == followup_id)
    )
    if user_id is not None:
        q = q.filter(FollowUp.user_id == user_id)
    followup = q.first()
    if followup is None:
        return None
    if followup.status == "sent":
        raise SafetyPolicyError(f"Follow-up #{followup.id} was already sent.")

    message_body = edited_message if edited_message is not None else followup.draft_message
    if not message_body.strip():
        raise SafetyPolicyError("Follow-up message cannot be empty.")

    followup.draft_message = message_body
    followup.approved_by_user = True

    send_details: Dict[str, Any] = {"mode": "local_recorded"}
    if send_callback is not None and recipient_email:
        send_details = send_callback(recipient_email, followup.subject, message_body, None)

    now = datetime.now(timezone.utc)
    followup.status = "sent"
    followup.sent_at = now
    if followup.application:
        followup.application.last_contact_at = now

    log_activity(
        db,
        agent_name="FollowUpAgent",
        action="send_followup",
        summary=f"Approved and sent follow-up #{followup.id} for application #{followup.application_id}.",
        entity_type="followup",
        entity_id=followup.id,
        details=send_details,
        user_id=followup.user_id,
    )
    db.commit()
    db.refresh(followup)
    return followup


def dismiss_followup(
    db: Session, followup_id: int, user_id: Optional[int] = None
) -> Optional[FollowUp]:
    """Dismiss a user's follow-up reminder."""
    q = db.query(FollowUp).filter(FollowUp.id == followup_id)
    if user_id is not None:
        q = q.filter(FollowUp.user_id == user_id)
    followup = q.first()
    if followup is None:
        return None
    followup.status = "dismissed"
    log_activity(
        db,
        agent_name="UserApproval",
        action="dismiss_followup",
        summary=f"Dismissed follow-up #{followup.id}.",
        entity_type="followup",
        entity_id=followup.id,
        user_id=followup.user_id,
    )
    db.commit()
    db.refresh(followup)
    return followup


def list_followups(
    db: Session,
    status: Optional[str] = None,
    limit: int = 100,
    user_id: Optional[int] = None,
) -> List[FollowUp]:
    """List follow-ups joined with Application and Job, scoped to user_id."""
    query = db.query(FollowUp).options(
        joinedload(FollowUp.application).joinedload(Application.job)
    )
    if user_id is not None:
        query = query.filter(FollowUp.user_id == user_id)
    if status:
        query = query.filter(FollowUp.status == status)
    return query.order_by(FollowUp.due_at.asc(), FollowUp.id.desc()).limit(limit).all()
