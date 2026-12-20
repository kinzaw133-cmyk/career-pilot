"""Tests for explainable match analysis, job-specific CV customization, accuracy guards, and ATS PDFs."""

from fastapi.testclient import TestClient
import fitz
import pytest

from api.main import create_app
from config.settings import get_settings
from database.session import SessionLocal, init_db, reset_engine
from integrations.ollama_client import OllamaClient
from services.profile_service import get_active_profile
from services.safety_service import verify_grounded_content


@pytest.fixture()
def offline_client(tmp_path, monkeypatch) -> TestClient:
    """Fast TestClient exercising deterministic CV customization, analysis, and ATS PDF generation."""
    monkeypatch.setattr(OllamaClient, "is_configured", property(lambda self: False))
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_custom_cv.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)
    app = create_app()
    with TestClient(app) as c:
        login = c.post(
            "/api/auth/login",
            json={"email": "kinzaw133@gmail.com", "password": "CareerPilotDemo123!"},
        )
        assert login.status_code == 200
        c.headers.update({"Authorization": f"Bearer {login.json()['access_token']}"})
        yield c


def test_job_specific_prioritization_preserves_all_genuine_projects(offline_client: TestClient):
    # 1. Full-Stack Next.js/TypeScript/Supabase Job
    fs_job = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Full-Stack Developer",
            "company": "VercelCraft",
            "remote_type": "remote",
            "experience_level": "junior",
            "description": (
                "Requirements:\n"
                "- Build web apps with Next.js, TypeScript, React.js, Tailwind CSS, and Supabase\n"
                "- Familiarity with PostgreSQL and Docker\n"
            ),
            "skills_required": ["Next.js", "TypeScript", "React.js", "Tailwind CSS", "Supabase", "Docker"],
        },
    ).json()["job"]

    # Analyze job and check 6 Match Analysis components
    an_res = offline_client.post(f"/api/jobs/{fs_job['id']}/analyze")
    assert an_res.status_code == 200
    an = an_res.json()
    assert "Docker" in an["missing_skills"]
    assert "Next.js" in an["matching_skills"]
    assert an["job_requirements"]["required_skills"]
    assert an["score_breakdown"]["skill_match_pct"] > 0
    assert len(an["improvement_suggestions"]) >= 1
    assert any("EduVista" in p or "Nimza" in p for p in an["relevant_projects"])

    # Preview tailored CV BEFORE creating application
    fs_prev = offline_client.post(
        "/api/applications/preview",
        json={"job_id": fs_job["id"]},
    )
    assert fs_prev.status_code == 200
    fpd = fs_prev.json()
    assert fpd["existing_application_id"] is None
    assert fpd["grounding"]["grounded"] is True
    fs_proj_names = [p["name"] for p in fpd["prioritized_projects"]]
    # Must prioritize full-stack projects FIRST, and STILL preserve Python projects later
    assert fs_proj_names.index("EduVista") < fs_proj_names.index("Zuno")
    assert "Zuno" in fpd["customized_cv_markdown"]
    assert "Docker" not in fpd["matching_skills"]

    # 2. Python/Django/AI Job -> reverses priority cleanly without deleting Full-Stack projects
    py_job = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Python & Django AI Developer",
            "company": "VoiceLabs",
            "remote_type": "remote",
            "experience_level": "entry-level",
            "description": "Build Django, DRF, SpeechRecognition and OpenAI API voice bots in Python.",
            "skills_required": ["Python", "Django", "Django REST Framework (DRF)", "SpeechRecognition", "OpenAI API"],
        },
    ).json()["job"]

    py_prev = offline_client.post(
        "/api/applications/preview",
        json={"job_id": py_job["id"]},
    )
    assert py_prev.status_code == 200
    ppd = py_prev.json()
    py_proj_names = [p["name"] for p in ppd["prioritized_projects"]]
    assert py_proj_names[0] in ("OfficeVoice", "Voxa AI")
    assert "Nimza" in ppd["customized_cv_markdown"]  # Genuine projects preserved


def test_project_only_user_never_claims_work_experience_and_generates_ats_pdf(offline_client: TestClient):
    # Register a new user whose profile has ONLY project experience (empty experience list)
    reg = offline_client.post(
        "/api/auth/register",
        json={
            "email": "projectonly@example.com",
            "password": "ProjectOnly123!",
            "full_name": "Sara Ahmed",
            "profession": "Python Developer",
            "skills": ["Python", "FastAPI", "PostgreSQL", "Git"],
            "location": "Islamabad, Pakistan",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Add project + education via profile update (no paid work experience!)
    upd = offline_client.put(
        "/api/profile",
        headers=headers,
        json={
            "projects": [
                {
                    "name": "TrackFlow",
                    "role": "Solo Developer",
                    "tech_stack": ["Python", "FastAPI", "PostgreSQL"],
                    "description": "Task tracking API built with FastAPI and PostgreSQL.",
                }
            ],
            "education": [
                {"degree": "BS Software Engineering", "institution": "NUST", "graduation_year": "2026"}
            ],
            "experience": [],
        },
    )
    assert upd.status_code == 200

    # Verify grounding check rejects fabricated work experience and missing skill claims
    with SessionLocal() as db:
        sara_prof = get_active_profile(db, user_id=reg.json()["user"]["id"])
        bad_check = verify_grounded_content(
            "I have 4 years of professional experience and am proficient with Kubernetes.",
            sara_prof,
            missing_skills=["Kubernetes"],
        )
        assert bad_check["grounded"] is False
        assert len(bad_check["warnings"]) >= 2

    job = offline_client.post(
        "/api/jobs",
        headers=headers,
        json={
            "title": "Junior FastAPI Engineer",
            "company": "ApiCore",
            "description": "Work with Python, FastAPI, PostgreSQL, and Kubernetes.",
            "skills_required": ["Python", "FastAPI", "PostgreSQL", "Kubernetes"],
        },
    ).json()["job"]

    prev = offline_client.post(
        "/api/applications/preview",
        headers=headers,
        json={"job_id": job["id"]},
    ).json()
    assert "## Work & Leadership Experience" not in prev["customized_cv_markdown"]
    assert "years of work experience" not in prev["cover_letter"].lower()
    assert "years of professional experience" not in prev["cover_letter"].lower()
    assert "TrackFlow" in prev["customized_cv_markdown"]

    # Prepare -> Edit & Approve -> Download ATS-friendly PDF
    prep = offline_client.post(
        "/api/applications/prepare",
        headers=headers,
        json={"job_id": job["id"]},
    )
    assert prep.status_code == 201
    app_id = prep.json()["id"]

    edited_cv = prev["customized_cv_markdown"] + "\n- Confirmed clean profile review note.\n"
    appr = offline_client.post(
        f"/api/applications/{app_id}/approve",
        headers=headers,
        json={"customized_cv_markdown": edited_cv},
    )
    assert appr.status_code == 200
    assert appr.json()["approved_by_user"] is True

    pdf_res = offline_client.get(
        f"/api/applications/{app_id}/download-cv-pdf",
        headers=headers,
    )
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF-")

    # Verify ATS text extraction recovers clean readable text
    with fitz.open(stream=pdf_res.content, filetype="pdf") as doc:
        extracted = "\n".join(p.get_text("text") for p in doc)
    assert "Sara Ahmed" in extracted
    assert "TECHNICAL SKILLS" in extracted
    assert "PROJECTS (PRIORITIZED FOR JUNIOR FASTAPI ENGINEER)" in extracted
    assert "TrackFlow" in extracted
    assert "Confirmed clean profile review note." in extracted


def test_approve_application_revalidates_grounding_on_edits(offline_client: TestClient):
    job = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Python Developer",
            "company": "GroundCheck Inc",
            "description": "Python, Django, Kubernetes.",
            "skills_required": ["Python", "Django", "Kubernetes"],
        },
    ).json()["job"]

    prep = offline_client.post(
        "/api/applications/prepare",
        json={"job_id": job["id"]},
    )
    assert prep.status_code == 201
    app_id = prep.json()["id"]
    assert prep.json()["grounded_facts_used"]["grounded"] is True

    # User manually edits draft to add an unverified skill; approval refreshes grounding metadata
    appr = offline_client.post(
        f"/api/applications/{app_id}/approve",
        json={
            "customized_cv_markdown": "# Kinza Noor\n## Technical Skills\n- Python, Django, Kubernetes\n",
        },
    )
    assert appr.status_code == 200
    gf = appr.json()["grounded_facts_used"]
    assert gf["grounded"] is False
    assert any("Kubernetes" in w for w in gf["warnings"])
