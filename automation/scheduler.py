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
    """Scheduled task: sync recruiter emails and draft replies per active user where enabled."""
    from agents.orchestrator import run_careerpilot_workflow
    from database.models import AutomationRule, User

    with db_session_scope() as db:
        users = db.query(User).filter(User.is_active.is_(True)).all()
        for user in users:
            try:
                rule = (
                    db.query(AutomationRule)
                    .filter(
                        AutomationRule.user_id == user.id,
                        AutomationRule.rule_name == "auto_reply_routine_emails",
                    )
                    .first()
                )
                if rule and (rule.config or {}).get("email_assistant_enabled") is False:
                    logger.info("Scheduled inbox sync skipped for user #%s (paused by rule).", user.id)
                    continue
                run_careerpilot_workflow(db, workflow="sync_inbox", user_id=user.id)
            except Exception as exc:
                logger.warning("Scheduled inbox sync failed for user #%s: %s", user.id, exc)


def scheduled_recheck_saved_jobs(user_id: Optional[int] = None) -> Dict[str, Any]:
    """Recheck saved/shortlisted job URLs and mark dead/expired listings cleanly."""
    from database.models import Job
    from integrations.job_scraper import JobScraper
    from services.audit_service import log_activity

    scraper = JobScraper()
    checked = 0
    expired_count = 0
    with db_session_scope() as db:
        q = db.query(Job).filter(Job.status == "shortlisted")
        if user_id is not None:
            q = q.filter(Job.user_id == user_id)
        for job in q.all():
            if not job.source_url or job.source == "sample":
                continue
            checked += 1
            res = scraper.check_listing_active(job.source_url)
            if not res.get("active", True):
                job.status = "expired"
                expired_count += 1
                log_activity(
                    db,
                    agent_name="SchedulerAgent",
                    action="saved_job_expired",
                    status="warning",
                    entity_type="job",
                    entity_id=job.id,
                    summary=f"Saved job '{job.title}' at '{job.company}' appears closed ({res.get('reason')}).",
                    user_id=job.user_id,
                )
        db.commit()
    return {"checked": checked, "expired": expired_count}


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
    scheduler.add_job(
        scheduled_recheck_saved_jobs,
        "interval",
        minutes=max(60, settings.followup_check_interval_minutes),
        id="careerpilot_recheck_saved_jobs",
        name="Recheck Saved Job Listings",
        replace_existing=True,
    )


def pause_scheduler() -> Dict[str, Any]:
    """Pause all scheduled background jobs without shutting down the scheduler."""
    scheduler = get_scheduler()
    if scheduler.running:
        scheduler.pause()
        logger.info("APScheduler paused.")
    return get_scheduler_status()


def resume_scheduler() -> Dict[str, Any]:
    """Resume paused scheduled background jobs."""
    scheduler = get_scheduler()
    if not scheduler.running:
        start_scheduler()
    else:
        scheduler.resume()
        logger.info("APScheduler resumed.")
    return get_scheduler_status()


def stop_scheduler() -> Dict[str, Any]:
    """Stop the background scheduler cleanly."""
    shutdown_scheduler()
    return get_scheduler_status()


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
    """Return scheduler running/paused/stopped state and registered job metadata."""
    from apscheduler.schedulers.base import STATE_PAUSED, STATE_RUNNING

    scheduler = get_scheduler()
    state_label = "stopped"
    if scheduler.state == STATE_RUNNING:
        state_label = "running"
    elif scheduler.state == STATE_PAUSED:
        state_label = "paused"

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
    return {"running": bool(scheduler.running), "state": state_label, "jobs": jobs}
