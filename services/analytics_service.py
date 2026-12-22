"""Real SQL-backed Career Analytics service (zero fabricated metrics)."""

from collections import defaultdict
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from database.models import (
    ActivityLog,
    Application,
    CVDocument,
    Interview,
    Job,
    JobAnalysis,
    RecruiterMessage,
)
from services.profile_service import resolve_user_id


def get_career_analytics(db: Session, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Compute strictly factual analytics from persisted user records."""
    uid = resolve_user_id(db, user_id)

    jobs: List[Job] = db.query(Job).filter(Job.user_id == uid).all()
    analyses: List[JobAnalysis] = (
        db.query(JobAnalysis).filter(JobAnalysis.user_id == uid).all()
    )
    apps: List[Application] = (
        db.query(Application)
        .options(joinedload(Application.job), joinedload(Application.selected_cv))
        .filter(Application.user_id == uid)
        .all()
    )
    interviews: List[Interview] = (
        db.query(Interview).filter(Interview.user_id == uid).all()
    )
    recruiter_msgs: List[RecruiterMessage] = (
        db.query(RecruiterMessage)
        .filter(RecruiterMessage.user_id == uid, RecruiterMessage.is_job_related.is_(True))
        .all()
    )
    cvs: List[CVDocument] = (
        db.query(CVDocument).filter(CVDocument.user_id == uid).all()
    )
    failures: List[ActivityLog] = (
        db.query(ActivityLog)
        .filter(
            ActivityLog.user_id == uid,
            ActivityLog.status.in_(["error", "blocked"]),
        )
        .order_by(ActivityLog.created_at.desc())
        .limit(20)
        .all()
    )

    jobs_discovered = len(jobs)
    jobs_matched = len(analyses)
    applications_prepared = len(apps)
    submitted_statuses = {"submitted", "assessment", "interviewing", "offer", "rejected"}
    submitted_apps = [a for a in apps if a.submitted_at is not None or a.status in submitted_statuses]
    applications_submitted = len(submitted_apps)

    interview_apps = [a for a in apps if a.status in ("interviewing", "offer")]
    interviews_received = max(len(interviews), len(interview_apps))
    rejections = sum(1 for a in apps if a.status == "rejected")
    offers = sum(1 for a in apps if a.status == "offer")
    assessments = sum(1 for a in apps if a.status == "assessment")

    responded_app_ids = {
        a.id for a in apps if a.status in ("assessment", "interviewing", "offer", "rejected")
    } | {m.application_id for m in recruiter_msgs if m.application_id is not None}

    response_rate_pct = (
        round((len(responded_app_ids) / applications_submitted) * 100.0, 1)
        if applications_submitted > 0
        else 0.0
    )
    interview_conversion_rate_pct = (
        round((len(interview_apps) / applications_submitted) * 100.0, 1)
        if applications_submitted > 0
        else 0.0
    )

    # Performance by job source
    analysis_by_job = {an.job_id: float(an.compatibility_score or 0.0) for an in analyses}
    src_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"source": "", "jobs": 0, "score_sum": 0.0, "scored_count": 0, "applications": 0, "submitted": 0, "interviews": 0}
    )
    for j in jobs:
        s = (j.source or "unknown").lower()
        bucket = src_stats[s]
        bucket["source"] = s
        bucket["jobs"] += 1
        if j.id in analysis_by_job:
            bucket["score_sum"] += analysis_by_job[j.id]
            bucket["scored_count"] += 1
    for a in apps:
        s = (a.job.source if a.job else "unknown").lower()
        bucket = src_stats[s]
        bucket["source"] = s
        bucket["applications"] += 1
        if a.submitted_at is not None or a.status in submitted_statuses:
            bucket["submitted"] += 1
        if a.status in ("interviewing", "offer"):
            bucket["interviews"] += 1

    by_source = [
        {
            "source": b["source"],
            "jobs": b["jobs"],
            "avg_score": round(b["score_sum"] / b["scored_count"], 1) if b["scored_count"] else 0.0,
            "applications": b["applications"],
            "submitted": b["submitted"],
            "interviews": b["interviews"],
        }
        for b in sorted(src_stats.values(), key=lambda x: x["jobs"], reverse=True)
    ]

    # Performance by CV version
    cv_stats: Dict[int, Dict[str, Any]] = {}
    for cv in cvs:
        cv_stats[cv.id] = {
            "cv_id": cv.id,
            "label": f"{cv.title} (v{cv.version_number})",
            "is_latest": bool(cv.is_latest),
            "applications": 0,
            "submitted": 0,
            "interviews": 0,
            "rejections": 0,
            "offers": 0,
        }
    for a in apps:
        if not a.selected_cv_id or a.selected_cv_id not in cv_stats:
            continue
        b = cv_stats[a.selected_cv_id]
        b["applications"] += 1
        if a.submitted_at is not None or a.status in submitted_statuses:
            b["submitted"] += 1
        if a.status in ("interviewing", "offer"):
            b["interviews"] += 1
        if a.status == "rejected":
            b["rejections"] += 1
        if a.status == "offer":
            b["offers"] += 1

    failed_apps = [
        {
            "application_id": a.id,
            "job_title": a.job.title if a.job else f"App #{a.id}",
            "company": a.job.company if a.job else "",
            "status": a.status,
            "reason": a.notes,
        }
        for a in apps
        if a.notes
        and any(
            k in a.notes.lower()
            for k in ("captcha", "blocked", "could not", "failed", "unverified", "error", "outdated")
        )
    ]

    return {
        "summary": {
            "jobs_discovered": jobs_discovered,
            "jobs_matched": jobs_matched,
            "applications_prepared": applications_prepared,
            "applications_submitted": applications_submitted,
            "assessments_received": assessments,
            "interviews_received": interviews_received,
            "rejections": rejections,
            "offers": offers,
            "response_rate_pct": response_rate_pct,
            "interview_conversion_rate_pct": interview_conversion_rate_pct,
        },
        "by_source": by_source,
        "by_cv_version": list(cv_stats.values()),
        "failed_applications": failed_apps,
        "recent_errors_and_blocks": [
            {
                "id": f.id,
                "agent_name": f.agent_name,
                "action": f.action,
                "status": f.status,
                "summary": f.summary,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in failures
        ],
    }
