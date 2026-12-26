"""Notification service for surfacing per-user urgent and important recruiter email alerts."""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from database.models import EmailNotification, RecruiterMessage
from services.audit_service import log_activity


def determine_notification_priority(msg: RecruiterMessage) -> Optional[str]:
    """Return notification priority if an email warrants user attention, else None."""
    if not msg.is_job_related or msg.direction == "outbound":
        return None
    if msg.classification == "application_confirmation":
        return None
    if msg.classification in ("job_offer", "interview_invite") or msg.urgency == "urgent":
        return "urgent"
    if msg.classification in (
        "technical_assessment",
        "cv_portfolio_request",
        "recruiter_inquiry",
    ) or msg.urgency == "high":
        return "high"
    return "normal"


def create_notification_for_message(
    db: Session, msg: RecruiterMessage
) -> Optional[EmailNotification]:
    """Create or update a user-scoped notification for an important job-related recruiter email."""
    priority = determine_notification_priority(msg)
    if priority is None:
        return None

    existing = (
        db.query(EmailNotification)
        .filter(EmailNotification.message_id == msg.id)
        .first()
    )
    sender = msg.sender_name or msg.sender_email
    title = f"[{priority.upper()}] {msg.classification.replace('_', ' ').title()}: {msg.subject}"
    summary = (
        f"From {sender}. "
        + (msg.thread_summary or msg.body[:180].replace("\n", " "))
    )

    if existing is not None:
        existing.priority = priority
        existing.category = msg.classification
        existing.title = title
        existing.summary = summary
        existing.requires_attention = msg.requires_attention
        db.flush()
        return existing

    notif = EmailNotification(
        user_id=msg.user_id,
        message_id=msg.id,
        application_id=msg.application_id,
        priority=priority,
        category=msg.classification,
        title=title,
        summary=summary,
        requires_attention=msg.requires_attention,
        is_read=False,
        is_resolved=False,
    )
    db.add(notif)
    db.flush()

    log_activity(
        db,
        agent_name="NotificationService",
        action="create_notification",
        summary=f"Created {priority} alert for message #{msg.id}: {msg.subject}",
        entity_type="email_notification",
        entity_id=notif.id,
        user_id=msg.user_id,
    )
    return notif


def list_notifications(
    db: Session,
    unread_only: bool = False,
    priority: Optional[str] = None,
    limit: int = 50,
    user_id: Optional[int] = None,
) -> List[EmailNotification]:
    """List email notifications ordered newest first, scoped to user_id."""
    query = db.query(EmailNotification)
    if user_id is not None:
        query = query.filter(EmailNotification.user_id == user_id)
    if unread_only:
        query = query.filter(EmailNotification.is_read.is_(False))
    if priority:
        query = query.filter(EmailNotification.priority == priority)
    return (
        query.order_by(
            EmailNotification.is_read.asc(),
            EmailNotification.created_at.desc(),
            EmailNotification.id.desc(),
        )
        .limit(limit)
        .all()
    )


def mark_notification_read(
    db: Session, notification_id: int, user_id: Optional[int] = None
) -> Optional[EmailNotification]:
    """Mark a single user notification as read."""
    q = db.query(EmailNotification).filter(EmailNotification.id == notification_id)
    if user_id is not None:
        q = q.filter(EmailNotification.user_id == user_id)
    notif = q.first()
    if notif is None:
        return None
    notif.is_read = True
    notif.read_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(notif)
    return notif


def mark_all_notifications_read(db: Session, user_id: Optional[int] = None) -> int:
    """Mark all unread notifications for the given user as read and return updated count."""
    if user_id is None:
        raise ValueError("user_id is required to mark notifications as read.")
    now = datetime.now(timezone.utc)
    unread = (
        db.query(EmailNotification)
        .filter(
            EmailNotification.user_id == user_id,
            EmailNotification.is_read.is_(False),
        )
        .all()
    )
    for n in unread:
        n.is_read = True
        n.read_at = now
    db.commit()
    return len(unread)
