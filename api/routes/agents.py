"""Per-user LangGraph agent orchestration, automation rules, and activity audit endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.rate_limit import rate_limit_dependency
from api.schemas import (
    ActivityLogResponse,
    AutomationRuleResponse,
    AutomationRuleUpdateRequest,
    OrchestrateRequest,
)
from database.models import AutomationRule, User
from database.session import get_db
from services.audit_service import list_recent_activity, log_activity
from services.auth_service import seed_user_automation_rules

router = APIRouter(prefix="/api/agents", tags=["Agents & Automation"])


@router.post(
    "/orchestrate",
    dependencies=[Depends(rate_limit_dependency("ai_orchestrate", "ai_rate_limit_per_minute"))],
)
def run_orchestration(
    payload: OrchestrateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Execute the centralized LangGraph multi-agent workflow for current_user."""
    try:
        from agents.orchestrator import run_careerpilot_workflow
    except ImportError as exc:
        raise HTTPException(
            status_code=501, detail=f"LangGraph orchestrator not available yet: {exc}"
        ) from exc

    return run_careerpilot_workflow(
        db=db,
        workflow=payload.workflow,
        query=payload.query,
        sources=payload.sources,
        min_score=payload.min_score,
        max_applications=payload.max_applications,
        user_id=current_user.id,
    )


@router.get("/runs", response_model=List[ActivityLogResponse])
def get_agent_activity(
    limit: int = Query(default=30, ge=1, le=200),
    agent_name: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ActivityLogResponse]:
    """List recent agent executions, approvals, and safety checks for current_user."""
    logs = list_recent_activity(
        db, limit=limit, agent_name=agent_name, user_id=current_user.id
    )
    return [ActivityLogResponse.model_validate(log) for log in logs]


@router.get("/rules", response_model=List[AutomationRuleResponse])
def get_automation_rules(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> List[AutomationRuleResponse]:
    """List all configured automation governance rules for current_user."""
    rules = (
        db.query(AutomationRule)
        .filter(AutomationRule.user_id == current_user.id)
        .order_by(AutomationRule.id.asc())
        .all()
    )
    if not rules:
        seed_user_automation_rules(db, current_user.id)
        db.commit()
        rules = (
            db.query(AutomationRule)
            .filter(AutomationRule.user_id == current_user.id)
            .order_by(AutomationRule.id.asc())
            .all()
        )
    return [AutomationRuleResponse.model_validate(r) for r in rules]


@router.put("/rules/{rule_name}", response_model=AutomationRuleResponse)
def update_automation_rule(
    rule_name: str,
    payload: AutomationRuleUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationRuleResponse:
    """Update explicit automation rule permissions and thresholds for current_user."""
    rule = (
        db.query(AutomationRule)
        .filter(
            AutomationRule.user_id == current_user.id,
            AutomationRule.rule_name == rule_name,
        )
        .first()
    )
    if rule is None:
        raise HTTPException(
            status_code=404, detail=f"Automation rule '{rule_name}' not found."
        )

    updates = payload.model_dump(exclude_unset=True)
    incoming_cfg = updates.pop("config", None)
    for key, val in updates.items():
        setattr(rule, key, val)
    if isinstance(incoming_cfg, dict):
        merged_cfg = dict(rule.config or {})
        merged_cfg.update(incoming_cfg)
        rule.config = merged_cfg
        updates["config"] = merged_cfg

    log_activity(
        db,
        agent_name="Governance",
        action="update_automation_rule",
        summary=f"Updated rule '{rule_name}': {updates}",
        entity_type="automation_rule",
        entity_id=rule.id,
        details=updates,
        user_id=current_user.id,
    )
    db.commit()
    db.refresh(rule)
    return AutomationRuleResponse.model_validate(rule)


@router.get("/scheduler")
def scheduler_status(current_user: User = Depends(get_current_user)) -> dict:
    """Return APScheduler status and scheduled jobs."""
    try:
        from automation.scheduler import get_scheduler_status

        return get_scheduler_status()
    except ImportError:
        return {"running": False, "state": "stopped", "jobs": []}


@router.post("/scheduler/start")
def scheduler_start(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Start APScheduler background jobs."""
    from automation.scheduler import get_scheduler_status, start_scheduler

    start_scheduler()
    log_activity(
        db,
        agent_name="SchedulerAgent",
        action="scheduler_start",
        summary="Background scheduler started.",
        user_id=current_user.id,
    )
    db.commit()
    return get_scheduler_status()


@router.post("/scheduler/pause")
def scheduler_pause(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Pause APScheduler background jobs."""
    from automation.scheduler import pause_scheduler

    status = pause_scheduler()
    log_activity(
        db,
        agent_name="SchedulerAgent",
        action="scheduler_pause",
        summary="Background scheduler paused.",
        user_id=current_user.id,
    )
    db.commit()
    return status


@router.post("/scheduler/resume")
def scheduler_resume(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Resume APScheduler background jobs."""
    from automation.scheduler import resume_scheduler

    status = resume_scheduler()
    log_activity(
        db,
        agent_name="SchedulerAgent",
        action="scheduler_resume",
        summary="Background scheduler resumed.",
        user_id=current_user.id,
    )
    db.commit()
    return status


@router.post("/scheduler/stop")
def scheduler_stop(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Stop APScheduler background jobs cleanly."""
    from automation.scheduler import stop_scheduler

    status = stop_scheduler()
    log_activity(
        db,
        agent_name="SchedulerAgent",
        action="scheduler_stop",
        summary="Background scheduler stopped.",
        user_id=current_user.id,
    )
    db.commit()
    return status


@router.post("/scheduler/recheck-saved")
def scheduler_recheck_saved(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Recheck current user's saved/shortlisted job URLs for expired listings."""
    from automation.scheduler import scheduled_recheck_saved_jobs

    return scheduled_recheck_saved_jobs(user_id=current_user.id)


@router.post("/auto-apply/run")
def run_auto_apply_batch_endpoint(
    max_jobs: int = Query(default=3, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Run Auto-Apply Agent across eligible high-match jobs under user's explicit mode/rules."""
    from agents.auto_apply_agent import run_auto_apply_batch

    return run_auto_apply_batch(db=db, user_id=current_user.id, max_jobs=max_jobs)


@router.post("/automation/pause-all")
def pause_all_automation(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Pause ALL automation rules for current_user and pause the background scheduler."""
    from automation.scheduler import pause_scheduler

    rules = (
        db.query(AutomationRule)
        .filter(AutomationRule.user_id == current_user.id)
        .all()
    )
    for r in rules:
        r.enabled = False
        r.require_approval = True
        cfg = dict(r.config or {})
        if r.rule_name == "auto_reply_routine_emails":
            cfg["email_assistant_enabled"] = False
            cfg["email_mode"] = "draft_only"
        elif r.rule_name == "auto_submit_applications":
            cfg["approval_mode"] = "approval"
        r.config = cfg

    scheduler = pause_scheduler()
    log_activity(
        db,
        agent_name="PrivacyControl",
        action="pause_all_automation",
        summary=f"Paused all {len(rules)} automation rules and background scheduler.",
        user_id=current_user.id,
    )
    db.commit()
    return {"paused_all": True, "rules_updated": len(rules), "scheduler": scheduler}


@router.post("/automation/resume-all")
def resume_safe_automation(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Resume scheduler & safe discovery/email-drafting without enabling auto-submit or auto-send."""
    from automation.scheduler import resume_scheduler

    disc = (
        db.query(AutomationRule)
        .filter(
            AutomationRule.user_id == current_user.id,
            AutomationRule.rule_name == "auto_job_discovery",
        )
        .first()
    )
    if disc:
        disc.enabled = True
    email_r = (
        db.query(AutomationRule)
        .filter(
            AutomationRule.user_id == current_user.id,
            AutomationRule.rule_name == "auto_reply_routine_emails",
        )
        .first()
    )
    if email_r:
        cfg = dict(email_r.config or {})
        cfg["email_assistant_enabled"] = True
        email_r.config = cfg

    scheduler = resume_scheduler()
    log_activity(
        db,
        agent_name="PrivacyControl",
        action="resume_safe_automation",
        summary="Resumed safe discovery/drafting and scheduler (auto-submit & auto-send remain gated).",
        user_id=current_user.id,
    )
    db.commit()
    return {"resumed_safe": True, "scheduler": scheduler}


@router.get("/health-monitor")
def reliability_health_monitor(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Monitor OAuth connection health, scheduler state, and recent agent errors/blocks."""
    from automation.scheduler import get_scheduler_status
    from database.models import ActivityLog
    from services.oauth_service import get_google_connection_status

    oauth = get_google_connection_status(db, user_id=current_user.id)
    scheduler = get_scheduler_status()
    errors = (
        db.query(ActivityLog)
        .filter(
            ActivityLog.user_id == current_user.id,
            ActivityLog.status.in_(["error", "blocked"]),
        )
        .order_by(ActivityLog.created_at.desc())
        .limit(10)
        .all()
    )
    return {
        "oauth": oauth,
        "scheduler": scheduler,
        "recent_failures_count": len(errors),
        "recent_failures": [
            {
                "id": e.id,
                "agent_name": e.agent_name,
                "action": e.action,
                "status": e.status,
                "summary": e.summary,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in errors
        ],
    }
