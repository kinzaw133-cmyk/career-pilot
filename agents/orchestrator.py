"""Centralized LangGraph StateGraph orchestrator coordinating per-user CareerPilot AI agents."""

from typing import Any, Dict, List, Optional
import uuid

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from agents.application_agent import prepare_top_matched_applications
from agents.availability_agent import propose_interview_slots
from agents.communication_agent import sync_and_process_inbox
from agents.followup_agent import scan_and_prepare_followups
from agents.job_analyzer_agent import analyze_jobs_for_profile
from agents.job_finder_agent import discover_jobs
from agents.profile_agent import load_profile_context
from agents.state import CareerPilotState
from services.audit_service import log_activity
from services.profile_service import resolve_user_id


def _get_db(config: RunnableConfig) -> Session:
    db = config.get("configurable", {}).get("db")
    if db is None:
        raise RuntimeError("Database session missing from LangGraph RunnableConfig.")
    return db


def _get_user_id(state: CareerPilotState, config: RunnableConfig) -> Optional[int]:
    return state.get("user_id") or config.get("configurable", {}).get("user_id")


def profile_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    snapshot = load_profile_context(
        db, workflow_run_id=state.get("workflow_run_id"), user_id=uid
    )
    steps = list(state.get("steps_completed", [])) + ["profile_agent"]
    return {"profile_snapshot": snapshot, "steps_completed": steps}


def job_finder_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    res = discover_jobs(
        db=db,
        sources=state.get("sources") or None,
        query=state.get("query", "Junior Full-Stack Developer"),
        workflow_run_id=state.get("workflow_run_id"),
        user_id=uid,
    )
    steps = list(state.get("steps_completed", [])) + ["job_finder_agent"]
    errors = list(state.get("errors", [])) + res.get("errors", [])
    return {
        "discovered_job_ids": res.get("job_ids", []),
        "steps_completed": steps,
        "errors": errors,
    }


def job_analyzer_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    res = analyze_jobs_for_profile(
        db=db,
        job_ids=state.get("discovered_job_ids") or None,
        workflow_run_id=state.get("workflow_run_id"),
        user_id=uid,
    )
    steps = list(state.get("steps_completed", [])) + ["job_analyzer_agent"]
    return {
        "analyzed_job_ids": res.get("job_ids", []),
        "steps_completed": steps,
    }


def application_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    res = prepare_top_matched_applications(
        db=db,
        min_score=float(state.get("min_score", 75.0)),
        max_count=int(state.get("max_applications", 3)),
        workflow_run_id=state.get("workflow_run_id"),
        user_id=uid,
    )
    steps = list(state.get("steps_completed", [])) + ["application_agent"]
    return {
        "prepared_application_ids": res.get("prepared_application_ids", []),
        "steps_completed": steps,
    }


def availability_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    res = propose_interview_slots(
        db=db, workflow_run_id=state.get("workflow_run_id"), user_id=uid
    )
    steps = list(state.get("steps_completed", [])) + ["availability_agent"]
    return {
        "proposed_slots": res.get("slots", []),
        "steps_completed": steps,
    }


def communication_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    res = sync_and_process_inbox(
        db=db, workflow_run_id=state.get("workflow_run_id"), user_id=uid
    )
    steps = list(state.get("steps_completed", [])) + ["communication_agent"]
    return {
        "synced_message_ids": res.get("processed_message_ids", []),
        "interview_invite_message_ids": res.get("interview_invite_message_ids", []),
        "steps_completed": steps,
    }


def followup_node(state: CareerPilotState, config: RunnableConfig) -> CareerPilotState:
    db = _get_db(config)
    uid = _get_user_id(state, config)
    res = scan_and_prepare_followups(
        db=db, workflow_run_id=state.get("workflow_run_id"), user_id=uid
    )
    steps = list(state.get("steps_completed", [])) + ["followup_agent"]
    return {
        "followup_ids": res.get("followup_ids", []),
        "steps_completed": steps,
    }


def _route_after_profile(state: CareerPilotState) -> str:
    wf = state.get("workflow", "full_cycle")
    if wf in ("full_cycle", "discover_and_analyze"):
        return "job_finder_node"
    if wf == "prepare_top_matches":
        return "application_node"
    if wf == "sync_inbox":
        return "availability_node"
    if wf == "followup_sweep":
        return "followup_node"
    return END


def _route_after_analyzer(state: CareerPilotState) -> str:
    if state.get("workflow") == "full_cycle":
        return "application_node"
    return END


def _route_after_application(state: CareerPilotState) -> str:
    if state.get("workflow") == "full_cycle":
        return "availability_node"
    return END


def _route_after_communication(state: CareerPilotState) -> str:
    if state.get("workflow") == "full_cycle":
        return "followup_node"
    return END


def build_careerpilot_graph():
    """Compile the centralized LangGraph workflow connecting all agents."""
    graph = StateGraph(CareerPilotState)

    graph.add_node("profile_node", profile_node)
    graph.add_node("job_finder_node", job_finder_node)
    graph.add_node("job_analyzer_node", job_analyzer_node)
    graph.add_node("application_node", application_node)
    graph.add_node("availability_node", availability_node)
    graph.add_node("communication_node", communication_node)
    graph.add_node("followup_node", followup_node)

    graph.add_edge(START, "profile_node")
    graph.add_conditional_edges(
        "profile_node",
        _route_after_profile,
        {
            "job_finder_node": "job_finder_node",
            "application_node": "application_node",
            "availability_node": "availability_node",
            "followup_node": "followup_node",
            END: END,
        },
    )
    graph.add_edge("job_finder_node", "job_analyzer_node")
    graph.add_conditional_edges(
        "job_analyzer_node",
        _route_after_analyzer,
        {"application_node": "application_node", END: END},
    )
    graph.add_conditional_edges(
        "application_node",
        _route_after_application,
        {"availability_node": "availability_node", END: END},
    )
    graph.add_edge("availability_node", "communication_node")
    graph.add_conditional_edges(
        "communication_node",
        _route_after_communication,
        {"followup_node": "followup_node", END: END},
    )
    graph.add_edge("followup_node", END)

    return graph.compile()


_compiled_graph = build_careerpilot_graph()


def run_careerpilot_workflow(
    db: Session,
    workflow: str = "full_cycle",
    query: str = "Junior Full-Stack Developer",
    sources: Optional[List[str]] = None,
    min_score: float = 75.0,
    max_applications: int = 3,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Execute a LangGraph-orchestrated workflow run scoped to user_id."""
    uid = resolve_user_id(db, user_id)
    run_id = f"run-{uuid.uuid4().hex[:10]}"
    initial_state: CareerPilotState = {
        "user_id": uid,
        "workflow_run_id": run_id,
        "workflow": workflow,
        "query": query,
        "sources": sources or [],
        "min_score": min_score,
        "max_applications": max_applications,
        "steps_completed": [],
        "errors": [],
    }

    log_activity(
        db,
        agent_name="LangGraphOrchestrator",
        action="workflow_start",
        summary=f"Started '{workflow}' workflow ({run_id}).",
        workflow_run_id=run_id,
        user_id=uid,
    )
    db.commit()

    last_exc: Optional[Exception] = None
    final_state: Dict[str, Any] = {}
    for attempt in range(1, 3):
        try:
            final_state = _compiled_graph.invoke(
                initial_state, config={"configurable": {"db": db, "user_id": uid}}
            )
            last_exc = None
            break
        except Exception as exc:
            last_exc = exc
            db.rollback()
            log_activity(
                db,
                agent_name="LangGraphOrchestrator",
                action="workflow_retry" if attempt == 1 else "workflow_failed",
                status="warning" if attempt == 1 else "error",
                summary=f"Workflow '{workflow}' ({run_id}) attempt {attempt} failed: {exc}",
                workflow_run_id=run_id,
                user_id=uid,
            )
            db.commit()
    if last_exc is not None:
        raise last_exc

    log_activity(
        db,
        agent_name="LangGraphOrchestrator",
        action="workflow_complete",
        summary=f"Completed '{workflow}' workflow ({run_id}): steps={final_state.get('steps_completed', [])}.",
        workflow_run_id=run_id,
        user_id=uid,
    )
    db.commit()

    return {
        "workflow_run_id": run_id,
        "workflow": workflow,
        "steps_completed": final_state.get("steps_completed", []),
        "discovered_job_ids": final_state.get("discovered_job_ids", []),
        "analyzed_job_ids": final_state.get("analyzed_job_ids", []),
        "prepared_application_ids": final_state.get("prepared_application_ids", []),
        "synced_message_ids": final_state.get("synced_message_ids", []),
        "proposed_slots": final_state.get("proposed_slots", []),
        "followup_ids": final_state.get("followup_ids", []),
        "errors": final_state.get("errors", []),
    }
