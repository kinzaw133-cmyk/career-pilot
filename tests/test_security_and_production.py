"""Production hardening tests: headers, errors, rate limits, RBAC, pagination, retries, and migration 0005."""

import httpx
from fastapi import APIRouter
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect

from alembic import command
from alembic.config import Config
from api.main import create_app
from api.rate_limit import reset_rate_limits
from config.settings import get_settings
from database.session import SessionLocal, init_db, reset_engine
from integrations.job_scraper import JobScraper
from services.application_service import create_application_draft
from services.job_service import upsert_discovered_job
from services.profile_service import get_active_profile


@pytest.fixture()
def prod_client(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "cv_storage_dir", str(tmp_path / "cvs"))
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 20)
    monkeypatch.setattr(settings, "admin_emails", "admin@example.com")
    reset_rate_limits()

    db_file = tmp_path / "prod_test.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)

    app = create_app()
    # Add a synthetic route to verify unhandled exception handler hides stack traces
    crash_router = APIRouter()

    @crash_router.get("/__test_crash")
    def _boom():
        raise RuntimeError("sensitive internal secret traceback marker")

    app.include_router(crash_router)

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client

    reset_rate_limits()


def test_security_headers_and_request_id(prod_client: TestClient):
    res = prod_client.get("/api/health", headers={"X-Request-ID": "trace-abc-1234"})
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "Permissions-Policy" in res.headers
    assert res.headers.get("X-Request-ID") == "trace-abc-1234"

    # Invalid request IDs are replaced safely
    res_bad = prod_client.get("/api/health", headers={"X-Request-ID": "bad\r\nid"})
    assert res_bad.status_code == 200
    assert res_bad.headers.get("X-Request-ID") != "bad\r\nid"
    assert len(res_bad.headers.get("X-Request-ID", "")) >= 8


def test_unhandled_exception_hides_traceback(prod_client: TestClient):
    res = prod_client.get("/__test_crash")
    assert res.status_code == 500
    body = res.json()
    assert body["detail"] == "An internal server error occurred."
    assert body.get("request_id")
    assert "sensitive internal secret" not in res.text
    assert res.headers.get("X-Request-ID") == body["request_id"]


def test_duplicate_register_returns_409_and_rbac_admin_overview(prod_client: TestClient):
    reg_user = prod_client.post(
        "/api/auth/register",
        json={
            "email": "member@example.com",
            "password": "StrongPassword123!",
            "full_name": "Regular Member",
        },
    )
    assert reg_user.status_code == 201
    user_data = reg_user.json()
    assert user_data["user"]["role"] == "user"
    user_headers = {"Authorization": f"Bearer {user_data['access_token']}"}

    # Duplicate email returns 409 Conflict (not 400)
    dup_res = prod_client.post(
        "/api/auth/register",
        json={
            "email": "member@example.com",
            "password": "StrongPassword123!",
            "full_name": "Regular Member",
        },
    )
    assert dup_res.status_code == 409

    # Non-admin denied on admin endpoint
    forbidden = prod_client.get("/api/admin/overview", headers=user_headers)
    assert forbidden.status_code == 403

    # Email listed in ADMIN_EMAILS gets admin role and access
    reg_admin = prod_client.post(
        "/api/auth/register",
        json={
            "email": "admin@example.com",
            "password": "StrongPassword123!",
            "full_name": "Platform Admin",
        },
    )
    assert reg_admin.status_code == 201
    admin_data = reg_admin.json()
    assert admin_data["user"]["role"] == "admin"
    admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

    ok = prod_client.get("/api/admin/overview", headers=admin_headers)
    assert ok.status_code == 200
    counts = ok.json()
    assert counts["total_users"] >= 2
    assert "total_applications" in counts


def test_auth_rate_limiting_returns_429_and_retry_after(prod_client: TestClient, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 2)
    reset_rate_limits()

    payload = {"email": "nobody@example.com", "password": "WrongPassword123!"}
    r1 = prod_client.post("/api/auth/login", json=payload)
    r2 = prod_client.post("/api/auth/login", json=payload)
    r3 = prod_client.post("/api/auth/login", json=payload)
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 429
    assert int(r3.headers.get("Retry-After", "0")) >= 1


def test_validate_production_security(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "enforce_production_secret", True)
    monkeypatch.setattr(
        settings, "auth_secret_key", "dev-only-change-in-production-careerpilot-secret"
    )
    with pytest.raises(RuntimeError, match="Insecure AUTH_SECRET_KEY"):
        settings.validate_production_security()

    monkeypatch.setattr(settings, "auth_secret_key", "too-short-secret")
    with pytest.raises(RuntimeError, match="Insecure AUTH_SECRET_KEY"):
        settings.validate_production_security()

    monkeypatch.setattr(settings, "auth_secret_key", "x" * 40)
    settings.validate_production_security()


def test_applications_pagination_is_user_isolated(prod_client: TestClient):
    u1 = prod_client.post(
        "/api/auth/register",
        json={"email": "p1@example.com", "password": "StrongPassword123!", "full_name": "P1"},
    ).json()
    u2 = prod_client.post(
        "/api/auth/register",
        json={"email": "p2@example.com", "password": "StrongPassword123!", "full_name": "P2"},
    ).json()

    with SessionLocal() as db:
        prof1 = get_active_profile(db, user_id=u1["user"]["id"])
        prof2 = get_active_profile(db, user_id=u2["user"]["id"])
        for idx in (1, 2):
            job, _ = upsert_discovered_job(
                db,
                {
                    "title": f"Python Role {idx}",
                    "company": f"Co {idx}",
                    "source": "manual",
                },
                user_id=prof1.user_id,
            )
            db.commit()
            create_application_draft(
                db, job=job, profile=prof1, customized_cv_markdown=f"CV {idx}", cover_letter="CL"
            )
        job_other, _ = upsert_discovered_job(
            db,
            {"title": "Other Role", "company": "OtherCo", "source": "manual"},
            user_id=prof2.user_id,
        )
        db.commit()
        create_application_draft(
            db, job=job_other, profile=prof2, customized_cv_markdown="Other CV", cover_letter="CL"
        )

    h1 = {"Authorization": f"Bearer {u1['access_token']}"}
    page1 = prod_client.get("/api/applications?limit=1&offset=0", headers=h1)
    page2 = prod_client.get("/api/applications?limit=1&offset=1", headers=h1)
    page3 = prod_client.get("/api/applications?limit=1&offset=2", headers=h1)
    assert page1.status_code == 200 and len(page1.json()) == 1
    assert page2.status_code == 200 and len(page2.json()) == 1
    assert page1.json()[0]["id"] != page2.json()[0]["id"]
    assert page3.status_code == 200 and page3.json() == []


def test_job_scraper_http_get_retries_transient_503(monkeypatch):
    calls = {"count": 0}

    def fake_get(self, url, params=None):
        calls["count"] += 1
        status_code = 503 if calls["count"] == 1 else 200
        req = httpx.Request("GET", url)
        return httpx.Response(status_code, json={"jobs": []}, request=req)

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    scraper = JobScraper()
    resp = scraper._http_get_with_retry(
        "https://example.com/jobs", max_attempts=2, backoff_seconds=0.0
    )
    assert resp.status_code == 200
    assert calls["count"] == 2


def test_alembic_0005_upgrades_temp_sqlite_with_role_and_indexes(tmp_path):
    temp_db = tmp_path / "alembic_check.db"
    db_url = f"sqlite:///{temp_db.as_posix()}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        assert "role" in user_cols

        expected_indexes = {
            "users": "ix_users_role",
            "jobs": "ix_jobs_user_status_discovered",
            "job_analyses": "ix_job_analyses_user_score",
            "applications": "ix_applications_user_status_created",
            "recruiter_messages": "ix_messages_user_status_received",
            "email_notifications": "ix_notifications_user_read_created",
            "interviews": "ix_interviews_user_status_start",
            "follow_ups": "ix_followups_user_status_due",
        }
        for table, idx_name in expected_indexes.items():
            names = {idx["name"] for idx in inspector.get_indexes(table)}
            assert idx_name in names, f"Missing index {idx_name} on {table}"
    finally:
        engine.dispose()


def test_alembic_fresh_migration_uses_database_url_and_creates_no_demo_data(tmp_path, monkeypatch):
    from sqlalchemy import text

    temp_db = tmp_path / "fresh_prod_alembic.db"
    db_url = f"sqlite:///{temp_db.as_posix()}"
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", db_url)
    monkeypatch.setattr(settings, "app_env", "production")

    # Do NOT set sqlalchemy.url on Config — proves alembic.ini defers to Settings.database_url
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            for tbl in ("users", "profiles", "cv_documents", "github_repositories", "automation_rules"):
                count = conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar()
                assert count == 0, f"Expected 0 rows in {tbl} after fresh migration, found {count}"
    finally:
        engine.dispose()


def test_production_startup_skips_init_db_and_allows_isolated_registration(tmp_path, monkeypatch):
    from database.models import AutomationRule, CVDocument, GitHubRepository, Profile, User
    from scripts.seed_demo import seed_demo_data
    from services.auth_service import verify_password
    from services.profile_service import get_active_profile, resolve_user_id

    temp_db = tmp_path / "fresh_prod_app.db"
    db_url = f"sqlite:///{temp_db.as_posix()}"
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", db_url)
    monkeypatch.setattr(settings, "cv_storage_dir", str(tmp_path / "cvs"))
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "enforce_production_secret", True)
    monkeypatch.setattr(settings, "auth_secret_key", "p" * 40)
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    reset_rate_limits()

    # Schema is managed strictly by Alembic in production
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    reset_engine(db_url)

    app = create_app()
    with TestClient(app) as client:
        with SessionLocal() as db:
            assert db.query(User).count() == 0
            assert db.query(Profile).count() == 0
            assert db.query(CVDocument).count() == 0
            assert db.query(GitHubRepository).count() == 0
            assert db.query(AutomationRule).count() == 0

            # Direct demo-seeding helpers fail closed or no-op in production
            from database.session import seed_defaults

            seed_defaults(db)
            assert db.query(User).count() == 0
            with pytest.raises(RuntimeError, match="Explicit user_id"):
                resolve_user_id(db)
            with pytest.raises(RuntimeError, match="Explicit user_id"):
                get_active_profile(db)

        with pytest.raises(RuntimeError, match="Alembic"):
            init_db()
        with pytest.raises(RuntimeError, match="production"):
            seed_demo_data()

        # Real users can register on the empty DB and remain strictly isolated
        u1 = client.post(
            "/api/auth/register",
            json={
                "email": "alice@prod.example.com",
                "password": "AliceStrongPassword1!",
                "full_name": "Alice Prod",
                "profession": "Python Developer",
            },
        )
        u2 = client.post(
            "/api/auth/register",
            json={
                "email": "bob@prod.example.com",
                "password": "BobStrongPassword1!",
                "full_name": "Bob Prod",
                "profession": "Frontend Developer",
            },
        )
        assert u1.status_code == 201 and u2.status_code == 201
        h1 = {"Authorization": f"Bearer {u1.json()['access_token']}"}
        h2 = {"Authorization": f"Bearer {u2.json()['access_token']}"}

        job_res = client.post(
            "/api/jobs",
            json={"title": "Backend Engineer", "company": "AliceCo", "source": "manual"},
            headers=h1,
        )
        assert job_res.status_code == 201
        # Second user can add the exact same job without hitting a global unique constraint
        job_res_b = client.post(
            "/api/jobs",
            json={"title": "Backend Engineer", "company": "AliceCo", "source": "manual"},
            headers=h2,
        )
        assert job_res_b.status_code == 201
        job_id = job_res.json()["job"]["id"]
        assert client.get(f"/api/jobs/{job_id}", headers=h2).status_code == 404
        assert len(client.get("/api/jobs", headers=h2).json()) == 1
        assert client.get("/api/cv", headers=h1).json() == []

        with SessionLocal() as db:
            emails = {u.email for u in db.query(User).all()}
            assert emails == {"alice@prod.example.com", "bob@prod.example.com"}
            assert "kinzaw133@gmail.com" not in emails
            assert db.query(AutomationRule).count() == 10  # 5 isolated rules per user
            alice = db.query(User).filter(User.email == "alice@prod.example.com").first()
            assert not verify_password("CareerPilotDemo123!", alice.password_hash)

            # Even AFTER real users exist in production, omitting user_id must fail closed
            with pytest.raises(RuntimeError, match="Explicit user_id"):
                resolve_user_id(db)
            with pytest.raises(RuntimeError, match="Explicit user_id"):
                get_active_profile(db)
            from services.notification_service import mark_all_notifications_read

            with pytest.raises(ValueError, match="user_id is required"):
                mark_all_notifications_read(db)


def test_development_init_db_still_seeds_demo_data(tmp_path, monkeypatch):
    from database.models import AutomationRule, CVDocument, GitHubRepository, Profile, User

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "cv_storage_dir", str(tmp_path / "dev_cvs"))
    engine = reset_engine(f"sqlite:///{(tmp_path / 'dev.db').as_posix()}")
    init_db(engine)

    with SessionLocal() as db:
        users = db.query(User).all()
        assert len(users) == 1
        assert users[0].email == "kinzaw133@gmail.com"
        assert db.query(Profile).count() == 1
        assert db.query(CVDocument).count() == 2
        assert db.query(GitHubRepository).count() == 6
        assert db.query(AutomationRule).count() == 5


def test_alembic_0003_legacy_rows_use_random_owner_password(tmp_path):
    from sqlalchemy import text
    from services.auth_service import verify_password

    temp_db = tmp_path / "legacy_0002.db"
    db_url = f"sqlite:///{temp_db.as_posix()}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "0002_email_intelligence_upgrade")

    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO profiles (full_name, headline, email, skills, experience, education, "
                    "certifications, projects, preferences, links) "
                    "VALUES ('Legacy User', 'Dev', 'legacy@example.com', '[]', '[]', '[]', '[]', '[]', '{}', '{}')"
                )
            )
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            users = conn.execute(text("SELECT id, email, password_hash FROM users")).fetchall()
            assert len(users) == 1
            owner_id, owner_email, owner_pw = users[0]
            assert owner_email == "legacy@example.com"
            assert not verify_password("CareerPilotDemo123!", owner_pw)
            profile_owner = conn.execute(
                text("SELECT user_id FROM profiles WHERE email = 'legacy@example.com'")
            ).scalar()
            assert profile_owner == owner_id
    finally:
        engine.dispose()


def test_create_application_draft_rejects_cross_user_job(tmp_path, monkeypatch):
    from database.models import ActivityLog, Application
    from services.auth_service import register_user

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "cv_storage_dir", str(tmp_path / "cvs"))
    engine = reset_engine(f"sqlite:///{(tmp_path / 'cross_tenant.db').as_posix()}")
    init_db(engine)

    with SessionLocal() as db:
        user_a = register_user(db, "usera@example.com", "StrongPassword123!", "User A")
        user_b = register_user(db, "userb@example.com", "StrongPassword123!", "User B")
        profile_a = get_active_profile(db, user_id=user_a.id)
        job_b, _ = upsert_discovered_job(
            db,
            {"title": "User B Role", "company": "BetaCo", "source": "manual"},
            user_id=user_b.id,
        )
        db.commit()

        apps_before = db.query(Application).count()
        logs_before = db.query(ActivityLog).count()

        with pytest.raises(ValueError, match="does not belong to user"):
            create_application_draft(
                db,
                job=job_b,
                profile=profile_a,
                customized_cv_markdown="CV",
                cover_letter="CL",
            )

        assert db.query(Application).count() == apps_before
        assert db.query(ActivityLog).count() == logs_before


def test_database_url_normalization_for_render_postgres():
    from config.settings import Settings

    assert Settings.normalize_database_url("postgres://u:p@host:5432/db").startswith(
        "postgresql+psycopg://u:p@host:5432/db"
    )
    assert Settings.normalize_database_url("postgresql://u:p@host:5432/db").startswith(
        "postgresql+psycopg://u:p@host:5432/db"
    )
    assert (
        Settings.normalize_database_url("postgresql+psycopg://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )
    assert Settings.normalize_database_url("sqlite:///./careerpilot.db") == "sqlite:///./careerpilot.db"


def test_secret_redacting_filter_handles_formatted_args():
    import logging
    from config.logging_config import SecretRedactingFilter

    filt = SecretRedactingFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="auth=%s dsn=%s gh=%s key=%s",
        args=(
            "Bearer abcdefghijklmnop12345",
            "postgresql+psycopg://admin:supersecretpw@db.internal:5432/app",
            "ghp_1234567890abcdefghij12345",
            "sk-1234567890abcdef",
        ),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    final = rec.getMessage()
    assert "abcdefghijklmnop12345" not in final
    assert "supersecretpw" not in final
    assert "ghp_1234567890" not in final
    assert "sk-1234567890" not in final
    assert "***REDACTED***" in final


def test_production_health_redacts_internal_details_and_oauth_and_interview_guards(
    prod_client: TestClient, monkeypatch
):
    from database.models import User
    from services.interview_service import create_interview

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")

    health_res = prod_client.get("/api/health")
    assert health_res.status_code == 200
    body = health_res.json()
    assert body["status"] == "ok"
    integrations = body["integrations"]
    for hidden_key in (
        "ollama_base_url",
        "ollama_models_dir",
        "ollama_error",
        "ollama_installed_models",
        "google_credentials_present",
        "google_token_present",
    ):
        assert hidden_key not in integrations

    # Register two users and verify interview/oauth/mock-prep protections
    u1 = prod_client.post(
        "/api/auth/register",
        json={"email": "iv1@example.com", "password": "StrongPassword123!", "full_name": "IV1"},
    ).json()
    u2 = prod_client.post(
        "/api/auth/register",
        json={"email": "iv2@example.com", "password": "StrongPassword123!", "full_name": "IV2"},
    ).json()
    h1 = {"Authorization": f"Bearer {u1['access_token']}"}
    h2 = {"Authorization": f"Bearer {u2['access_token']}"}

    # OAuth redirect_uri override rejected
    bad_oauth = prod_client.get(
        "/api/oauth/google/authorize-url?redirect_uri=https://evil.example.com/steal",
        headers=h1,
    )
    assert bad_oauth.status_code == 400

    # OAuth callback error param is URL-encoded safely
    cb = prod_client.get(
        "/api/oauth/google/callback?error=access_denied%26injected%3D1",
        follow_redirects=False,
    )
    assert cb.status_code in (302, 307)
    assert "access_denied%26injected%3D1" in cb.headers.get("location", "")

    # Cross-user job_id on interview creation blocked (both API and service)
    with SessionLocal() as db:
        p1 = get_active_profile(db, user_id=u1["user"]["id"])
        job1, _ = upsert_discovered_job(
            db, {"title": "Role 1", "company": "Co1", "source": "manual"}, user_id=p1.user_id
        )
        job2, _ = upsert_discovered_job(
            db, {"title": "Role 2", "company": "Co2", "source": "manual"}, user_id=u2["user"]["id"]
        )
        db.commit()
        app1 = create_application_draft(
            db, job=job1, profile=p1, customized_cv_markdown="CV", cover_letter="CL"
        )
        app1_id, job2_id = app1.id, job2.id

        with pytest.raises(ValueError, match="does not match application"):
            create_interview(
                db,
                application_id=app1_id,
                job_id=job2_id,
                title="Cross-tenant",
                user_id=p1.user_id,
            )

    iv_res = prod_client.post(
        "/api/interviews",
        json={
            "application_id": app1_id,
            "job_id": job2_id,
            "title": "Tampered",
        },
        headers=h1,
    )
    assert iv_res.status_code == 400

    # Mock interview evaluation rejects unowned job
    eval_res = prod_client.post(
        f"/api/interviews/prep/{job2_id}/evaluate",
        json={"question_id": "tech_proj", "question": "Walk through project", "user_answer": "Built API"},
        headers=h1,
    )
    assert eval_res.status_code == 404

    # Production DB health check redacts raw error strings
    from database import session as db_session

    monkeypatch.setattr(
        db_session, "get_engine", lambda: (_ for _ in ()).throw(RuntimeError("password=secret_pw"))
    )
    unhealthy = db_session.check_db_health()
    assert unhealthy["status"] == "unhealthy"
    assert "secret_pw" not in unhealthy["error"]


def test_production_cors_excludes_localhost_origins(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "frontend_url", "https://career-pilot6.vercel.app")
    monkeypatch.setattr(settings, "cors_origins", "")
    dev_origins = settings.cors_allowed_origins
    assert "http://localhost:3000" in dev_origins
    assert "http://127.0.0.1:8000" in dev_origins
    assert "https://career-pilot6.vercel.app" in dev_origins

    monkeypatch.setattr(settings, "app_env", "production")
    prod_origins = settings.cors_allowed_origins
    assert prod_origins == ["https://career-pilot6.vercel.app"]
    assert not any("localhost" in o or "127.0.0.1" in o for o in prod_origins)
