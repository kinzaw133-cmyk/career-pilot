"""Service layer for per-user discovered jobs and compatibility analyses."""

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from database.models import Job, JobAnalysis
from integrations.document_parser import extract_skills_from_cv_text
from services.audit_service import log_activity
from services.profile_service import resolve_user_id
from services.safety_service import compute_job_hash


def _extract_raw_requirements(description: str) -> List[str]:
    """Extract concise requirement/responsibility lines from a raw job description."""
    reqs: List[str] = []
    for raw_line in (description or "").splitlines():
        line = raw_line.strip(" •-*▪\t")
        if not line or len(line) < 12 or len(line) > 220:
            continue
        low = line.lower()
        if raw_line.lstrip().startswith(("-", "*", "•", "▪")) or any(
            k in low
            for k in (
                "experience",
                "proficient",
                "familiar",
                "knowledge of",
                "build",
                "develop",
                "design",
                "collaborate",
                "degree",
                "bachelor",
                "required",
            )
        ):
            if line not in reqs:
                reqs.append(line)
        if len(reqs) >= 8:
            break
    return reqs


def upsert_discovered_job(
    db: Session, job_data: Dict[str, Any], user_id: Optional[int] = None
) -> Tuple[Job, bool]:
    """Insert a discovered job for user_id if not already present (deduplicated per user)."""
    uid = resolve_user_id(db, user_id)
    source = job_data.get("source", "manual")
    external_id = job_data.get("external_id")
    company = job_data.get("company", "Unknown Company")
    title = job_data.get("title", "Untitled Role")
    source_url = job_data.get("source_url", "")

    external_hash = compute_job_hash(source, external_id, company, title, source_url)
    existing = (
        db.query(Job)
        .filter(Job.user_id == uid, Job.external_hash == external_hash)
        .first()
    )
    if existing is not None:
        return existing, False

    raw_desc = job_data.get("description", "")
    skills_req = list(job_data.get("skills_required") or [])
    if not skills_req and (raw_desc or title):
        skills_req = extract_skills_from_cv_text(f"{title}\n{raw_desc}")
    reqs_list = list(job_data.get("requirements") or [])
    if not reqs_list and raw_desc:
        reqs_list = _extract_raw_requirements(raw_desc)

    job = Job(
        user_id=uid,
        external_hash=external_hash,
        external_id=external_id,
        source=source,
        source_url=source_url,
        title=title,
        company=company,
        location=job_data.get("location", "Remote"),
        remote_type=job_data.get("remote_type", "remote"),
        experience_level=job_data.get("experience_level", "entry-level"),
        employment_type=job_data.get("employment_type", "Full-time"),
        salary_range=job_data.get("salary_range"),
        description=raw_desc,
        requirements=reqs_list,
        skills_required=skills_req,
        raw_data=job_data.get("raw_data", {}),
        status=job_data.get("status", "discovered"),
        posted_at=job_data.get("posted_at"),
        deadline_at=job_data.get("deadline_at"),
    )
    db.add(job)
    db.flush()
    return job, True


def save_job_analysis(
    db: Session,
    job_id: int,
    profile_id: int,
    analysis_data: Dict[str, Any],
    user_id: Optional[int] = None,
) -> JobAnalysis:
    """Create or update compatibility analysis and recommended CV for (job_id, profile_id)."""
    job = db.query(Job).filter(Job.id == job_id).first()
    uid = user_id if user_id is not None else (job.user_id if job else resolve_user_id(db))

    existing = (
        db.query(JobAnalysis)
        .filter(
            JobAnalysis.job_id == job_id,
            JobAnalysis.profile_id == profile_id,
            JobAnalysis.user_id == uid,
        )
        .first()
    )
    if existing is None:
        analysis = JobAnalysis(
            user_id=uid,
            job_id=job_id,
            profile_id=profile_id,
            recommended_cv_id=analysis_data.get("recommended_cv_id"),
            compatibility_score=float(analysis_data["compatibility_score"]),
            recommendation=analysis_data["recommendation"],
            cv_selection_reason=analysis_data.get("cv_selection_reason", ""),
            outdated_cv_warning=analysis_data.get("outdated_cv_warning", ""),
            matching_skills=analysis_data.get("matching_skills", []),
            missing_skills=analysis_data.get("missing_skills", []),
            relevant_projects=analysis_data.get("relevant_projects", []),
            strengths=analysis_data.get("strengths", []),
            gaps=analysis_data.get("gaps", []),
            job_requirements=analysis_data.get("job_requirements", {}),
            score_breakdown=analysis_data.get("score_breakdown", {}),
            improvement_suggestions=analysis_data.get("improvement_suggestions", []),
            reasoning=analysis_data.get("reasoning", ""),
            model_used=analysis_data.get("model_used", "heuristic"),
        )
        db.add(analysis)
    else:
        analysis = existing
        analysis.recommended_cv_id = analysis_data.get("recommended_cv_id")
        analysis.compatibility_score = float(analysis_data["compatibility_score"])
        analysis.recommendation = analysis_data["recommendation"]
        analysis.cv_selection_reason = analysis_data.get("cv_selection_reason", "")
        analysis.outdated_cv_warning = analysis_data.get("outdated_cv_warning", "")
        analysis.matching_skills = analysis_data.get("matching_skills", [])
        analysis.missing_skills = analysis_data.get("missing_skills", [])
        analysis.relevant_projects = analysis_data.get("relevant_projects", [])
        analysis.strengths = analysis_data.get("strengths", [])
        analysis.gaps = analysis_data.get("gaps", [])
        analysis.job_requirements = analysis_data.get("job_requirements", {})
        analysis.score_breakdown = analysis_data.get("score_breakdown", {})
        analysis.improvement_suggestions = analysis_data.get(
            "improvement_suggestions", []
        )
        analysis.reasoning = analysis_data.get("reasoning", "")
        analysis.model_used = analysis_data.get("model_used", "heuristic")

    if job and job.status == "discovered":
        job.status = (
            "shortlisted"
            if float(analysis_data["compatibility_score"]) >= 75.0
            else "analyzed"
        )

    db.flush()
    return analysis


def list_jobs(
    db: Session,
    status: Optional[str] = None,
    remote_type: Optional[str] = None,
    min_score: Optional[float] = None,
    search: Optional[str] = None,
    profession: Optional[str] = None,
    location: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    user_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """List jobs with latest analysis and application state, scoped per user."""
    query = db.query(Job).options(
        joinedload(Job.analyses),
        joinedload(Job.application),
    )

    if user_id is not None:
        query = query.filter(Job.user_id == user_id)
    if status:
        query = query.filter(Job.status == status)
    if remote_type:
        query = query.filter(Job.remote_type == remote_type)
    if location:
        loc_pattern = f"%{location.strip()}%"
        query = query.filter(Job.location.ilike(loc_pattern))
    if profession:
        prof_pattern = f"%{profession.strip()}%"
        query = query.filter(
            Job.title.ilike(prof_pattern) | Job.description.ilike(prof_pattern)
        )
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            Job.title.ilike(pattern)
            | Job.company.ilike(pattern)
            | Job.description.ilike(pattern)
        )

    jobs = (
        query.order_by(Job.discovered_at.desc(), Job.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    results: List[Dict[str, Any]] = []
    for job in jobs:
        latest_analysis = (
            sorted(job.analyses, key=lambda a: a.analyzed_at, reverse=True)[0]
            if job.analyses
            else None
        )
        score = float(latest_analysis.compatibility_score) if latest_analysis else None
        if min_score is not None and (score is None or score < min_score):
            continue
        results.append(
            {
                "job": job,
                "analysis": latest_analysis,
                "application": job.application,
            }
        )

    results.sort(
        key=lambda item: (
            item["analysis"] is not None,
            float(item["analysis"].compatibility_score) if item["analysis"] else -1.0,
        ),
        reverse=True,
    )
    return results


def get_job_detail(
    db: Session, job_id: int, user_id: Optional[int] = None
) -> Optional[Dict[str, Any]]:
    """Fetch a single job with its analysis and application if owned by user_id."""
    q = (
        db.query(Job)
        .options(joinedload(Job.analyses), joinedload(Job.application))
        .filter(Job.id == job_id)
    )
    if user_id is not None:
        q = q.filter(Job.user_id == user_id)
    job = q.first()
    if job is None:
        return None
    latest_analysis = (
        sorted(job.analyses, key=lambda a: a.analyzed_at, reverse=True)[0]
        if job.analyses
        else None
    )
    return {"job": job, "analysis": latest_analysis, "application": job.application}


def update_job_status(
    db: Session, job_id: int, status: str, user_id: Optional[int] = None
) -> Optional[Job]:
    """Update job status (e.g., shortlisted, archived)."""
    q = db.query(Job).filter(Job.id == job_id)
    if user_id is not None:
        q = q.filter(Job.user_id == user_id)
    job = q.first()
    if job is None:
        return None
    old_status = job.status
    job.status = status
    log_activity(
        db,
        agent_name="JobService",
        action="update_job_status",
        summary=f"Job #{job.id} ({job.title}) status changed {old_status} -> {status}",
        entity_type="job",
        entity_id=job.id,
        user_id=job.user_id,
    )
    db.commit()
    db.refresh(job)
    return job
