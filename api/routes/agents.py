"""Per-user LangGraph agent orchestration, automation rules, and activity audit endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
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


@router.post("/orchestrate")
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
    for key, val in updates.items():
        setattr(rule, key, val)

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
        return {"running": False, "jobs": []}
