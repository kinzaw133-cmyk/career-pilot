"""Per-user recruiter messages inbox, Gmail OAuth status, threads, and authorized replies."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import (
    ConfirmInterviewSlotRequest,
    InterviewResponse,
    MessageApproveSendRequest,
    MessageIngestRequest,
    MessageResponse,
)
from database.models import User
from database.session import get_db
from services.communication_service import (
    DuplicateReplyError,
    approve_and_send_reply,
    confirm_interview_from_message,
    dismiss_message,
    get_thread_history,
    ingest_message,
    list_messages,
)
from services.oauth_service import (
    get_google_connection_status,
    get_user_gmail_client,
)
from services.safety_service import SafetyPolicyError

router = APIRouter(prefix="/api/messages", tags=["Recruiter Messages & Email Intelligence"])


@router.get("", response_model=List[MessageResponse])
def get_messages(
    status: Optional[str] = Query(default=None),
    classification: Optional[str] = Query(default=None),
    job_related_only: Optional[bool] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[MessageResponse]:
    """List current_user's email messages filtered by status, classification, or relevance."""
    msgs = list_messages(
        db,
        status=status,
        classification=classification,
        job_related_only=job_related_only,
        limit=limit,
        user_id=current_user.id,
    )
    return [MessageResponse.model_validate(m) for m in msgs]


@router.get("/oauth-status")
def gmail_oauth_status(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Return per-user Gmail OAuth 2.0 readiness and connected account status."""
    gmail = get_user_gmail_client(db, current_user.id)
    oauth_info = get_google_connection_status(db, current_user.id)
    status = gmail.get_oauth_status()
    status["user_oauth_connected"] = oauth_info["connected"]
    if oauth_info["account_email"] and not status.get("connected_email"):
        status["connected_email"] = oauth_info["account_email"]
    return status


@router.get("/{message_id}/thread", response_model=List[MessageResponse])
def get_message_thread(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[MessageResponse]:
    """Retrieve chronological conversation history for a user message's thread."""
    history = get_thread_history(db, message_id, user_id=current_user.id)
    if not history:
        raise HTTPException(status_code=404, detail=f"Message #{message_id} not found.")
    return [MessageResponse.model_validate(m) for m in history]


@router.post("/ingest", response_model=MessageResponse, status_code=201)
def ingest_recruiter_message(
    payload: MessageIngestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Ingest an email for current_user, running Email Intelligence classification and drafting."""
    data = payload.model_dump()
    list_unsub = data.pop("list_unsubscribe", "")
    auto_draft = data.pop("auto_draft", True)
    msg, _ = ingest_message(db, data, user_id=current_user.id)
    if auto_draft:
        from agents.communication_agent import process_recruiter_message

        msg = process_recruiter_message(
            db, msg.id, list_unsubscribe=list_unsub, user_id=current_user.id
        )
    return MessageResponse.model_validate(msg)


@router.post("/sync")
def sync_inbox(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Sync recruiter messages from current_user's Gmail with Email Intelligence."""
    from agents.communication_agent import sync_and_process_inbox

    return sync_and_process_inbox(db, user_id=current_user.id)


@router.post("/{message_id}/draft-reply", response_model=MessageResponse)
def draft_reply(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Generate/regenerate a conversation-aware AI draft reply and attachment check."""
    from agents.communication_agent import process_recruiter_message

    msg = process_recruiter_message(db, message_id, user_id=current_user.id)
    if msg is None:
        raise HTTPException(status_code=404, detail=f"Message #{message_id} not found.")
    return MessageResponse.model_validate(msg)


@router.post("/{message_id}/create-gmail-draft")
def create_gmail_draft_endpoint(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Save the approved/drafted reply into the user's Gmail Drafts folder."""
    msg = next(
        (m for m in list_messages(db, limit=200, user_id=current_user.id) if m.id == message_id),
        None,
    )
    if msg is None:
        raise HTTPException(status_code=404, detail=f"Message #{message_id} not found.")
    gmail = get_user_gmail_client(db, current_user.id)
    subject = msg.subject if msg.subject.lower().startswith("re:") else f"Re: {msg.subject}"
    attachment_path = msg.attached_cv.stored_path if msg.attached_cv else None
    return gmail.create_draft(
        to_email=msg.sender_email,
        subject=subject,
        body=msg.draft_reply,
        thread_id=msg.gmail_thread_id,
        in_reply_to=msg.rfc_message_id,
        attachment_path=attachment_path,
    )


@router.post("/{message_id}/approve-send", response_model=MessageResponse)
def approve_send_message(
    message_id: int,
    payload: MessageApproveSendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Authorize and send a recruiter reply via current_user's Gmail."""
    gmail = get_user_gmail_client(db, current_user.id)
    send_cb = gmail.send_reply if gmail.is_configured else None

    try:
        msg = approve_and_send_reply(
            db,
            message_id=message_id,
            edited_reply=payload.edited_reply,
            send_callback=send_cb,
            attach_cv=payload.attach_cv,
            user_id=current_user.id,
        )
    except DuplicateReplyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SafetyPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if msg is None:
        raise HTTPException(status_code=404, detail=f"Message #{message_id} not found.")
    return MessageResponse.model_validate(msg)


@router.post("/{message_id}/confirm-interview")
def confirm_interview_slot(
    message_id: int,
    payload: ConfirmInterviewSlotRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Check calendar conflicts and confirm an interview slot from a recruiter invite."""
    try:
        result = confirm_interview_from_message(
            db=db,
            message_id=message_id,
            slot_start=payload.slot_start,
            slot_end=payload.slot_end,
            meeting_link=payload.meeting_link,
            sync_to_calendar=payload.sync_to_calendar,
            user_id=current_user.id,
        )
    except SafetyPolicyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {
        "interview": InterviewResponse.model_validate(result["interview"]),
        "calendar_synced": result["calendar_synced"],
    }


@router.post("/{message_id}/dismiss", response_model=MessageResponse)
def dismiss_recruiter_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Dismiss/ignore a user's recruiter message."""
    msg = dismiss_message(db, message_id, user_id=current_user.id)
    if msg is None:
        raise HTTPException(status_code=404, detail=f"Message #{message_id} not found.")
    return MessageResponse.model_validate(msg)
