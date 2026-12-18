"""APScheduler background jobs for multi-user scheduled discovery, inbox sync, and follow-ups."""

import logging
from typing import Any, Dict, Optional

from apscheduler.schedulers.background import BackgroundScheduler

from config.settings import get_settings
from database.session import db_session_scope

logger = logging.getLogger("careerpilot.automation.scheduler")

_scheduler: Optional[BackgroundScheduler] = None


def scheduled_job_discovery() -> None:
    """Scheduled task: run Job Finder + Job Analyzer per active user where enabled."""
    from agents.orchestrator import run_careerpilot_workflow
    from database.models import AutomationRule, Profile, User

    with db_session_scope() as db:
        users = db.query(User).filter(User.is_active.is_(True)).all()
        for user in users:
            try:
                rule = (
                    db.query(AutomationRule)
                    .filter(
                        AutomationRule.user_id == user.id,
                        AutomationRule.rule_name == "auto_job_discovery",
                    )
                    .first()
                )
                if rule and not rule.enabled:
                    logger.info(
                        "Scheduled discovery skipped for user #%s: rule 'auto_job_discovery' disabled.",
                        user.id,
                    )
                    continue
                profile = db.query(Profile).filter(Profile.user_id == user.id).first()
                default_query = (
                    (profile.profession or profile.headline)
                    if profile and (profile.profession or profile.headline)
                    else "Software Developer"
                )
                run_careerpilot_workflow(
                    db,
                    workflow="discover_and_analyze",
                    query=default_query,
                    user_id=user.id,
                )
            except Exception as exc:
                logger.warning("Scheduled discovery failed for user #%s: %s", user.id, exc)


def scheduled_inbox_sync() -> None:
    """Scheduled task: sync recruiter emails and draft replies per active user."""
    from agents.orchestrator import run_careerpilot_workflow
    from database.models import User

    with db_session_scope() as db:
        users = db.query(User).filter(User.is_active.is_(True)).all()
        for user in users:
            try:
                run_careerpilot_workflow(db, workflow="sync_inbox", user_id=user.id)
            except Exception as exc:
                logger.warning("Scheduled inbox sync failed for user #%s: %s", user.id, exc)


def scheduled_followup_scan() -> None:
    """Scheduled task: scan pending applications and draft follow-ups per active user."""
    from agents.orchestrator import run_careerpilot_workflow
    from database.models import User

    with db_session_scope() as db:
        users = db.query(User).filter(User.is_active.is_(True)).all()
        for user in users:
            try:
                run_careerpilot_workflow(db, workflow="followup_sweep", user_id=user.id)
            except Exception as exc:
                logger.warning("Scheduled followup scan failed for user #%s: %s", user.id, exc)


def get_scheduler() -> BackgroundScheduler:
    """Build or return singleton APScheduler BackgroundScheduler."""
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(timezone=get_settings().user_timezone)
    return _scheduler


def register_jobs(scheduler: BackgroundScheduler) -> None:
    """Register periodic tasks cleanly without duplicating job IDs."""
    settings = get_settings()
    scheduler.add_job(
        scheduled_job_discovery,
        "interval",
        minutes=settings.job_discovery_interval_minutes,
        id="careerpilot_job_discovery",
        name="Scheduled Job Discovery & Analysis",
        replace_existing=True,
    )
    scheduler.add_job(
        scheduled_inbox_sync,
        "interval",
        minutes=settings.email_check_interval_minutes,
        id="careerpilot_email_sync",
        name="Scheduled Recruiter Inbox Sync",
        replace_existing=True,
    )
    scheduler.add_job(
        scheduled_followup_scan,
        "interval",
        minutes=settings.followup_check_interval_minutes,
        id="careerpilot_followup_scan",
        name="Scheduled Follow-Up Reminder Scan",
        replace_existing=True,
    )


def start_scheduler() -> BackgroundScheduler:
    """Start APScheduler with registered tasks."""
    scheduler = get_scheduler()
    register_jobs(scheduler)
    if not scheduler.running:
        scheduler.start()
        logger.info("APScheduler started with %d jobs.", len(scheduler.get_jobs()))
    return scheduler


def shutdown_scheduler() -> None:
    """Gracefully stop APScheduler."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("APScheduler stopped.")


def get_scheduler_status() -> Dict[str, Any]:
    """Return scheduler running status and registered job metadata."""
    scheduler = get_scheduler()
    jobs = [
        {
            "id": j.id,
            "name": j.name,
            "next_run_time": (
                getattr(j, "next_run_time").isoformat()
                if getattr(j, "next_run_time", None) is not None
                else None
            ),
        }
        for j in scheduler.get_jobs()
    ]
    return {"running": bool(scheduler.running), "jobs": jobs}
