"""Audit logging service for recording agent executions, approvals, and safety events."""

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import ActivityLog

logger = logging.getLogger("careerpilot.audit")


def log_activity(
    db: Session,
    agent_name: str,
    action: str,
    summary: str,
    status: str = "success",
    workflow_run_id: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
    user_id: Optional[int] = None,
) -> ActivityLog:
    """Persist an activity record for its explicitly identified user."""

    if user_id is None:
        raise ValueError("user_id is required when logging activity.")

    entry = ActivityLog(
        user_id=user_id,
        workflow_run_id=workflow_run_id,
        agent_name=agent_name,
        action=action,
        status=status,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        details=details or {},
    )

    db.add(entry)
    db.flush()

    logger.info(
        "[u:%s %s] %s (%s): %s",
        user_id,
        agent_name,
        action,
        status,
        summary,
    )

    return entry


def list_recent_activity(
    db: Session,
    user_id: int,
    limit: int = 30,
    agent_name: Optional[str] = None,
) -> List[ActivityLog]:
    """Retrieve recent activity belonging only to the specified user."""

    query = db.query(ActivityLog).filter(
        ActivityLog.user_id == user_id
    )

    if agent_name:
        query = query.filter(ActivityLog.agent_name == agent_name)

    return (
        query.order_by(
            ActivityLog.created_at.desc(),
            ActivityLog.id.desc(),
        )
        .limit(limit)
        .all()
    )




