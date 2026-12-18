"""LangGraph shared state definitions for CareerPilot AI orchestration."""

from typing import Any, Dict, List, Optional, TypedDict


class CareerPilotState(TypedDict, total=False):
    """Centralized workflow state passed across LangGraph agent nodes."""

    user_id: Optional[int]
    workflow_run_id: str
    workflow: str
    query: str
    sources: List[str]
    min_score: float
    max_applications: int
    profile_snapshot: Dict[str, Any]
    discovered_job_ids: List[int]
    analyzed_job_ids: List[int]
    prepared_application_ids: List[int]
    synced_message_ids: List[int]
    interview_invite_message_ids: List[int]
    proposed_slots: List[Dict[str, Any]]
    followup_ids: List[int]
    steps_completed: List[str]
    errors: List[str]
    next_step: str
