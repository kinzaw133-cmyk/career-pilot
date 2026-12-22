"""Per-user email notification alert endpoints for urgent and high-priority updates."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import EmailNotificationResponse
from database.models import User
from database.session import get_db
from services.notification_service import (
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("", response_model=List[EmailNotificationResponse])
def get_notifications(
    unread_only: bool = Query(default=False),
    priority: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[EmailNotificationResponse]:
    """List current_user's important and urgent recruiter email notifications."""
    items = list_notifications(
        db,
        unread_only=unread_only,
        priority=priority,
        limit=limit,
        user_id=current_user.id,
    )
    return [EmailNotificationResponse.model_validate(n) for n in items]


@router.post("/{notification_id}/read", response_model=EmailNotificationResponse)
def mark_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmailNotificationResponse:
    """Mark a single notification owned by current_user as read."""
    notif = mark_notification_read(db, notification_id, user_id=current_user.id)
    if notif is None:
        raise HTTPException(
            status_code=404, detail=f"Notification #{notification_id} not found."
        )
    return EmailNotificationResponse.model_validate(notif)


@router.post("/mark-all-read")
def mark_all_read(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Mark all unread email notifications for current_user as read."""
    count = mark_all_notifications_read(db, user_id=current_user.id)
    return {"marked_read": count}


@router.get("/preferences")
def get_notification_preferences(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Return per-user smart notification preferences."""
    from services.profile_service import get_active_profile

    profile = get_active_profile(db, user_id=current_user.id)
    defaults = {
        "high_match_jobs": True,
        "new_applications": True,
        "successful_submissions": True,
        "recruiter_responses": True,
        "interviews": True,
        "assessments": True,
        "followup_deadlines": True,
        "application_failures": True,
    }
    saved = dict((profile.preferences or {}).get("notification_prefs") or {})
    defaults.update({k: bool(v) for k, v in saved.items() if k in defaults})
    return defaults


@router.put("/preferences")
def update_notification_preferences(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Update per-user smart notification preferences cleanly."""
    from services.profile_service import get_active_profile

    profile = get_active_profile(db, user_id=current_user.id)
    allowed = {
        "high_match_jobs",
        "new_applications",
        "successful_submissions",
        "recruiter_responses",
        "interviews",
        "assessments",
        "followup_deadlines",
        "application_failures",
    }
    prefs = dict(profile.preferences or {})
    notif_prefs = dict(prefs.get("notification_prefs") or {})
    for k, v in payload.items():
        if k in allowed:
            notif_prefs[k] = bool(v)
    prefs["notification_prefs"] = notif_prefs
    profile.preferences = prefs
    db.add(profile)
    db.commit()
    return {k: bool(notif_prefs.get(k, True)) for k in sorted(allowed)}
