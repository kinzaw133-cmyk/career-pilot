"""Tests for all 8 CareerPilot AI agents, LangGraph orchestrator, and APScheduler."""

from datetime import datetime, timedelta, timezone

import pytest

from agents.application_agent import prepare_application_for_job
from agents.communication_agent import process_recruiter_message
from agents.orchestrator import run_careerpilot_workflow
from automation.scheduler import get_scheduler, register_jobs
from config.settings import get_settings
from database.session import SessionLocal, init_db, reset_engine
from services.application_service import approve_application, submit_application
from services.communication_service import ingest_message


@pytest.fixture()
def db_session(tmp_path):
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    engine = reset_engine("sqlite:///:memory:")
    init_db(engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_langgraph_full_cycle_orchestration(db_session):
    result = run_careerpilot_workflow(
        db=db_session,
        workflow="full_cycle",
        query="Junior Full-Stack Developer",
        sources=["sample"],
        min_score=70.0,
        max_applications=2,
    )
    assert result["workflow"] == "full_cycle"
    assert result["steps_completed"] == [
        "profile_agent",
        "job_finder_agent",
        "job_analyzer_agent",
        "application_agent",
        "availability_agent",
        "communication_agent",
        "followup_agent",
    ]
    assert len(result["discovered_job_ids"]) == 5
    assert len(result["analyzed_job_ids"]) == 5
    assert len(result["prepared_application_ids"]) == 2
    assert len(result["proposed_slots"]) >= 1


def test_followup_agent_detects_stale_application_via_orchestrator(db_session):
    disc = run_careerpilot_workflow(
        db=db_session,
        workflow="discover_and_analyze",
        sources=["sample"],
    )
    app = prepare_application_for_job(db_session, disc["discovered_job_ids"][0])
    approve_application(db_session, app.id, user_id=app.user_id)
    submit_application(db_session, app.id, user_id=app.user_id)

    # Backdate submitted_at & last_contact_at by 8 days
    stale_dt = datetime.now(timezone.utc) - timedelta(days=8)
    app.submitted_at = stale_dt
    app.last_contact_at = stale_dt
    db_session.commit()

    fu_res = run_careerpilot_workflow(db=db_session, workflow="followup_sweep")
    assert len(fu_res["followup_ids"]) == 1


def test_communication_agent_attaches_cv_and_slots_on_invite(db_session):
    disc = run_careerpilot_workflow(
        db=db_session, workflow="discover_and_analyze", sources=["sample"]
    )
    app = prepare_application_for_job(db_session, disc["discovered_job_ids"][0])

    msg, _ = ingest_message(
        db_session,
        {
            "sender_name": "Recruiter Ali",
            "sender_email": "ali@novastack.example.com",
            "subject": "Interview invite & CV request — NovaStack Labs",
            "body": "Please send your CV, portfolio, and your availability next week for an interview.",
            "application_id": app.id,
        },
    )
    processed = process_recruiter_message(db_session, msg.id)
    assert processed is not None
    assert processed.classification == "interview_invite"
    assert processed.status == "draft_pending_approval"
    assert processed.attached_cv_id is not None
    assert len(processed.proposed_slots) >= 1
    assert "https://kinzanoor-portfoli.vercel.app/" in processed.draft_reply


def test_apscheduler_registers_three_jobs():
    from automation.scheduler import get_scheduler_status

    scheduler = get_scheduler()
    register_jobs(scheduler)
    job_ids = {j.id for j in scheduler.get_jobs()}
    assert {
        "careerpilot_job_discovery",
        "careerpilot_email_sync",
        "careerpilot_followup_scan",
    }.issubset(job_ids)
    status = get_scheduler_status()
    assert len(status["jobs"]) >= 3


def test_apscheduler_start_and_shutdown_lifecycle():
    from automation.scheduler import get_scheduler_status, shutdown_scheduler, start_scheduler

    scheduler = start_scheduler()
    assert scheduler.running is True
    status = get_scheduler_status()
    assert status["running"] is True
    shutdown_scheduler()


def test_langgraph_and_agents_use_ollama_qwen25(db_session, monkeypatch):
    import json
    import httpx
    from database.models import JobAnalysis

    class FakeResp:
        status_code = 200
        text = ""

        def __init__(self, content_dict: dict):
            self._payload = {"message": {"content": json.dumps(content_dict)}}

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def fake_ollama_post(self, url, json=None, **kwargs):
        assert json["model"] == "qwen2.5"
        sys_msg = json["messages"][0]["content"].lower()
        if "why the selected cv" in sys_msg:
            return FakeResp({"selection_reason": "Qwen2.5 matched Next.js & TypeScript CV."})
        if "technical career analyst" in sys_msg:
            return FakeResp(
                {
                    "compatibility_score": 89,
                    "recommendation": "strong_match",
                    "matching_skills": ["Next.js", "TypeScript", "Supabase"],
                    "missing_skills": [],
                    "relevant_projects": ["Nimza", "EduVista"],
                    "strengths": ["Strong full-stack match"],
                    "gaps": [],
                    "reasoning": "Evaluated via Qwen2.5.",
                }
            )
        if "truthful job application assistant" in sys_msg:
            return FakeResp(
                {
                    "customized_cv_markdown": "# Kinza Noor\nBuilt Nimza and EduVista.",
                    "cover_letter": "Dear Team, I built Nimza and EduVista using Next.js and Supabase.",
                    "application_answers": {"Why this role?": "Matches my Next.js and Supabase projects."},
                }
            )
        return FakeResp({"subject": "Follow-up", "draft_message": "Checking in politely."})

    settings = get_settings()
    monkeypatch.setattr(settings, "ollama_enabled", True)
    monkeypatch.setattr(settings, "ollama_model", "qwen2.5")
    monkeypatch.setattr(settings, "ollama_fallback_model", "llama3.2")
    monkeypatch.setattr(settings, "ollama_base_url", "http://localhost:11434")
    monkeypatch.setattr(settings, "ollama_local_only", True)
    monkeypatch.setattr(httpx.Client, "post", fake_ollama_post)
    from integrations.ollama_client import OllamaClient

    OllamaClient.clear_connection_cache()

    res = run_careerpilot_workflow(
        db=db_session,
        workflow="full_cycle",
        sources=["sample"],
        min_score=75.0,
        max_applications=1,
    )
    assert len(res["analyzed_job_ids"]) == 5
    assert len(res["prepared_application_ids"]) == 1
    analysis = (
        db_session.query(JobAnalysis)
        .filter(JobAnalysis.job_id == res["analyzed_job_ids"][0])
        .first()
    )
    assert analysis is not None
    assert analysis.model_used == "ollama:qwen2.5"
