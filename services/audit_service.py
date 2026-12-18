"""Audit logging service for recording agent executions, approvals, and safety events."""

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import ActivityLog, User

logger = logging.getLogger("careerpilot.audit")


def _resolve_activity_user_id(db: Session, user_id: Optional[int] = None) -> int:
    if user_id is not None:
        return user_id
    uid = db.query(User.id).order_by(User.id.asc()).scalar()
    if uid is not None:
        return int(uid)
    from database.session import seed_defaults

    seed_defaults(db)
    uid = db.query(User.id).order_by(User.id.asc()).scalar()
    return int(uid) if uid is not None else 1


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
    """Persist a user-scoped auditable activity record."""
    resolved_uid = _resolve_activity_user_id(db, user_id)
    entry = ActivityLog(
        user_id=resolved_uid,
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
    logger.info("[u:%s %s] %s (%s): %s", resolved_uid, agent_name, action, status, summary)
    return entry


def list_recent_activity(
    db: Session,
    limit: int = 30,
    agent_name: Optional[str] = None,
    user_id: Optional[int] = None,
) -> List[ActivityLog]:
    """Retrieve recent audit trail entries, scoped to user_id when provided."""
    query = db.query(ActivityLog)
    if user_id is not None:
        query = query.filter(ActivityLog.user_id == user_id)
    if agent_name:
        query = query.filter(ActivityLog.agent_name == agent_name)
    return query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).limit(limit).all()
