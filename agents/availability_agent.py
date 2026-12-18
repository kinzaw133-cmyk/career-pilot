"""Availability Agent: checks per-user Google Calendar and interviews to propose open slots."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import Interview
from services.audit_service import log_activity
from services.oauth_service import get_user_calendar_client
from services.profile_service import get_active_profile


def propose_interview_slots(
    db: Session,
    days_ahead: int = 5,
    max_slots: int = 4,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute conflict-free interview slots using user's Google Calendar and DB interviews."""
    settings = get_settings()
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    prefs = (profile.preferences or {}).get("interview_availability", {})

    timezone_name = prefs.get("timezone", settings.user_timezone)
    working_days = prefs.get(
        "working_days", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    )
    start_hour = int(prefs.get("start_hour", 10))
    end_hour = int(prefs.get("end_hour", 18))
    slot_minutes = int(prefs.get("slot_duration_minutes", 45))

    scheduled_interviews = (
        db.query(Interview)
        .filter(
            Interview.user_id == uid,
            Interview.status == "scheduled",
            Interview.scheduled_start.isnot(None),
            Interview.scheduled_end.isnot(None),
        )
        .all()
    )
    local_busy: List[Tuple[datetime, datetime]] = [
        (iv.scheduled_start, iv.scheduled_end)
        for iv in scheduled_interviews
        if iv.scheduled_start and iv.scheduled_end
    ]

    cal_client = get_user_calendar_client(db, uid)
    availability = cal_client.find_available_slots(
        days_ahead=days_ahead,
        slot_minutes=slot_minutes,
        start_hour=start_hour,
        end_hour=end_hour,
        timezone_name=timezone_name,
        working_days=working_days,
        local_busy_intervals=local_busy,
        max_slots=max_slots,
    )

    log_activity(
        db,
        agent_name="AvailabilityAgent",
        action="propose_interview_slots",
        summary=(
            f"Generated {len(availability['slots'])} conflict-free slots "
            f"({availability['source']}, tz={timezone_name})."
        ),
        workflow_run_id=workflow_run_id,
        user_id=uid,
    )
    db.commit()
    return availability
