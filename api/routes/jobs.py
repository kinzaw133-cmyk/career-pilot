"""Per-user job discovery, manual entry, analysis, filtering, and status endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.rate_limit import rate_limit_dependency
from api.schemas import (
    JobAnalysisResponse,
    JobCreateRequest,
    JobDiscoverRequest,
    JobResponse,
    JobStatusUpdateRequest,
    JobWithDetailsResponse,
)
from database.models import User
from database.session import get_db
from services.audit_service import log_activity
from services.job_service import (
    get_job_detail,
    list_jobs,
    update_job_status,
    upsert_discovered_job,
)

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])


@router.get("", response_model=List[JobWithDetailsResponse])
def get_jobs(
    status: Optional[str] = Query(default=None),
    remote_type: Optional[str] = Query(default=None),
    min_score: Optional[float] = Query(default=None, ge=0, le=100),
    search: Optional[str] = Query(default=None),
    profession: Optional[str] = Query(default=None),
    location: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[JobWithDetailsResponse]:
    """List jobs with compatibility scores and preference filters for current_user."""
    items = list_jobs(
        db,
        status=status,
        remote_type=remote_type,
        min_score=min_score,
        search=search,
        profession=profession,
        location=location,
        limit=limit,
        offset=offset,
        user_id=current_user.id,
    )
    return [JobWithDetailsResponse.model_validate(item) for item in items]


@router.get("/{job_id}", response_model=JobWithDetailsResponse)
def get_job(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobWithDetailsResponse:
    """Retrieve details and compatibility analysis for a user's job."""
    detail = get_job_detail(db, job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")
    return JobWithDetailsResponse.model_validate(detail)


@router.post("", response_model=JobWithDetailsResponse, status_code=201)
def create_job(
    payload: JobCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobWithDetailsResponse:
    """Manually add a job posting for current_user (deduplicated per user)."""
    job, created = upsert_discovered_job(
        db, payload.model_dump(), user_id=current_user.id
    )
    log_activity(
        db,
        agent_name="JobAPI",
        action="manual_job_add",
        summary=f"{'Added' if created else 'Matched existing'} job '{job.title}' at '{job.company}'.",
        entity_type="job",
        entity_id=job.id,
        user_id=current_user.id,
    )
    db.commit()
    detail = get_job_detail(db, job.id, user_id=current_user.id)
    return JobWithDetailsResponse.model_validate(detail)


@router.patch("/{job_id}/status", response_model=JobResponse)
def patch_job_status(
    job_id: int,
    payload: JobStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobResponse:
    """Update a user job's status (e.g., shortlisted, archived)."""
    job = update_job_status(db, job_id, payload.status, user_id=current_user.id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")
    return JobResponse.model_validate(job)


@router.post(
    "/discover",
    dependencies=[Depends(rate_limit_dependency("job_discover", "ai_rate_limit_per_minute"))],
)
def discover_jobs_endpoint(
    payload: JobDiscoverRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Trigger the Job Finder agent (and Job Analyzer) personalized for current_user."""
    try:
        from agents.job_analyzer_agent import analyze_jobs_for_profile
        from agents.job_finder_agent import discover_jobs
    except ImportError as exc:
        raise HTTPException(
            status_code=501,
            detail=f"Job discovery agents not available yet: {exc}",
        ) from exc

    discovered = discover_jobs(
        db=db,
        sources=payload.sources,
        query=payload.query,
        remote_only=payload.remote_only,
        limit_per_source=payload.limit_per_source,
        custom_urls=payload.custom_urls,
        user_id=current_user.id,
    )
    analyzed_count = 0
    if payload.auto_analyze and discovered["job_ids"]:
        analyzed = analyze_jobs_for_profile(
            db=db, job_ids=discovered["job_ids"], user_id=current_user.id
        )
        analyzed_count = analyzed["analyzed_count"]

    return {
        "discovered_new": discovered["new_count"],
        "total_processed": discovered["total_processed"],
        "analyzed_count": analyzed_count,
        "job_ids": discovered["job_ids"],
        "errors": discovered.get("errors", []),
    }


@router.post("/{job_id}/analyze", response_model=JobAnalysisResponse)
def analyze_single_job(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobAnalysisResponse:
    """Evaluate a specific job against the authenticated user's profile."""
    detail = get_job_detail(db, job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")
    try:
        from agents.job_analyzer_agent import analyze_single_job as run_analysis
    except ImportError as exc:
        raise HTTPException(
            status_code=501, detail=f"JobAnalyzer agent not available yet: {exc}"
        ) from exc

    analysis = run_analysis(db=db, job_id=job_id, user_id=current_user.id)
    return JobAnalysisResponse.model_validate(analysis)


@router.get("/{job_id}/eligibility")
def check_job_eligibility_endpoint(
    job_id: int,
    applicant_country: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Evaluate Pakistan/worldwide remote/work-auth/experience eligibility strictly."""
    from agents.job_eligibility_agent import evaluate_job_eligibility

    res = evaluate_job_eligibility(
        db, job_id=job_id, user_id=current_user.id, applicant_country=applicant_country
    )
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Job not found."))
    return res


@router.post("/{job_id}/research")
def research_job_company_endpoint(
    job_id: int,
    website_url: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Retrieve strictly verified public company details for a job."""
    detail = get_job_detail(db, job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")
    from agents.company_research_agent import research_company

    job = detail["job"]
    return research_company(
        db=db,
        company_name=job.company,
        website_url=website_url,
        job_id=job.id,
        user_id=current_user.id,
    )
