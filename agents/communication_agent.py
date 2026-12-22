"""Per-user Email Intelligence & Recruiter Communication Agent."""

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.availability_agent import propose_interview_slots
from agents.base import format_profile_for_prompt, get_llm_client
from agents.cv_portfolio_agent import prepare_recruiter_attachment_package
from config.settings import get_settings
from database.models import Application, RecruiterMessage
from integrations.gmail_client import GmailClient
from services.audit_service import log_activity
from services.communication_service import (
    approve_and_send_reply,
    get_thread_history,
    ingest_message,
    save_draft_reply,
)
from services.interview_service import create_interview
from services.oauth_service import get_user_gmail_client
from services.profile_service import get_active_profile, resolve_user_id
from services.safety_service import (
    SafetyPolicyError,
    is_auto_action_permitted,
    verify_grounded_content,
)

logger = logging.getLogger("careerpilot.agents.communication")

PROMO_OR_PERSONAL_SIGNALS = (
    "unsubscribe",
    "flash sale",
    "% off",
    "coupon",
    "promo code",
    "newsletter",
    "digest",
    "your order has shipped",
    "bank statement",
    "verify your login",
    "password reset",
    "black friday",
)

JOB_SIGNALS = (
    "interview",
    "recruiter",
    "hiring",
    "application",
    "candidate",
    "developer",
    "engineer",
    "full-stack",
    "python",
    "resume",
    "cv",
    "portfolio",
    "assessment",
    "coding challenge",
    "job offer",
    "talent acquisition",
    "shortlisted",
)


def evaluate_job_relevance(
    msg: RecruiterMessage, list_unsubscribe: str = ""
) -> tuple[bool, str]:
    """Identify whether an incoming email is job-related vs promotional/personal noise."""
    if msg.application_id is not None:
        return True, "Linked to an active CareerPilot job application."

    text = f"{msg.subject} {msg.body} {msg.sender_email}".lower()
    has_job_signal = any(sig in text for sig in JOB_SIGNALS)
    has_promo_signal = bool(list_unsubscribe) or any(
        sig in text for sig in PROMO_OR_PERSONAL_SIGNALS
    )

    if has_promo_signal and not has_job_signal:
        return False, "Detected promotional/newsletter/non-job content without recruiting signals."
    if not has_job_signal and any(
        d in msg.sender_email.lower()
        for d in ("noreply@mailer", "promotions@", "marketing@", "newsletter@")
    ):
        return False, "Sender appears to be automated marketing/newsletter."
    if has_job_signal:
        return True, "Contains job-search / recruiting / interview signals."
    return False, "No job-search or recruiter relevance detected."


def _classify_heuristically(
    msg: RecruiterMessage,
    candidate_name: str,
    candidate_portfolio: str,
    candidate_github: str,
    proposed_slots: List[Dict[str, Any]],
    attachment_pkg: Dict[str, Any],
    thread_messages: List[RecruiterMessage],
    candidate_projects: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Classify into the 8 recruiter categories, score urgency, and draft natural grounded reply."""
    text = f"{msg.subject} {msg.body}".lower()
    cv_title = attachment_pkg.get("attached_cv_title")
    cv_file = attachment_pkg.get("attached_cv_filename")
    portfolio_links = attachment_pkg.get("attached_portfolio_links", [])

    if any(k in text for k in ("job offer", "pleased to offer", "offer letter", "compensation package", "salary offer", "extend an offer")):
        classification = "job_offer"
    elif any(k in text for k in ("interview", "schedule a call", "availability", "time slot", "meet with", "zoom call", "google meet")):
        classification = "interview_invite"
    elif any(k in text for k in ("coding challenge", "technical assessment", "take-home", "hackerrank", "codility", "test link", "assessment")):
        classification = "technical_assessment"
    elif any(k in text for k in ("send your cv", "updated cv", "latest cv", "resume", "portfolio", "github", "work samples")):
        classification = "cv_portfolio_request"
    elif any(k in text for k in ("thank you for applying", "application received", "we received your application", "successfully submitted")):
        classification = "application_confirmation"
    elif any(k in text for k in ("unfortunately", "not moving forward", "other candidates", "regret to inform", "position has been filled")):
        classification = "rejection"
    elif any(k in text for k in ("following up", "checking in", "still interested", "status update", "please confirm")):
        classification = "follow_up_needed"
    else:
        classification = "recruiter_inquiry"

    if classification in ("job_offer", "interview_invite") or any(
        u in text for u in ("urgent", "asap", "tomorrow", "within 24 hours", "today", "deadline")
    ):
        urgency = "urgent"
    elif classification in ("technical_assessment", "cv_portfolio_request", "recruiter_inquiry"):
        urgency = "high"
    elif classification in ("follow_up_needed", "rejection"):
        urgency = "normal"
    else:
        urgency = "low"

    followup_map = {
        "interview_invite": 3,
        "technical_assessment": 2,
        "recruiter_inquiry": 4,
        "cv_portfolio_request": 4,
        "follow_up_needed": 3,
        "job_offer": 1,
        "application_confirmation": 7,
        "rejection": None,
    }
    suggested_followup_days = followup_map.get(classification)

    sender = msg.sender_name or "Hiring Team"
    thread_count = len(thread_messages)
    thread_summary = (
        f"Conversation thread has {thread_count} message(s); latest from {sender}: '{msg.subject}'."
    )

    attachment_lines = ""
    if cv_title or portfolio_links or candidate_portfolio or candidate_github:
        parts = []
        if cv_title:
            parts.append(f"- Attached CV: {cv_title} ({cv_file})")
        if candidate_portfolio:
            parts.append(f"- Portfolio: {candidate_portfolio}")
        if candidate_github:
            parts.append(f"- GitHub: {candidate_github}")
        if parts:
            attachment_lines = "\n\n" + "\n".join(parts)

    proj_note = (
        f" (such as {', '.join(candidate_projects[:3])})"
        if candidate_projects
        else ""
    )

    if classification == "interview_invite":
        slot_lines = (
            "\n".join(f"- {s['label']}" for s in proposed_slots[:3])
            or "- Weekday mornings/afternoons (flexible)"
        )
        draft = (
            f"Hi {sender},\n\n"
            f"Thank you for reaching out regarding {msg.subject}! I would be excited to speak with your team.\n\n"
            f"Based on my calendar, here are a few available interview time slots:\n{slot_lines}"
            f"{attachment_lines}\n\n"
            f"Please let me know which option works best for you.\n\n"
            f"Best regards,\n{candidate_name}"
        )
    elif classification == "job_offer":
        draft = (
            f"Hi {sender},\n\n"
            f"Thank you very much for sharing the offer details for {msg.subject}! "
            f"I appreciate the opportunity and am carefully reviewing the details. "
            f"I will get back to you shortly with my response.\n\n"
            f"Warm regards,\n{candidate_name}"
        )
    elif classification == "technical_assessment":
        draft = (
            f"Hi {sender},\n\n"
            f"Thank you for sending over the technical assessment details. I have reviewed the "
            f"instructions and will complete and submit it ahead of the deadline.\n\n"
            f"Best regards,\n{candidate_name}"
        )
    elif classification == "cv_portfolio_request":
        draft = (
            f"Hi {sender},\n\n"
            f"Thank you for your interest! Please find my updated CV along with my portfolio "
            f"and project details below:"
            f"{attachment_lines}\n\n"
            f"I would be happy to walk through my recent work{proj_note}.\n\n"
            f"Best regards,\n{candidate_name}"
        )
    elif classification == "application_confirmation":
        draft = (
            f"Thank you for confirming receipt of my application for {msg.subject}. "
            f"I look forward to hearing from your team.\n\nBest regards,\n{candidate_name}"
        )
    elif classification == "rejection":
        draft = (
            f"Hi {sender},\n\n"
            f"Thank you for the update and for taking the time to review my application. "
            f"I appreciate your consideration and hope we can stay connected for future opportunities.\n\n"
            f"Best regards,\n{candidate_name}"
        )
    else:
        draft = (
            f"Hi {sender},\n\n"
            f"Thank you for getting in touch regarding {msg.subject}. I remain very interested in the opportunity "
            f"and would be glad to share any further details about my experience and projects{proj_note}."
            f"{attachment_lines}\n\n"
            f"Best regards,\n{candidate_name}"
        )

    is_routine = classification == "application_confirmation" and not any(
        s in text for s in ("salary", "offer", "interview", "availability")
    )

    return {
        "classification": classification,
        "urgency": urgency,
        "thread_summary": thread_summary,
        "ai_reasoning": f"Classified as '{classification}' ({urgency} priority) from email context and thread history.",
        "suggested_followup_days": suggested_followup_days,
        "draft_reply": draft,
        "is_routine_auto_eligible": is_routine,
    }


def _build_thread_context(
    db: Session, msg: RecruiterMessage, gmail: GmailClient
) -> List[Dict[str, str]]:
    """Combine local DB thread history and live Gmail thread messages for the user."""
    db_thread = get_thread_history(db, msg.id, user_id=msg.user_id)
    context: List[Dict[str, str]] = [
        {
            "direction": m.direction,
            "sender": m.sender_email,
            "subject": m.subject,
            "body": m.body[:1500],
        }
        for m in db_thread
    ]
    if msg.gmail_thread_id and gmail.is_configured:
        live_msgs = gmail.fetch_thread_messages(msg.gmail_thread_id)
        seen_ids = {m.gmail_message_id for m in db_thread if m.gmail_message_id}
        for lm in live_msgs:
            if lm.get("gmail_message_id") not in seen_ids:
                context.append(
                    {
                        "direction": lm.get("direction", "inbound"),
                        "sender": lm.get("sender_email", ""),
                        "subject": lm.get("subject", ""),
                        "body": (lm.get("body") or "")[:1500],
                    }
                )
    return context


def process_recruiter_message(
    db: Session,
    message_id: int,
    proposed_slots: Optional[List[Dict[str, Any]]] = None,
    list_unsubscribe: str = "",
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Optional[RecruiterMessage]:
    """Run full per-user Email Intelligence on a message without crossing tenant boundaries."""
    q = db.query(RecruiterMessage).filter(RecruiterMessage.id == message_id)
    if user_id is not None:
        q = q.filter(RecruiterMessage.user_id == user_id)
    msg = q.first()
    if msg is None:
        return None

    uid = msg.user_id
    is_relevant, relevance_reason = evaluate_job_relevance(
        msg, list_unsubscribe=list_unsubscribe
    )
    if not is_relevant:
        return save_draft_reply(
            db=db,
            message_id=msg.id,
            classification="ignored_non_job",
            draft_reply="",
            is_job_related=False,
            relevance_reason=relevance_reason,
            urgency="low",
            requires_attention=False,
            user_id=uid,
        )

    profile = get_active_profile(db, user_id=uid)
    linked_app = (
        db.query(Application)
        .filter(Application.id == msg.application_id, Application.user_id == uid)
        .first()
        if msg.application_id
        else None
    )
    gmail = get_user_gmail_client(db, uid)
    thread_history_db = get_thread_history(db, msg.id, user_id=uid)
    thread_context = _build_thread_context(db, msg, gmail)

    attachment_pkg = prepare_recruiter_attachment_package(
        db, subject=msg.subject, body=msg.body, application=linked_app, user_id=uid
    )

    text_lower = f"{msg.subject} {msg.body}".lower()
    needs_slots = any(
        k in text_lower
        for k in ("interview", "schedule", "availability", "time slot", "chat", "call")
    )
    slots = proposed_slots
    if needs_slots and not slots:
        slots = propose_interview_slots(
            db, days_ahead=5, max_slots=4, workflow_run_id=workflow_run_id, user_id=uid
        ).get("slots", [])
    elif slots is None:
        slots = []

    gh_url = f"https://github.com/{profile.github_username}" if profile.github_username else ""
    project_names = [
        p.get("name", "") for p in (profile.projects or []) if p.get("name")
    ]
    fallback = lambda: _classify_heuristically(
        msg,
        profile.full_name,
        profile.portfolio_url,
        gh_url,
        slots,
        attachment_pkg,
        thread_history_db,
        candidate_projects=project_names,
    )

    llm = get_llm_client()
    if llm.is_configured:
        system_prompt = (
            f"You are {profile.full_name}'s Email Intelligence & Recruiter Communication Assistant. "
            "Analyze the complete email thread and classify the latest message into one of: "
            "interview_invite, application_confirmation, recruiter_inquiry, technical_assessment, "
            "rejection, job_offer, follow_up_needed, cv_portfolio_request. "
            f"Write a natural, human-sounding, concise reply grounded strictly in {profile.full_name}'s verified profile. "
            "NEVER fabricate skills or experience, NEVER accept offers, and NEVER confirm interview times "
            "outside the provided calendar slots. "
            "Return JSON with keys: classification, urgency (urgent|high|normal|low), "
            "thread_summary, ai_reasoning, suggested_followup_days (int or null), draft_reply."
        )
        user_prompt = json.dumps(
            {
                "candidate_profile": json.loads(format_profile_for_prompt(profile)),
                "thread_history": thread_context,
                "latest_message": {
                    "sender": f"{msg.sender_name} <{msg.sender_email}>",
                    "subject": msg.subject,
                    "body": msg.body[:4000],
                },
                "available_calendar_slots": slots,
                "prepared_cv_and_portfolio": attachment_pkg,
            },
            ensure_ascii=False,
        )
        ai_res = llm.chat_json(system_prompt, user_prompt, fallback)
        base = fallback()
        allowed_cats = {
            "interview_invite",
            "application_confirmation",
            "recruiter_inquiry",
            "technical_assessment",
            "rejection",
            "job_offer",
            "follow_up_needed",
            "cv_portfolio_request",
        }
        ai_cat = str(ai_res.get("classification") or "").strip().lower()
        if (
            ai_cat not in allowed_cats
            or (base["classification"] != "recruiter_inquiry" and ai_cat != base["classification"])
            or (
                base["classification"] == "recruiter_inquiry"
                and ai_cat in {"application_confirmation", "rejection"}
            )
        ):
            classification = base["classification"]
        else:
            classification = ai_cat

        urgency_rank = {"low": 0, "normal": 1, "high": 2, "urgent": 3}
        ai_urg = str(ai_res.get("urgency") or "").strip().lower()
        base_urg = base["urgency"]
        if classification == "application_confirmation":
            urgency = "low"
        elif ai_urg not in urgency_rank or urgency_rank[ai_urg] < urgency_rank[base_urg]:
            urgency = base_urg
        else:
            urgency = ai_urg

        thread_summary = ai_res.get("thread_summary") or base["thread_summary"]
        ai_reasoning = ai_res.get("ai_reasoning") or base["ai_reasoning"]
        suggested_followup_days = ai_res.get(
            "suggested_followup_days", base["suggested_followup_days"]
        )
        draft_reply = ai_res.get("draft_reply") or base["draft_reply"]
        is_routine = base["is_routine_auto_eligible"] and classification == "application_confirmation"
    else:
        base = fallback()
        classification = base["classification"]
        urgency = base["urgency"]
        thread_summary = base["thread_summary"]
        ai_reasoning = base["ai_reasoning"]
        suggested_followup_days = base["suggested_followup_days"]
        draft_reply = base["draft_reply"]
        is_routine = base["is_routine_auto_eligible"]

    grounding = verify_grounded_content(draft_reply, profile)
    if not grounding["grounded"]:
        logger.warning("Grounding check flagged reply for message #%s; reverting to safe fallback.", msg.id)
        draft_reply = fallback()["draft_reply"]

    updated = save_draft_reply(
        db=db,
        message_id=msg.id,
        classification=classification,
        draft_reply=draft_reply,
        proposed_slots=slots if classification == "interview_invite" else [],
        requested_documents=attachment_pkg.get("requested_documents", []),
        attached_cv_id=attachment_pkg.get("attached_cv_id"),
        attached_portfolio_links=attachment_pkg.get("attached_portfolio_links", []),
        is_job_related=True,
        relevance_reason=relevance_reason,
        urgency=urgency,
        requires_attention=(classification != "application_confirmation"),
        thread_summary=thread_summary,
        ai_reasoning=ai_reasoning,
        suggested_followup_days=suggested_followup_days,
        is_routine_auto_eligible=is_routine,
        user_id=uid,
    )

    if classification == "interview_invite" and linked_app:
        create_interview(
            db=db,
            application_id=linked_app.id,
            job_id=linked_app.job_id,
            title=f"Interview Invite: {msg.subject}",
            interviewer_name=msg.sender_name,
            interviewer_email=msg.sender_email,
            proposed_slots=slots,
            status="proposed",
            notes="Auto-created by Email Intelligence Agent from recruiter interview invite.",
            user_id=uid,
        )

    # Reliably synchronize application status from linked recruiter emails
    status_map = {
        "interview_invite": "interviewing",
        "technical_assessment": "assessment",
        "rejection": "rejected",
        "job_offer": "offer",
    }
    target_status = status_map.get(classification)
    if linked_app and target_status and linked_app.status != target_status:
        # Never regress an offer or accepted state due to an older/ambiguous email
        if not (linked_app.status == "offer" and target_status != "offer"):
            from services.application_service import update_application_status

            update_application_status(
                db,
                application_id=linked_app.id,
                status=target_status,
                notes=f"Auto-updated from recruiter email #{msg.id} ({classification}).",
                user_id=uid,
            )

    if updated and is_routine and updated.status != "sent":
        from database.models import AutomationRule

        settings = get_settings()
        email_rule = (
            db.query(AutomationRule)
            .filter(
                AutomationRule.user_id == uid,
                AutomationRule.rule_name == "auto_reply_routine_emails",
            )
            .first()
        )
        email_mode = str((email_rule.config or {}).get("email_mode") or "approve_before_sending").lower() if email_rule else "approve_before_sending"
        permitted, _ = is_auto_action_permitted(
            db, "auto_reply_routine_emails", source="gmail", user_id=uid
        )
        if email_mode != "draft_only" and (
            settings.email_auto_send_routine or (email_mode == "controlled_auto_send" and permitted)
        ):
            if not gmail.is_configured:
                log_activity(
                    db,
                    agent_name="CommunicationAgent",
                    action="auto_send_skipped_unconnected_gmail",
                    status="warning",
                    entity_type="message",
                    entity_id=updated.id,
                    summary="Skipped auto-send because Gmail OAuth is not connected; reply kept as draft.",
                    workflow_run_id=workflow_run_id,
                    user_id=uid,
                )
                db.commit()
            else:
                try:
                    updated = approve_and_send_reply(
                        db,
                        message_id=updated.id,
                        send_callback=gmail.send_reply,
                        auto_triggered=True,
                        user_id=uid,
                    )
                except SafetyPolicyError as exc:
                    logger.info("Controlled auto-send skipped for message #%s: %s", updated.id, exc)

    return updated


def sync_and_process_inbox(
    db: Session,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Fetch user's emails from Gmail (when connected), filter noise, and draft replies."""
    uid = resolve_user_id(db, user_id)
    gmail = get_user_gmail_client(db, uid)
    fetch_res = gmail.fetch_recruiter_messages()

    new_ids: List[int] = []
    ignored_ids: List[int] = []
    interview_invite_ids: List[int] = []

    for item in fetch_res.get("messages", []):
        unsub = item.pop("list_unsubscribe", "")
        item.pop("label_ids", None)
        msg, created = ingest_message(db, item, user_id=uid)
        if created or msg.status == "received":
            processed = process_recruiter_message(
                db,
                msg.id,
                list_unsubscribe=unsub,
                workflow_run_id=workflow_run_id,
                user_id=uid,
            )
            if processed and not processed.is_job_related:
                ignored_ids.append(processed.id)
            else:
                new_ids.append(msg.id)
                if processed and processed.classification == "interview_invite":
                    interview_invite_ids.append(processed.id)

    pending_received = (
        db.query(RecruiterMessage)
        .filter(
            RecruiterMessage.user_id == uid,
            RecruiterMessage.status == "received",
        )
        .all()
    )
    for msg in pending_received:
        if msg.id not in new_ids and msg.id not in ignored_ids:
            processed = process_recruiter_message(
                db, msg.id, workflow_run_id=workflow_run_id, user_id=uid
            )
            if processed and not processed.is_job_related:
                ignored_ids.append(processed.id)
            else:
                new_ids.append(msg.id)
                if processed and processed.classification == "interview_invite":
                    interview_invite_ids.append(processed.id)

    log_activity(
        db,
        agent_name="CommunicationAgent",
        action="sync_and_process_inbox",
        summary=(
            f"Inbox sync ({fetch_res.get('mode')}): processed {len(new_ids)} job-related emails "
            f"({len(interview_invite_ids)} interview invites, {len(ignored_ids)} non-job ignored)."
        ),
        workflow_run_id=workflow_run_id,
        user_id=uid,
    )
    db.commit()

    return {
        "mode": fetch_res.get("mode"),
        "note": fetch_res.get("note", ""),
        "processed_message_ids": new_ids,
        "ignored_non_job_ids": ignored_ids,
        "interview_invite_message_ids": interview_invite_ids,
    }
