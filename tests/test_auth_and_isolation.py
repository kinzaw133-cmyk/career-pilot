"""Tests for multi-user authentication, tenant isolation, PDF export, OAuth tokens, and Ollama Cloud."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from config.settings import get_settings
from database.models import Profile, User
from database.session import SessionLocal, init_db, reset_engine
from services.auth_service import (
    AuthenticationError,
    authenticate_user,
    create_access_token,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    register_user,
)
from services.oauth_service import save_user_google_token


def test_user_registration_isolation_and_login(tmp_path):
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_auth.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)

    with SessionLocal() as db:
        u1 = register_user(
            db,
            email="alice@example.com",
            password="StrongPassword123!",
            full_name="Alice Dev",
            profession="Backend Python Engineer",
        )
        u2 = register_user(
            db,
            email="bob@example.com",
            password="AnotherPassword123!",
            full_name="Bob Builder",
            profession="Frontend React Engineer",
        )
        assert u1.id != u2.id

        p1 = db.query(Profile).filter(Profile.user_id == u1.id).first()
        p2 = db.query(Profile).filter(Profile.user_id == u2.id).first()
        assert p1 is not None and p2 is not None
        assert p1.full_name == "Alice Dev"
        assert p2.full_name == "Bob Builder"
        assert p1.skills == []
        assert p2.skills == []

        with pytest.raises(AuthenticationError):
            register_user(db, email="ALICE@example.com", password="StrongPassword123!", full_name="Dup")

        authed = authenticate_user(db, "alice@example.com", "StrongPassword123!")
        assert authed.id == u1.id

        with pytest.raises(AuthenticationError):
            authenticate_user(db, "alice@example.com", "WrongPass123!")


def test_jwt_token_and_oauth_fernet_encryption_roundtrip():
    token = create_access_token(user_id=42, email="user42@example.com")
    claims = decode_access_token(token)
    assert claims["sub"] == "42"
    assert claims["email"] == "user42@example.com"

    raw_oauth = '{"token": "ya29.secret", "refresh_token": "1//refresh-secret"}'
    enc = encrypt_secret(raw_oauth)
    assert "ya29.secret" not in enc
    assert decrypt_secret(enc) == raw_oauth


def test_multi_user_api_isolation_onboarding_and_pdf_export(tmp_path):
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_api_iso.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)
    app = create_app()

    with TestClient(app) as client:
        # 1. Protected routes reject unauthenticated requests cleanly
        assert client.get("/api/profile").status_code == 401
        assert client.get("/api/jobs").status_code == 401
        assert client.get("/api/applications").status_code == 401

        # 2. Register Alice (User A) and Bob (User B)
        alice_reg = client.post(
            "/api/auth/register",
            json={
                "email": "alice.saas@example.com",
                "password": "AlicePassword123!",
                "full_name": "Alice Mercer",
                "profession": "Data Analyst",
                "location": "London, UK",
                "work_preference": "hybrid",
                "salary_expectation": "$85k",
                "experience_years": 2.0,
                "desired_roles": ["Data Analyst", "BI Analyst"],
                "skills": ["Python", "SQL", "Tableau", "Pandas"],
                "portfolio_url": "https://alicemercer.dev",
            },
        )
        assert alice_reg.status_code == 201
        alice_token = alice_reg.json()["access_token"]
        alice_headers = {"Authorization": f"Bearer {alice_token}"}

        bob_reg = client.post(
            "/api/auth/register",
            json={
                "email": "bob.saas@example.com",
                "password": "BobPassword123!",
                "full_name": "Bob Carter",
                "profession": "Frontend Engineer",
            },
        )
        assert bob_reg.status_code == 201
        bob_token = bob_reg.json()["access_token"]
        bob_headers = {"Authorization": f"Bearer {bob_token}"}

        # Complete onboarding for Bob via /api/auth/onboarding
        onboard = client.post(
            "/api/auth/onboarding",
            headers=bob_headers,
            json={
                "skills": ["TypeScript", "React", "Next.js"],
                "desired_roles": ["Frontend Developer"],
                "work_preference": "remote",
                "location": "Austin, TX",
            },
        )
        assert onboard.status_code == 200
        assert onboard.json()["onboarding_completed"] is True

        # 3. Alice creates a job, uploads a CV, prepares an application, and downloads PDFs
        cv_up = client.post(
            "/api/cv/upload",
            headers=alice_headers,
            files={"file": ("alice_cv.txt", b"Alice Mercer\nSkills: Python, SQL, Tableau, Pandas", "text/plain")},
            data={"title": "Alice Data CV", "role_focus": "Data Analyst", "is_default": "true"},
        )
        assert cv_up.status_code == 201
        alice_cv_id = cv_up.json()["id"]
        # Confirm CV stored in user-isolated subfolder
        assert f"user_{alice_reg.json()['user']['id']}" in Path(cv_up.json()["stored_path"]).as_posix()

        job_res = client.post(
            "/api/jobs",
            headers=alice_headers,
            json={
                "title": "Junior Data Analyst",
                "company": "MetricFlow",
                "location": "London, UK",
                "remote_type": "hybrid",
                "description": "Analyze metrics using SQL, Python, Pandas, and Tableau.",
                "skills_required": ["SQL", "Python", "Tableau"],
            },
        )
        assert job_res.status_code == 201
        alice_job_id = job_res.json()["job"]["id"]

        prep_res = client.post(
            "/api/applications/prepare",
            headers=alice_headers,
            json={"job_id": alice_job_id},
        )
        assert prep_res.status_code == 201
        app_data = prep_res.json()
        alice_app_id = app_data["id"]
        assert "Alice Mercer" in app_data["cover_letter"]
        # Never leak another user's projects into Alice's tailored documents
        assert "Nimza" not in app_data["cover_letter"]

        cv_pdf = client.get(
            f"/api/applications/{alice_app_id}/download-cv-pdf",
            headers=alice_headers,
        )
        assert cv_pdf.status_code == 200
        assert cv_pdf.headers["content-type"].startswith("application/pdf")
        assert cv_pdf.content.startswith(b"%PDF-")

        cl_pdf = client.get(
            f"/api/applications/{alice_app_id}/download-cover-letter-pdf",
            headers=alice_headers,
        )
        assert cl_pdf.status_code == 200
        assert cl_pdf.content.startswith(b"%PDF-")

        # 4. Cross-user isolation: Bob sees zero of Alice's data & gets 404 on direct ID access
        assert client.get("/api/jobs", headers=bob_headers).json() == []
        assert client.get("/api/cv", headers=bob_headers).json() == []
        assert client.get("/api/applications", headers=bob_headers).json() == []
        assert client.get(f"/api/jobs/{alice_job_id}", headers=bob_headers).status_code == 404
        assert client.get(f"/api/cv/{alice_cv_id}/download", headers=bob_headers).status_code == 404
        assert (
            client.get(
                f"/api/applications/{alice_app_id}/download-cv-pdf", headers=bob_headers
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/applications/{alice_app_id}/approve", headers=bob_headers, json={}
            ).status_code
            == 404
        )

        # 5. Per-user OAuth token isolation
        alice_uid = alice_reg.json()["user"]["id"]
        with SessionLocal() as db:
            save_user_google_token(
                db,
                user_id=alice_uid,
                token_json='{"token": "alice-tok", "refresh_token": "alice-ref"}',
                account_email="alice.gmail@example.com",
            )

        alice_oauth = client.get("/api/oauth/google/status", headers=alice_headers).json()
        bob_oauth = client.get("/api/oauth/google/status", headers=bob_headers).json()
        assert alice_oauth["connected"] is True
        assert alice_oauth["account_email"] == "alice.gmail@example.com"
        assert bob_oauth["connected"] is False

        disc = client.delete("/api/oauth/google/disconnect", headers=alice_headers)
        assert disc.status_code == 200
        assert client.get("/api/oauth/google/status", headers=alice_headers).json()["connected"] is False


def test_ollama_cloud_bearer_chat_and_fallback(monkeypatch):
    import httpx
    from integrations.ollama_client import OllamaClient

    captured = {}

    class FakeCloudResponse:
        status_code = 200
        text = "ok"

        def raise_for_status(self):
            return None

        def json(self):
            return {"message": {"content": '{"compatibility_score": 94, "recommendation": "strong_match"}'}}

    def fake_post(self, url, json=None, headers=None, **kwargs):
        captured["url"] = url
        captured["model"] = (json or {}).get("model")
        captured["auth"] = (headers or {}).get("Authorization")
        return FakeCloudResponse()

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    OllamaClient.clear_connection_cache()
    client = OllamaClient(
        enabled=False,
        cloud_enabled=True,
        cloud_url="https://ollama.com/api",
        cloud_model="deepseek-v4.1-flash",
        api_key="test-cloud-key",
    )
    assert client.is_configured is True
    out = client.chat_json("sys", "user", lambda: {"compatibility_score": 0})
    assert captured["url"] == "https://ollama.com/api/chat"
    assert captured["model"] == "deepseek-v4.1-flash"
    assert captured["auth"] == "Bearer test-cloud-key"
    assert out["compatibility_score"] == 94
    assert out["_model_used"] == "ollama-cloud:deepseek-v4.1-flash"
