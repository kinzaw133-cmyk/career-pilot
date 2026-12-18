"""Per-user follow-up tracking, scanning, approval, and sending endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import FollowUpApproveSendRequest, FollowUpResponse
from database.models import User
from database.session import get_db
from services.followup_service import (
    approve_and_send_followup,
    dismiss_followup,
    list_followups,
)
from services.oauth_service import get_user_gmail_client
from services.safety_service import SafetyPolicyError

router = APIRouter(prefix="/api/followups", tags=["Follow-Ups"])


@router.get("", response_model=List[FollowUpResponse])
def get_followups(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[FollowUpResponse]:
    """List pending and historical follow-up reminders for current_user."""
    items = list_followups(db, status=status, limit=limit, user_id=current_user.id)
    return [FollowUpResponse.model_validate(item) for item in items]


@router.post("/scan")
def scan_followups(
    after_days: Optional[int] = Query(default=None, ge=0, le=60),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Trigger the Follow-up Agent to detect stale submitted applications for current_user."""
    try:
        from agents.followup_agent import scan_and_prepare_followups
    except ImportError as exc:
        raise HTTPException(
            status_code=501, detail=f"FollowUpAgent not available yet: {exc}"
        ) from exc

    return scan_and_prepare_followups(db, after_days=after_days, user_id=current_user.id)


@router.post("/{followup_id}/approve-send", response_model=FollowUpResponse)
def approve_send_followup(
    followup_id: int,
    payload: FollowUpApproveSendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FollowUpResponse:
    """Authorize and send (or record) a follow-up message for current_user."""
    send_cb = None
    try:
        gmail = get_user_gmail_client(db, current_user.id)
        if gmail.is_configured:
            send_cb = gmail.send_reply
    except ImportError:
        pass

    try:
        followup = approve_and_send_followup(
            db,
            followup_id=followup_id,
            edited_message=payload.edited_message,
            recipient_email=payload.recipient_email,
            send_callback=send_cb,
            user_id=current_user.id,
        )
    except SafetyPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if followup is None:
        raise HTTPException(
            status_code=404, detail=f"Follow-up #{followup_id} not found."
        )
    return FollowUpResponse.model_validate(followup)


@router.post("/{followup_id}/dismiss", response_model=FollowUpResponse)
def dismiss_followup_endpoint(
    followup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FollowUpResponse:
    """Dismiss a user's follow-up reminder."""
    followup = dismiss_followup(db, followup_id, user_id=current_user.id)
    if followup is None:
        raise HTTPException(
            status_code=404, detail=f"Follow-up #{followup_id} not found."
        )
    return FollowUpResponse.model_validate(followup)
