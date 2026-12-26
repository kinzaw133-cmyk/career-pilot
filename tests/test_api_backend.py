"""Backend API tests covering health, profile, jobs, applications, messages, interviews, rules, and dashboard."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from config.settings import get_settings
from database.session import init_db, reset_engine


@pytest.fixture()
def client(tmp_path) -> TestClient:
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_careerpilot.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)
    app = create_app()
    with TestClient(app) as c:
        login_res = c.post(
            "/api/auth/login",
            json={"email": "kinzaw133@gmail.com", "password": "CareerPilotDemo123!"},
        )
        assert login_res.status_code == 200
        c.headers.update({"Authorization": f"Bearer {login_res.json()['access_token']}"})
        yield c


def test_health_and_profile_endpoints(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"]["status"] == "healthy"
    assert body["integrations"]["llm_provider"] == "ollama"
    assert body["integrations"]["ollama_model"] == "qwen2.5"
    assert body["integrations"]["ollama_local_only"] is True
    assert "ollama_resolved_model" in body["integrations"]
    assert body["integrations"]["ollama_fallback_model"] == "llama3.2"
    assert body["safety"]["require_application_approval"] is True

    prof_res = client.get("/api/profile")
    assert prof_res.status_code == 200
    prof = prof_res.json()
    assert prof["full_name"] == "Kinza Noor"
    assert prof["portfolio_url"] == "https://kinzanoor-portfoli.vercel.app/"
    assert len(prof["projects"]) == 7

    upd_res = client.put(
        "/api/profile",
        json={"location": "Karachi, Pakistan (Remote)"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["location"] == "Karachi, Pakistan (Remote)"


def test_jobs_crud_and_dashboard_summary(client: TestClient):
    create_res = client.post(
        "/api/jobs",
        json={
            "title": "Junior Full-Stack Engineer",
            "company": "TestStack Inc",
            "location": "Remote",
            "remote_type": "remote",
            "experience_level": "junior",
            "description": "Looking for Next.js, React.js, TypeScript, Supabase, PostgreSQL.",
            "skills_required": ["Next.js", "React.js", "TypeScript", "Supabase", "PostgreSQL"],
        },
    )
    assert create_res.status_code == 201
    job_id = create_res.json()["job"]["id"]

    list_res = client.get("/api/jobs")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    patch_res = client.patch(
        f"/api/jobs/{job_id}/status", json={"status": "shortlisted"}
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "shortlisted"

    dash_res = client.get("/api/dashboard/summary")
    assert dash_res.status_code == 200
    assert dash_res.json()["stats"]["total_jobs"] == 1


def test_messages_interviews_and_rules_endpoints(client: TestClient):
    msg_res = client.post(
        "/api/messages/ingest",
        json={
            "sender_name": "Jane Recruiter",
            "sender_email": "jane@novastack.example.com",
            "subject": "Interview & CV Request for Junior Full-Stack Developer",
            "body": "Hi Kinza! Please share your latest CV, portfolio link, and availability next week.",
            "auto_draft": True,
        },
    )
    assert msg_res.status_code == 201
    msg_data = msg_res.json()
    msg_id = msg_data["id"]
    assert msg_data["attached_cv_id"] is not None
    assert "https://kinzanoor-portfoli.vercel.app/" in msg_data["attached_portfolio_links"]

    send_res = client.post(
        f"/api/messages/{msg_id}/approve-send",
        json={"edited_reply": "Thank you! Please find my CV and portfolio attached."},
    )
    assert send_res.status_code == 200
    assert send_res.json()["status"] == "sent"
    assert send_res.json()["approved_by_user"] is True

    rules_res = client.get("/api/agents/rules")
    assert rules_res.status_code == 200
    rule_names = {r["rule_name"] for r in rules_res.json()}
    assert "auto_submit_applications" in rule_names

    upd_rule = client.put(
        "/api/agents/rules/auto_prepare_applications",
        json={"enabled": True, "min_compatibility_score": 80.0},
    )
    assert upd_rule.status_code == 200
    assert upd_rule.json()["enabled"] is True

    from database.session import SessionLocal
    from services.application_service import approve_application, create_application_draft
    from services.job_service import upsert_discovered_job
    from services.profile_service import get_active_profile

    with SessionLocal() as db:
        profile = get_active_profile(db)
        job, _ = upsert_discovered_job(
            db, {"title": "Junior Engineer", "company": "InterviewCo", "source": "manual"}
        )
        db.commit()
        app = create_application_draft(
            db, job=job, profile=profile, customized_cv_markdown="CV", cover_letter="CL"
        )
        approve_application(db, app.id, user_id=profile.user_id)
        app_id, job_id = app.id, job.id

    start = datetime.now(timezone.utc) + timedelta(days=2)
    end = start + timedelta(minutes=45)
    iv_res = client.post(
        "/api/interviews",
        json={
            "application_id": app_id,
            "job_id": job_id,
            "title": "Technical Screen - InterviewCo",
            "interviewer_email": "lead@interviewco.example.com",
            "scheduled_start": start.isoformat(),
            "scheduled_end": end.isoformat(),
            "status": "scheduled",
        },
    )
    assert iv_res.status_code == 201
    assert iv_res.json()["status"] == "scheduled"


def test_vercel_cors_and_private_network_access_headers(client: TestClient):
    preflight = client.options(
        "/api/auth/register",
        headers={
            "Origin": "https://career-pilot6.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "https://career-pilot6.vercel.app"
    assert preflight.headers.get("access-control-allow-private-network") == "true"

    blocked = client.options(
        "/api/auth/register",
        headers={
            "Origin": "https://untrusted-origin.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert blocked.status_code == 400
    assert "access-control-allow-origin" not in blocked.headers


def test_register_normalizes_github_url_to_username(client: TestClient):
    res = client.post(
        "/api/auth/register",
        json={
            "email": "new.dev.github@example.com",
            "password": "StrongPassword123!",
            "full_name": "Sara Khan",
            "profession": "Full-Stack Developer",
            "github_username": "https://github.com/kinzaw133-cmyk/",
            "portfolio_url": "https://kinzanoor-portfoli.vercel.app/",
        },
    )
    assert res.status_code == 201
    assert res.json()["profile"]["github_username"] == "kinzaw133-cmyk"
