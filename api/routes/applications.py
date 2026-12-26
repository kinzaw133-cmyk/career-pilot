"""Per-user application drafting, approval, CV selection, PDF downloads, and tracking endpoints."""

import re
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.rate_limit import rate_limit_dependency
from api.schemas import (
    ApplicationApproveRequest,
    ApplicationPrepareRequest,
    ApplicationRejectRequest,
    ApplicationResponse,
    ApplicationSelectCVRequest,
    ApplicationStatusUpdateRequest,
    ApplicationSubmitRequest,
    CustomCVPreviewRequest,
    CustomCVPreviewResponse,
    FollowUpResponse,
    InterviewResponse,
    MessageResponse,
)
from database.models import User
from database.session import get_db
from services.application_service import (
    approve_application,
    get_application_detail,
    list_applications,
    reject_application,
    select_application_cv,
    submit_application,
    update_application_status,
)
from services.communication_service import get_application_communication_history
from services.job_service import get_job_detail
from services.pdf_service import render_text_to_pdf_bytes
from services.safety_service import DuplicateApplicationError, SafetyPolicyError

router = APIRouter(prefix="/api/applications", tags=["Applications"])


def _safe_filename(value: str, fallback: str = "document") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (value or "").strip()).strip("_")
    return cleaned[:60] or fallback


@router.get("", response_model=List[ApplicationResponse])
def get_applications(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ApplicationResponse]:
    """List applications for current_user ordered by newest first."""
    apps = list_applications(
        db, status=status, limit=limit, offset=offset, user_id=current_user.id
    )
    return [ApplicationResponse.model_validate(a) for a in apps]


@router.get("/{application_id}", response_model=ApplicationResponse)
def get_application(
    application_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Retrieve a single application owned by current_user."""
    app = get_application_detail(db, application_id, user_id=current_user.id)
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return ApplicationResponse.model_validate(app)


@router.post(
    "/preview",
    response_model=CustomCVPreviewResponse,
    dependencies=[Depends(rate_limit_dependency("cv_preview", "ai_rate_limit_per_minute"))],
)
def preview_custom_cv(
    payload: CustomCVPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomCVPreviewResponse:
    """Preview job-specific tailored CV, cover letter, match breakdown & grounding check before saving."""
    detail = get_job_detail(db, payload.job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{payload.job_id} not found.")

    from agents.application_agent import preview_customized_application

    preview = preview_customized_application(
        db=db,
        job_id=payload.job_id,
        preferred_cv_id=payload.preferred_cv_id,
        role_category=payload.role_category,
        regenerate=payload.regenerate,
        screening_questions=payload.screening_questions,
        user_id=current_user.id,
    )
    return CustomCVPreviewResponse.model_validate(preview)


@router.post("/prepare", response_model=ApplicationResponse, status_code=201)
def prepare_application(
    payload: ApplicationPrepareRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Use Application Agent + CV & Portfolio Intelligence to draft tailored application."""
    detail = get_job_detail(db, payload.job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{payload.job_id} not found.")

    try:
        from agents.application_agent import prepare_application_for_job
    except ImportError as exc:
        raise HTTPException(
            status_code=501, detail=f"ApplicationAgent not available yet: {exc}"
        ) from exc

    try:
        app = prepare_application_for_job(
            db=db,
            job_id=payload.job_id,
            screening_questions=payload.screening_questions,
            preferred_cv_id=payload.preferred_cv_id,
            role_category=payload.role_category,
            submission_method=payload.submission_method,
            notes=payload.notes,
            user_id=current_user.id,
            customized_cv_markdown=payload.customized_cv_markdown,
            cover_letter=payload.cover_letter,
            application_answers=payload.application_answers,
        )
    except DuplicateApplicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return ApplicationResponse.model_validate(app)


@router.get("/{application_id}/download-cv-pdf")
def download_customized_cv_pdf(
    application_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Generate and download the customized CV for this application as a clean PDF."""
    app = get_application_detail(db, application_id, user_id=current_user.id)
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )

    candidate_name = app.profile.full_name if app.profile else current_user.full_name
    job_title = app.job.title if app.job else f"Application #{app.id}"
    company = app.job.company if app.job else ""
    subtitle = f"Tailored CV for {job_title}" + (f" at {company}" if company else "")

    pdf_bytes = render_text_to_pdf_bytes(
        title=f"{candidate_name} — Customized CV",
        subtitle=subtitle,
        body_markdown=app.customized_cv_markdown or "No customized CV content saved.",
    )
    fname = f"{_safe_filename(candidate_name)}_{_safe_filename(company or 'CV')}_CV.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/{application_id}/download-cover-letter-pdf")
def download_cover_letter_pdf(
    application_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Generate and download the customized cover letter as a clean PDF."""
    app = get_application_detail(db, application_id, user_id=current_user.id)
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )

    candidate_name = app.profile.full_name if app.profile else current_user.full_name
    job_title = app.job.title if app.job else f"Application #{app.id}"
    company = app.job.company if app.job else ""
    subtitle = f"Cover Letter — {job_title}" + (f" at {company}" if company else "")

    pdf_bytes = render_text_to_pdf_bytes(
        title=f"{candidate_name} — Cover Letter",
        subtitle=subtitle,
        body_markdown=app.cover_letter or "No cover letter content saved.",
    )
    fname = f"{_safe_filename(candidate_name)}_{_safe_filename(company or 'CoverLetter')}_CoverLetter.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.patch("/{application_id}/select-cv", response_model=ApplicationResponse)
def manual_select_cv(
    application_id: int,
    payload: ApplicationSelectCVRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Manually override which CV attachment is selected for current_user's application."""
    try:
        app = select_application_cv(
            db,
            application_id=application_id,
            cv_id=payload.cv_id,
            reason=payload.reason,
            user_id=current_user.id,
        )
    except SafetyPolicyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return ApplicationResponse.model_validate(app)


@router.post("/{application_id}/approve", response_model=ApplicationResponse)
def approve_app(
    application_id: int,
    payload: ApplicationApproveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Approve (and optionally edit) a pending application before submission."""
    try:
        app = approve_application(
            db,
            application_id=application_id,
            customized_cv_markdown=payload.customized_cv_markdown,
            cover_letter=payload.cover_letter,
            application_answers=payload.application_answers,
            selected_cv_id=payload.selected_cv_id,
            notes=payload.notes,
            user_id=current_user.id,
        )
    except SafetyPolicyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return ApplicationResponse.model_validate(app)


@router.post("/{application_id}/reject", response_model=ApplicationResponse)
def reject_app(
    application_id: int,
    payload: ApplicationRejectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Reject/withdraw a pending application draft."""
    app = reject_application(
        db,
        application_id=application_id,
        reason=payload.reason,
        user_id=current_user.id,
    )
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return ApplicationResponse.model_validate(app)


@router.post("/{application_id}/submit", response_model=ApplicationResponse)
def submit_app(
    application_id: int,
    payload: Optional[ApplicationSubmitRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Submit an approved application (enforces approval, duplicate, and outdated-CV checks)."""
    ack_outdated = payload.acknowledge_outdated_cv if payload else False
    try:
        app = submit_application(
            db,
            application_id=application_id,
            acknowledge_outdated_cv=ack_outdated,
            user_id=current_user.id,
        )
    except DuplicateApplicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SafetyPolicyError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return ApplicationResponse.model_validate(app)


@router.patch("/{application_id}/status", response_model=ApplicationResponse)
def patch_app_status(
    application_id: int,
    payload: ApplicationStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    """Update application tracking status (interviewing, offer, rejected, etc.)."""
    app = update_application_status(
        db,
        application_id=application_id,
        status=payload.status,
        notes=payload.notes,
        user_id=current_user.id,
    )
    if app is None:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return ApplicationResponse.model_validate(app)


@router.get("/{application_id}/communications")
def get_application_communications(
    application_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return full communication history for current_user's application."""
    history = get_application_communication_history(
        db, application_id, user_id=current_user.id
    )
    if not history:
        raise HTTPException(
            status_code=404, detail=f"Application #{application_id} not found."
        )
    return {
        "application": ApplicationResponse.model_validate(history["application"]),
        "messages": [MessageResponse.model_validate(m) for m in history["messages"]],
        "interviews": [InterviewResponse.model_validate(i) for i in history["interviews"]],
        "followups": [FollowUpResponse.model_validate(f) for f in history["followups"]],
    }


@router.post("/auto-apply/{job_id}")
def auto_apply_single_job(
    job_id: int,
    open_browser_preview: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Run the safe Auto-Apply Agent for a single job according to user's mode & rules."""
    detail = get_job_detail(db, job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")

    from agents.auto_apply_agent import run_auto_apply_for_job

    return run_auto_apply_for_job(
        db=db,
        job_id=job_id,
        user_id=current_user.id,
        open_browser_preview=open_browser_preview,
    )


@router.get("/answers/bank")
def list_answer_bank(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Return user's reusable application answer bank."""
    from agents.application_answer_agent import get_answer_bank

    return {"items": get_answer_bank(db, user_id=current_user.id)}


@router.post("/answers/bank")
def upsert_answer_bank_item(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Save or update a reusable answer in the user's answer bank."""
    from agents.application_answer_agent import save_answer_bank_entry

    question = str(payload.get("question") or "").strip()
    answer = str(payload.get("answer") or "").strip()
    if not question or not answer:
        raise HTTPException(status_code=400, detail="Both question and answer are required.")
    return save_answer_bank_entry(
        db,
        question=question,
        answer=answer,
        category=payload.get("category"),
        user_id=current_user.id,
    )


@router.post("/answers/generate")
def generate_answers_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Generate personalized, grounded answers from profile + reusable answer bank."""
    from agents.application_answer_agent import generate_application_answers

    questions = payload.get("questions") or []
    if not isinstance(questions, list) or not questions:
        raise HTTPException(status_code=400, detail="Provide a non-empty list of questions.")
    return generate_application_answers(
        db=db,
        questions=[str(q) for q in questions],
        job_id=payload.get("job_id"),
        use_answer_bank=bool(payload.get("use_answer_bank", True)),
        user_id=current_user.id,
    )


@router.delete("/data/purge")
def purge_user_application_data(
    confirm: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Explicit user privacy control: delete stored applications, messages, interviews, and follow-ups."""
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Pass confirm=true to permanently delete stored application data.",
        )
    from database.models import (
        Application,
        EmailNotification,
        FollowUp,
        Interview,
        RecruiterMessage,
    )
    from services.audit_service import log_activity

    uid = current_user.id
    deleted = {
        "notifications": db.query(EmailNotification).filter(EmailNotification.user_id == uid).delete(),
        "messages": db.query(RecruiterMessage).filter(RecruiterMessage.user_id == uid).delete(),
        "followups": db.query(FollowUp).filter(FollowUp.user_id == uid).delete(),
        "interviews": db.query(Interview).filter(Interview.user_id == uid).delete(),
        "applications": db.query(Application).filter(Application.user_id == uid).delete(),
    }
    log_activity(
        db,
        agent_name="PrivacyControl",
        action="purge_application_data",
        summary=f"User deleted stored application history: {deleted}",
        user_id=uid,
    )
    db.commit()
    return {"purged": True, "deleted_counts": deleted}
