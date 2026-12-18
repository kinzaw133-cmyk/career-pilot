"""Tests verifying the dashboard HTML, static assets, and demo seed script."""

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from config.settings import get_settings
from database.session import init_db, reset_engine


@pytest.fixture()
def client(tmp_path) -> TestClient:
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_dashboard.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)
    app = create_app()
    with TestClient(app) as c:
        yield c


def test_dashboard_html_and_static_assets_served(client: TestClient):
    res = client.get("/")
    assert res.status_code == 200
    assert "CareerPilot AI" in res.text
    assert "/static/js/app.js" in res.text
    assert "/static/css/styles.css" in res.text

    css_res = client.get("/static/css/styles.css")
    assert css_res.status_code == 200
    assert "--primary" in css_res.text

    js_res = client.get("/static/js/app.js")
    assert js_res.status_code == 200
    assert "runOrchestration" in js_res.text
    assert "uploadCV" in js_res.text


def test_openapi_schema_loads_cleanly(client: TestClient):
    res = client.get("/openapi.json")
    assert res.status_code == 200
    schema = res.json()
    paths = schema.get("paths", {})
    assert "/api/cv/upload" in paths
    assert "/api/portfolio/github/sync" in paths
    assert "/api/agents/orchestrate" in paths
    assert "/api/applications/{application_id}/submit" in paths


def test_seed_demo_script_runs_cleanly(tmp_path):
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "demo_seed.db"
    reset_engine(f"sqlite:///{db_file}")

    from database.session import SessionLocal
    from scripts.seed_demo import seed_demo_data
    from services.dashboard_service import get_dashboard_summary

    seed_demo_data()
    with SessionLocal() as db:
        summary = get_dashboard_summary(db)
        assert summary["stats"]["total_jobs"] >= 5
        assert summary["stats"]["total_applications"] >= 2
        assert summary["stats"]["total_messages"] >= 1
        assert summary["stats"]["pending_followups_count"] >= 1
