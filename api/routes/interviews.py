"""Per-user interview scheduling and Google Calendar availability endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import (
    InterviewCreateRequest,
    InterviewResponse,
    InterviewUpdateRequest,
)
from database.models import Application, User
from database.session import get_db
from services.interview_service import (
    create_interview,
    list_interviews,
    update_interview,
)
from services.oauth_service import get_user_calendar_client

router = APIRouter(prefix="/api/interviews", tags=["Interviews & Availability"])


@router.get("", response_model=List[InterviewResponse])
def get_interviews(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[InterviewResponse]:
    """List proposed and scheduled interviews for current_user."""
    items = list_interviews(db, status=status, limit=limit, user_id=current_user.id)
    return [InterviewResponse.model_validate(item) for item in items]


@router.get("/availability")
def get_availability(
    days_ahead: int = Query(default=5, ge=1, le=14),
    slot_count: int = Query(default=4, ge=1, le=10),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Query Availability Agent + current_user's Google Calendar for open interview slots."""
    try:
        from agents.availability_agent import propose_interview_slots
    except ImportError as exc:
        raise HTTPException(
            status_code=501, detail=f"AvailabilityAgent not available yet: {exc}"
        ) from exc

    return propose_interview_slots(
        db=db, days_ahead=days_ahead, max_slots=slot_count, user_id=current_user.id
    )


@router.post("", response_model=InterviewResponse, status_code=201)
def create_interview_endpoint(
    payload: InterviewCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InterviewResponse:
    """Create a proposed or scheduled interview owned by current_user."""
    owned_app = (
        db.query(Application)
        .filter(
            Application.id == payload.application_id,
            Application.user_id == current_user.id,
        )
        .first()
    )
    if owned_app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{payload.application_id} not found."
        )
    if owned_app.job_id != payload.job_id:
        raise HTTPException(
            status_code=400,
            detail=f"Job #{payload.job_id} does not match application #{payload.application_id}.",
        )

    calendar_event_id = None
    if payload.sync_to_calendar and payload.scheduled_start and payload.scheduled_end:
        try:
            cal = get_user_calendar_client(db, current_user.id)
            if cal.is_configured:
                created_evt = cal.create_event(
                    summary=payload.title,
                    start_dt=payload.scheduled_start,
                    end_dt=payload.scheduled_end,
                    description=payload.notes,
                    attendee_email=payload.interviewer_email or None,
                )
                calendar_event_id = created_evt.get("event_id")
        except ImportError:
            pass

    interview = create_interview(
        db=db,
        application_id=payload.application_id,
        job_id=payload.job_id,
        title=payload.title,
        interviewer_name=payload.interviewer_name,
        interviewer_email=payload.interviewer_email,
        meeting_link=payload.meeting_link,
        scheduled_start=payload.scheduled_start,
        scheduled_end=payload.scheduled_end,
        timezone_str=payload.timezone,
        proposed_slots=payload.proposed_slots,
        calendar_event_id=calendar_event_id,
        status=payload.status,
        notes=payload.notes,
        user_id=current_user.id,
    )
    return InterviewResponse.model_validate(interview)


@router.get("/prep/{job_id}")
def get_interview_prep_endpoint(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Build grounded technical & behavioral interview prep kit + progress for a job."""
    from agents.interview_intelligence_agent import build_interview_prep_kit

    res = build_interview_prep_kit(db=db, job_id=job_id, user_id=current_user.id)
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Job not found."))
    return res


@router.post("/prep/{job_id}/evaluate")
def evaluate_mock_interview_endpoint(
    job_id: int,
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Evaluate a mock interview practice answer with grounded feedback and persist progress."""
    from agents.interview_intelligence_agent import evaluate_mock_answer

    res = evaluate_mock_answer(
        db=db,
        job_id=job_id,
        question_id=str(payload.get("question_id") or "custom"),
        question=str(payload.get("question") or ""),
        user_answer=str(payload.get("user_answer") or ""),
        user_id=current_user.id,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Job not found."))
    return res


@router.patch("/{interview_id}", response_model=InterviewResponse)
def patch_interview(
    interview_id: int,
    payload: InterviewUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InterviewResponse:
    """Update interview details or status owned by current_user."""
    interview = update_interview(
        db,
        interview_id,
        payload.model_dump(exclude_unset=True),
        user_id=current_user.id,
    )
    if interview is None:
        raise HTTPException(
            status_code=404, detail=f"Interview #{interview_id} not found."
        )
    return InterviewResponse.model_validate(interview)
