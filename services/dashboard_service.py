"""Service layer aggregating per-user dashboard KPIs, matches, inbox stats, and activity."""

from typing import Any, Dict, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from database.models import (
    ActivityLog,
    Application,
    EmailNotification,
    FollowUp,
    Interview,
    Job,
    JobAnalysis,
    RecruiterMessage,
)
from services.application_service import list_applications
from services.communication_service import list_messages
from services.followup_service import list_followups
from services.interview_service import list_interviews
from services.job_service import list_jobs
from services.notification_service import list_notifications
from services.profile_service import resolve_user_id


def get_dashboard_summary(
    db: Session, user_id: Optional[int] = None
) -> Dict[str, Any]:
    """Compute aggregated metrics and curated lists strictly scoped to user_id."""
    uid = resolve_user_id(db, user_id)

    total_jobs = (
        db.query(func.count(Job.id)).filter(Job.user_id == uid).scalar() or 0
    )
    analyzed_jobs = (
        db.query(func.count(JobAnalysis.id))
        .filter(JobAnalysis.user_id == uid)
        .scalar()
        or 0
    )
    high_match_jobs = (
        db.query(func.count(JobAnalysis.id))
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.compatibility_score >= 75.0,
        )
        .scalar()
        or 0
    )
    avg_score_raw = (
        db.query(func.avg(JobAnalysis.compatibility_score))
        .filter(JobAnalysis.user_id == uid)
        .scalar()
    )
    avg_compatibility_score = round(float(avg_score_raw), 1) if avg_score_raw else 0.0

    total_applications = (
        db.query(func.count(Application.id))
        .filter(Application.user_id == uid)
        .scalar()
        or 0
    )
    pending_application_approvals = (
        db.query(func.count(Application.id))
        .filter(
            Application.user_id == uid,
            Application.status == "pending_approval",
        )
        .scalar()
        or 0
    )
    submitted_applications = (
        db.query(func.count(Application.id))
        .filter(
            Application.user_id == uid,
            Application.status == "submitted",
        )
        .scalar()
        or 0
    )
    interviewing_applications = (
        db.query(func.count(Application.id))
        .filter(
            Application.user_id == uid,
            Application.status == "interviewing",
        )
        .scalar()
        or 0
    )
    offers_count = (
        db.query(func.count(Application.id))
        .filter(
            Application.user_id == uid,
            Application.status == "offer",
        )
        .scalar()
        or 0
    )
    rejected_count = (
        db.query(func.count(Application.id))
        .filter(
            Application.user_id == uid,
            Application.status == "rejected",
        )
        .scalar()
        or 0
    )

    total_messages = (
        db.query(func.count(RecruiterMessage.id))
        .filter(
            RecruiterMessage.user_id == uid,
            RecruiterMessage.is_job_related.is_(True),
        )
        .scalar()
        or 0
    )
    ignored_non_job_messages = (
        db.query(func.count(RecruiterMessage.id))
        .filter(
            RecruiterMessage.user_id == uid,
            RecruiterMessage.is_job_related.is_(False),
        )
        .scalar()
        or 0
    )
    pending_message_approvals = (
        db.query(func.count(RecruiterMessage.id))
        .filter(
            RecruiterMessage.user_id == uid,
            RecruiterMessage.is_job_related.is_(True),
            RecruiterMessage.status.in_(["received", "draft_pending_approval"]),
        )
        .scalar()
        or 0
    )
    interview_invites_count = (
        db.query(func.count(RecruiterMessage.id))
        .filter(
            RecruiterMessage.user_id == uid,
            RecruiterMessage.classification == "interview_invite",
        )
        .scalar()
        or 0
    )

    unread_notifications_count = (
        db.query(func.count(EmailNotification.id))
        .filter(
            EmailNotification.user_id == uid,
            EmailNotification.is_read.is_(False),
        )
        .scalar()
        or 0
    )
    urgent_notifications_count = (
        db.query(func.count(EmailNotification.id))
        .filter(
            EmailNotification.user_id == uid,
            EmailNotification.is_read.is_(False),
            EmailNotification.priority == "urgent",
        )
        .scalar()
        or 0
    )

    upcoming_interviews_count = (
        db.query(func.count(Interview.id))
        .filter(
            Interview.user_id == uid,
            Interview.status.in_(["proposed", "scheduled"]),
        )
        .scalar()
        or 0
    )
    pending_followups_count = (
        db.query(func.count(FollowUp.id))
        .filter(
            FollowUp.user_id == uid,
            FollowUp.status == "pending_approval",
        )
        .scalar()
        or 0
    )

    matched_jobs = list_jobs(db, limit=20, user_id=uid)
    recent_applications = list_applications(db, limit=20, user_id=uid)
    recent_messages = list_messages(db, limit=30, user_id=uid)
    notifications = list_notifications(db, limit=20, user_id=uid)
    upcoming_interviews = list_interviews(db, limit=20, user_id=uid)
    pending_followups = list_followups(db, limit=20, user_id=uid)
    recent_activity = (
        db.query(ActivityLog)
        .filter(ActivityLog.user_id == uid)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(25)
        .all()
    )

    return {
        "stats": {
            "total_jobs": total_jobs,
            "analyzed_jobs": analyzed_jobs,
            "high_match_jobs": high_match_jobs,
            "avg_compatibility_score": avg_compatibility_score,
            "total_applications": total_applications,
            "pending_application_approvals": pending_application_approvals,
            "submitted_applications": submitted_applications,
            "interviewing_applications": interviewing_applications,
            "offers_count": offers_count,
            "rejected_count": rejected_count,
            "total_messages": total_messages,
            "ignored_non_job_messages": ignored_non_job_messages,
            "pending_message_approvals": pending_message_approvals,
            "interview_invites_count": interview_invites_count,
            "unread_notifications_count": unread_notifications_count,
            "urgent_notifications_count": urgent_notifications_count,
            "upcoming_interviews_count": upcoming_interviews_count,
            "pending_followups_count": pending_followups_count,
        },
        "matched_jobs": matched_jobs,
        "recent_applications": recent_applications,
        "recent_messages": recent_messages,
        "notifications": notifications,
        "upcoming_interviews": upcoming_interviews,
        "pending_followups": pending_followups,
        "recent_activity": recent_activity,
    }
