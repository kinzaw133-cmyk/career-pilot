"""Service layer for per-user recruiter messages, threads, duplicate-reply guard, and authorized replies."""

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from config.settings import get_settings
from database.models import (
    Application,
    CVDocument,
    EmailNotification,
    FollowUp,
    Interview,
    RecruiterMessage,
)
from services.audit_service import log_activity
from services.interview_service import create_interview
from services.notification_service import create_notification_for_message
from services.oauth_service import get_user_calendar_client
from services.profile_service import resolve_user_id
from services.safety_service import (
    SafetyPolicyError,
    check_cv_not_outdated,
    is_auto_action_permitted,
)


class DuplicateReplyError(SafetyPolicyError):
    """Raised when attempting to send a duplicate reply on the same thread/message."""


SENSITIVE_REPLY_KEYWORDS = (
    "salary",
    "compensation",
    "offer",
    "accept the offer",
    "negotiate",
    "confirm my interview",
    "contract",
    "sign",
)


def compute_reply_hash(thread_key: str, reply_text: str) -> str:
    """Deterministic SHA-256 hash of thread context + normalized reply to prevent duplicates."""
    normalized = re.sub(r"\s+", " ", (reply_text or "").strip().lower())
    raw = f"{(thread_key or '').strip().lower()}::{normalized}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _find_matching_application(
    db: Session,
    subject: str,
    body: str,
    sender_email: str,
    user_id: Optional[int] = None,
) -> Optional[Application]:
    """Best-effort link between an inbound email and an existing user application."""
    haystack = f"{subject} {body} {sender_email}".lower()
    q = db.query(Application).options(joinedload(Application.job))
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    apps = q.order_by(Application.created_at.desc()).limit(100).all()
    for app in apps:
        if app.job and app.job.company and app.job.company.lower() in haystack:
            return app
    return None


def ingest_message(
    db: Session, msg_data: Dict[str, Any], user_id: Optional[int] = None
) -> Tuple[RecruiterMessage, bool]:
    """Store a user-scoped email message, deduplicated per user by gmail_message_id."""
    uid = resolve_user_id(db, user_id)
    gmail_id = msg_data.get("gmail_message_id")
    if gmail_id:
        existing = (
            db.query(RecruiterMessage)
            .filter(
                RecruiterMessage.user_id == uid,
                RecruiterMessage.gmail_message_id == gmail_id,
            )
            .first()
        )
        if existing is not None:
            return existing, False

    app_id = msg_data.get("application_id")
    if app_id is not None:
        owned_app = (
            db.query(Application)
            .filter(Application.id == app_id, Application.user_id == uid)
            .first()
        )
        if owned_app is None:
            app_id = None
    if app_id is None:
        matched_app = _find_matching_application(
            db,
            msg_data.get("subject", ""),
            msg_data.get("body", ""),
            msg_data.get("sender_email", ""),
            user_id=uid,
        )
        if matched_app:
            app_id = matched_app.id
            matched_app.last_contact_at = datetime.now(timezone.utc)

    msg = RecruiterMessage(
        user_id=uid,
        application_id=app_id,
        attached_cv_id=msg_data.get("attached_cv_id"),
        gmail_message_id=gmail_id,
        gmail_thread_id=msg_data.get("gmail_thread_id"),
        rfc_message_id=msg_data.get("rfc_message_id"),
        direction=msg_data.get("direction", "inbound"),
        sender_name=msg_data.get("sender_name", ""),
        sender_email=msg_data.get("sender_email", ""),
        recipient_email=msg_data.get("recipient_email", ""),
        subject=msg_data.get("subject", "(No Subject)"),
        body=msg_data.get("body", ""),
        is_job_related=msg_data.get("is_job_related", True),
        relevance_reason=msg_data.get("relevance_reason", ""),
        classification=msg_data.get("classification", "recruiter_inquiry"),
        urgency=msg_data.get("urgency", "normal"),
        requires_attention=msg_data.get("requires_attention", True),
        requested_documents=msg_data.get("requested_documents", []),
        attached_portfolio_links=msg_data.get("attached_portfolio_links", []),
        thread_summary=msg_data.get("thread_summary", ""),
        ai_reasoning=msg_data.get("ai_reasoning", ""),
        suggested_followup_days=msg_data.get("suggested_followup_days"),
        draft_reply=msg_data.get("draft_reply", ""),
        proposed_slots=msg_data.get("proposed_slots", []),
        status=msg_data.get("status", "received"),
        approval_required=True,
        approved_by_user=False,
        is_routine_auto_eligible=False,
        auto_sent=False,
        received_at=msg_data.get("received_at") or datetime.now(timezone.utc),
    )
    db.add(msg)
    db.flush()

    log_activity(
        db,
        agent_name="CommunicationAgent",
        action="ingest_message",
        summary=f"Ingested email #{msg.id} from {msg.sender_email}: {msg.subject}",
        entity_type="recruiter_message",
        entity_id=msg.id,
        user_id=uid,
    )
    db.commit()
    db.refresh(msg)
    return msg, True


def get_thread_history(
    db: Session, message_id: int, user_id: Optional[int] = None
) -> List[RecruiterMessage]:
    """Return all recorded messages in the same thread/conversation for this user."""
    q = db.query(RecruiterMessage).filter(RecruiterMessage.id == message_id)
    if user_id is not None:
        q = q.filter(RecruiterMessage.user_id == user_id)
    target = q.first()
    if target is None:
        return []

    uid = target.user_id
    if target.gmail_thread_id:
        return (
            db.query(RecruiterMessage)
            .filter(
                RecruiterMessage.user_id == uid,
                RecruiterMessage.gmail_thread_id == target.gmail_thread_id,
            )
            .order_by(RecruiterMessage.received_at.asc(), RecruiterMessage.id.asc())
            .all()
        )

    if target.application_id:
        return (
            db.query(RecruiterMessage)
            .filter(
                RecruiterMessage.user_id == uid,
                RecruiterMessage.application_id == target.application_id,
            )
            .order_by(RecruiterMessage.received_at.asc(), RecruiterMessage.id.asc())
            .all()
        )

    norm_subj = re.sub(r"^(re|fwd?):\s*", "", target.subject.lower()).strip()
    candidates = (
        db.query(RecruiterMessage)
        .filter(
            RecruiterMessage.user_id == uid,
            RecruiterMessage.sender_email == target.sender_email,
        )
        .order_by(RecruiterMessage.received_at.asc(), RecruiterMessage.id.asc())
        .all()
    )
    matched = [
        m
        for m in candidates
        if re.sub(r"^(re|fwd?):\s*", "", m.subject.lower()).strip() == norm_subj
    ]
    return matched or [target]


def get_application_communication_history(
    db: Session, application_id: int, user_id: Optional[int] = None
) -> Dict[str, Any]:
    """Return complete communication timeline for a user's application."""
    q = (
        db.query(Application)
        .options(joinedload(Application.job))
        .filter(Application.id == application_id)
    )
    if user_id is not None:
        q = q.filter(Application.user_id == user_id)
    app = q.first()
    if app is None:
        return {}

    messages = (
        db.query(RecruiterMessage)
        .filter(
            RecruiterMessage.user_id == app.user_id,
            RecruiterMessage.application_id == application_id,
        )
        .order_by(RecruiterMessage.received_at.asc(), RecruiterMessage.id.asc())
        .all()
    )
    interviews = (
        db.query(Interview)
        .filter(
            Interview.user_id == app.user_id,
            Interview.application_id == application_id,
        )
        .order_by(Interview.created_at.asc())
        .all()
    )
    followups = (
        db.query(FollowUp)
        .filter(
            FollowUp.user_id == app.user_id,
            FollowUp.application_id == application_id,
        )
        .order_by(FollowUp.created_at.asc())
        .all()
    )
    return {
        "application": app,
        "messages": messages,
        "interviews": interviews,
        "followups": followups,
    }


def save_draft_reply(
    db: Session,
    message_id: int,
    classification: str,
    draft_reply: str,
    proposed_slots: Optional[List[Dict[str, Any]]] = None,
    requested_documents: Optional[List[str]] = None,
    attached_cv_id: Optional[int] = None,
    attached_portfolio_links: Optional[List[str]] = None,
    is_job_related: bool = True,
    relevance_reason: str = "",
    urgency: str = "normal",
    requires_attention: bool = True,
    thread_summary: str = "",
    ai_reasoning: str = "",
    suggested_followup_days: Optional[int] = None,
    is_routine_auto_eligible: bool = False,
    user_id: Optional[int] = None,
) -> Optional[RecruiterMessage]:
    """Save classification, relevance, thread summary, draft reply, and generate alerts if job-related."""
    q = db.query(RecruiterMessage).filter(RecruiterMessage.id == message_id)
    if user_id is not None:
        q = q.filter(RecruiterMessage.user_id == user_id)
    msg = q.first()
    if msg is None:
        return None

    msg.is_job_related = is_job_related
    msg.relevance_reason = relevance_reason
    msg.classification = classification
    msg.urgency = urgency
    msg.requires_attention = requires_attention if is_job_related else False
    msg.thread_summary = thread_summary
    msg.ai_reasoning = ai_reasoning
    msg.suggested_followup_days = suggested_followup_days
    msg.is_routine_auto_eligible = is_routine_auto_eligible

    if not is_job_related:
        msg.draft_reply = ""
        msg.status = "ignored"
        msg.approval_required = False
        log_activity(
            db,
            agent_name="CommunicationAgent",
            action="ignore_non_job_email",
            summary=f"Ignored non-job/promotional email #{msg.id}: {msg.subject}",
            entity_type="recruiter_message",
            entity_id=msg.id,
            details={"reason": relevance_reason},
            user_id=msg.user_id,
        )
        db.commit()
        db.refresh(msg)
        return msg

    thread_key = msg.gmail_thread_id or f"msg-{msg.id}-{msg.sender_email}"
    msg.draft_reply = draft_reply
    msg.reply_hash = compute_reply_hash(thread_key, draft_reply) if draft_reply else None
    if proposed_slots is not None:
        msg.proposed_slots = proposed_slots
    if requested_documents is not None:
        msg.requested_documents = requested_documents
    if attached_cv_id is not None:
        msg.attached_cv_id = attached_cv_id
    if attached_portfolio_links is not None:
        msg.attached_portfolio_links = attached_portfolio_links

    if msg.status != "sent":
        msg.status = "draft_pending_approval" if draft_reply else msg.status
    msg.approval_required = True

    create_notification_for_message(db, msg)

    log_activity(
        db,
        agent_name="CommunicationAgent",
        action="save_draft_reply",
        summary=(
            f"Drafted {classification} [{urgency}] reply for message #{msg.id} "
            f"(CV #{attached_cv_id or 'none'}, pending approval)."
        ),
        entity_type="recruiter_message",
        entity_id=msg.id,
        user_id=msg.user_id,
    )
    db.commit()
    db.refresh(msg)
    return msg


def _is_sensitive_message_or_reply(msg: RecruiterMessage, reply_text: str) -> bool:
    if msg.classification in ("interview_invite", "job_offer", "technical_assessment"):
        return True
    combined = f"{msg.subject} {msg.body} {reply_text}".lower()
    return any(kw in combined for kw in SENSITIVE_REPLY_KEYWORDS)


def approve_and_send_reply(
    db: Session,
    message_id: int,
    edited_reply: Optional[str] = None,
    send_callback: Optional[Callable[..., Dict[str, Any]]] = None,
    auto_triggered: bool = False,
    attach_cv: bool = True,
    user_id: Optional[int] = None,
) -> Optional[RecruiterMessage]:
    """
    Approve and send a recruiter message reply with duplicate-reply prevention,
    per-user CV freshness verification, and controlled routine automation checks.
    """
    q = db.query(RecruiterMessage).filter(RecruiterMessage.id == message_id)
    if user_id is not None:
        q = q.filter(RecruiterMessage.user_id == user_id)
    msg = q.first()
    if msg is None:
        return None

    if msg.status == "sent":
        raise DuplicateReplyError(
            f"Message #{msg.id} has already been replied to (duplicate reply blocked)."
        )

    reply_text = edited_reply if edited_reply is not None else msg.draft_reply
    if not reply_text or not reply_text.strip():
        raise SafetyPolicyError("Cannot send an empty reply.")

    thread_key = msg.gmail_thread_id or f"msg-{msg.id}-{msg.sender_email}"
    reply_hash = compute_reply_hash(thread_key, reply_text)

    duplicate_sent = (
        db.query(RecruiterMessage)
        .filter(
            RecruiterMessage.user_id == msg.user_id,
            RecruiterMessage.id != msg.id,
            RecruiterMessage.status == "sent",
            RecruiterMessage.reply_hash == reply_hash,
        )
        .first()
    )
    if duplicate_sent is not None:
        raise DuplicateReplyError(
            f"Duplicate reply blocked: an identical reply was already sent on message #{duplicate_sent.id}."
        )

    if auto_triggered:
        if _is_sensitive_message_or_reply(msg, reply_text):
            raise SafetyPolicyError(
                f"Blocked auto-send for sensitive '{msg.classification}' message #{msg.id}: explicit user approval required."
            )
        if not msg.is_routine_auto_eligible:
            raise SafetyPolicyError(
                f"Message #{msg.id} is not eligible for routine auto-send."
            )
        settings = get_settings()
        if not settings.email_auto_send_routine:
            permitted, reason = is_auto_action_permitted(
                db,
                "auto_reply_routine_emails",
                source="gmail",
                user_id=msg.user_id,
            )
            if not permitted:
                raise SafetyPolicyError(reason)

    attachment_path: Optional[str] = None
    if attach_cv and msg.attached_cv_id is not None:
        cv_ok, cv_msg = check_cv_not_outdated(
            db, msg.attached_cv_id, user_id=msg.user_id
        )
        if not cv_ok:
            raise SafetyPolicyError(f"Blocked sending outdated CV attachment: {cv_msg}")
        cv = (
            db.query(CVDocument)
            .filter(
                CVDocument.id == msg.attached_cv_id,
                CVDocument.user_id == msg.user_id,
            )
            .first()
        )
        if cv and cv.stored_path:
            attachment_path = cv.stored_path

    msg.draft_reply = reply_text
    msg.reply_hash = reply_hash
    msg.approved_by_user = not auto_triggered
    msg.auto_sent = auto_triggered

    send_result: Dict[str, Any] = {"mode": "local_recorded"}
    if send_callback is not None:
        reply_subject = (
            msg.subject
            if msg.subject.lower().startswith("re:")
            else f"Re: {msg.subject}"
        )
        try:
            send_result = send_callback(
                msg.sender_email,
                reply_subject,
                reply_text,
                msg.gmail_thread_id,
                in_reply_to=msg.rfc_message_id,
                attachment_path=attachment_path,
            )
        except TypeError:
            send_result = send_callback(
                msg.sender_email, reply_subject, reply_text, msg.gmail_thread_id
            )

    now = datetime.now(timezone.utc)
    msg.status = "sent"
    msg.requires_attention = False
    msg.sent_at = now

    db.query(EmailNotification).filter(
        EmailNotification.user_id == msg.user_id,
        EmailNotification.message_id == msg.id,
    ).update({"is_resolved": True, "is_read": True, "read_at": now})

    if msg.application_id:
        app = (
            db.query(Application)
            .filter(
                Application.id == msg.application_id,
                Application.user_id == msg.user_id,
            )
            .first()
        )
        if app:
            app.last_contact_at = now
            if msg.classification == "interview_invite" and app.status == "submitted":
                app.status = "interviewing"
            elif msg.classification == "job_offer":
                app.status = "offer"
            elif msg.classification == "rejection":
                app.status = "rejected"

    log_activity(
        db,
        agent_name="CommunicationAgent",
        action="auto_send_routine_reply" if auto_triggered else "send_reply",
        summary=(
            f"{'Auto-sent routine' if auto_triggered else 'Authorized'} reply for "
            f"message #{msg.id} to {msg.sender_email}."
        ),
        entity_type="recruiter_message",
        entity_id=msg.id,
        details=send_result,
        user_id=msg.user_id,
    )
    db.commit()
    db.refresh(msg)
    return msg


def confirm_interview_from_message(
    db: Session,
    message_id: int,
    slot_start: datetime,
    slot_end: datetime,
    meeting_link: str = "",
    sync_to_calendar: bool = True,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Confirm an interview slot after checking user's Google Calendar & local interview conflicts,
    creating the Interview record and optional Google Calendar event.
    """
    q = db.query(RecruiterMessage).filter(RecruiterMessage.id == message_id)
    if user_id is not None:
        q = q.filter(RecruiterMessage.user_id == user_id)
    msg = q.first()
    if msg is None:
        raise SafetyPolicyError(f"Message #{message_id} not found.")

    if not msg.application_id:
        raise SafetyPolicyError(
            "Link this message to an Application before scheduling an interview."
        )

    app = (
        db.query(Application)
        .filter(
            Application.id == msg.application_id,
            Application.user_id == msg.user_id,
        )
        .first()
    )
    if app is None:
        raise SafetyPolicyError(f"Application #{msg.application_id} not found.")

    scheduled_ivs = (
        db.query(Interview)
        .filter(
            Interview.user_id == msg.user_id,
            Interview.status == "scheduled",
            Interview.scheduled_start.isnot(None),
            Interview.scheduled_end.isnot(None),
        )
        .all()
    )
    local_busy = [
        (iv.scheduled_start, iv.scheduled_end)
        for iv in scheduled_ivs
        if iv.scheduled_start and iv.scheduled_end
    ]

    cal = get_user_calendar_client(db, msg.user_id)
    conflict = cal.check_slot_conflict(
        slot_start, slot_end, local_busy_intervals=local_busy
    )
    if conflict["has_conflict"]:
        raise SafetyPolicyError(
            f"Calendar conflict detected for {slot_start.isoformat()} - {slot_end.isoformat()}."
        )

    cal_evt_id = None
    cal_link = meeting_link
    if sync_to_calendar and cal.is_configured:
        created = cal.create_event(
            summary=f"Interview: {app.job.title if app.job else msg.subject}",
            start_dt=slot_start,
            end_dt=slot_end,
            description=f"Recruiter: {msg.sender_name} <{msg.sender_email}>\nSubject: {msg.subject}",
            attendee_email=msg.sender_email,
        )
        cal_evt_id = created.get("event_id")
        cal_link = cal_link or created.get("meeting_link", "")

    iv = create_interview(
        db=db,
        application_id=app.id,
        job_id=app.job_id,
        title=f"Interview: {app.job.title if app.job else msg.subject}",
        interviewer_name=msg.sender_name,
        interviewer_email=msg.sender_email,
        meeting_link=cal_link,
        scheduled_start=slot_start,
        scheduled_end=slot_end,
        timezone_str=get_settings().user_timezone,
        calendar_event_id=cal_evt_id,
        status="scheduled",
        notes=f"Confirmed from message #{msg.id}.",
        user_id=msg.user_id,
    )
    return {"interview": iv, "calendar_synced": bool(cal_evt_id)}


def dismiss_message(
    db: Session, message_id: int, user_id: Optional[int] = None
) -> Optional[RecruiterMessage]:
    """Mark a user message as ignored/dismissed without replying."""
    q = db.query(RecruiterMessage).filter(RecruiterMessage.id == message_id)
    if user_id is not None:
        q = q.filter(RecruiterMessage.user_id == user_id)
    msg = q.first()
    if msg is None:
        return None
    msg.status = "ignored"
    msg.requires_attention = False
    db.query(EmailNotification).filter(
        EmailNotification.user_id == msg.user_id,
        EmailNotification.message_id == msg.id,
    ).update({"is_resolved": True, "is_read": True, "read_at": datetime.now(timezone.utc)})
    log_activity(
        db,
        agent_name="UserApproval",
        action="dismiss_message",
        summary=f"Dismissed recruiter message #{msg.id}.",
        entity_type="recruiter_message",
        entity_id=msg.id,
        user_id=msg.user_id,
    )
    db.commit()
    db.refresh(msg)
    return msg


def list_messages(
    db: Session,
    status: Optional[str] = None,
    classification: Optional[str] = None,
    job_related_only: Optional[bool] = None,
    limit: int = 100,
    user_id: Optional[int] = None,
) -> List[RecruiterMessage]:
    """List recruiter messages ordered newest first, scoped to user_id."""
    query = db.query(RecruiterMessage).options(joinedload(RecruiterMessage.attached_cv))
    if user_id is not None:
        query = query.filter(RecruiterMessage.user_id == user_id)
    if status:
        query = query.filter(RecruiterMessage.status == status)
    if classification:
        query = query.filter(RecruiterMessage.classification == classification)
    if job_related_only is True:
        query = query.filter(RecruiterMessage.is_job_related.is_(True))
    elif job_related_only is False:
        query = query.filter(RecruiterMessage.is_job_related.is_(False))
    return (
        query.order_by(RecruiterMessage.received_at.desc(), RecruiterMessage.id.desc())
        .limit(limit)
        .all()
    )
