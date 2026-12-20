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


def test_category_profiles_rank_django_above_panda3d_and_support_override(offline_client: TestClient):
    # Pure Django Developer job -> OfficeVoice & Voxa AI must rank above Zuno (Panda3D)
    dj_job = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Django Developer",
            "company": "BackendWorks",
            "remote_type": "remote",
            "experience_level": "junior",
            "description": "Build REST APIs with Django, DRF, Python, and PostgreSQL.",
            "skills_required": ["Django", "DRF", "Python", "PostgreSQL", "Docker"],
        },
    ).json()["job"]

    dj_prev = offline_client.post(
        "/api/applications/preview",
        json={"job_id": dj_job["id"]},
    )
    assert dj_prev.status_code == 200
    djd = dj_prev.json()
    assert djd["job_category"] == "Django Developer"
    assert "Django Developer" in djd["available_categories"]
    names = [p["name"] for p in djd["prioritized_projects"]]
    assert names.index("OfficeVoice") < names.index("Zuno")
    assert names.index("Voxa AI") < names.index("Zuno")
    # Genuine Full-Stack projects still preserved; missing Docker never matched
    assert "Nimza" in djd["customized_cv_markdown"]
    assert "Docker" in djd["missing_skills"]
    assert "DRF" in djd["matching_skills"]  # Alias matched Kinza's Django REST Framework (DRF)
    # Python CV chosen cleanly when no dedicated Django CV exists
    assert "Python" in (djd["selected_cv_title"] or "")

    # Neutral job with explicit role_category override -> Python Developer vs Full-Stack Developer
    neutral = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Software Engineer",
            "company": "FlexCo",
            "description": "Build modern web and backend software.",
            "skills_required": ["Git"],
        },
    ).json()["job"]

    fs_ovr = offline_client.post(
        "/api/applications/preview",
        json={"job_id": neutral["id"], "role_category": "Full-Stack Developer"},
    ).json()
    dj_ovr = offline_client.post(
        "/api/applications/preview",
        json={"job_id": neutral["id"], "role_category": "Django Developer"},
    ).json()
    assert fs_ovr["job_category"] == "Full-Stack Developer"
    assert dj_ovr["job_category"] == "Django Developer"
    assert fs_ovr["prioritized_projects"][0]["name"] in ("EduVista", "Stayscape", "Nimza")
    assert dj_ovr["prioritized_projects"][0]["name"] in ("OfficeVoice", "Voxa AI")


def test_single_compact_llm_call_grounding_and_single_step_save(offline_client: TestClient, monkeypatch):
    calls = []

    def fake_chat_json(self, system_prompt, user_prompt, fallback_fn):
        calls.append({"sys": system_prompt, "user": user_prompt})
        return {
            "tailored_summary": "Proficient with Kubernetes and Docker cloud clusters.",
            "cover_letter": "I have 5 years of work experience leading teams.",
            "application_answers": {
                "Why are you interested in this role?": "I am skilled in AWS and Kubernetes.",
            },
            "_model_used": "ollama:qwen2.5:1.5b",
        }

    monkeypatch.setattr(OllamaClient, "is_configured", property(lambda self: True))
    monkeypatch.setattr(OllamaClient, "chat_json", fake_chat_json)

    # Add project highlights to verify they appear in customized CV markdown
    offline_client.put(
        "/api/profile",
        json={
            "projects": [
                {
                    "name": "EduVista",
                    "role": "Full-Stack Developer",
                    "tech_stack": ["Next.js 15", "React 19", "TypeScript", "Supabase", "PostgreSQL"],
                    "description": "Education platform with Supabase Auth and RLS.",
                    "highlights": ["Implemented PostgreSQL Row Level Security policies."],
                },
                {
                    "name": "OfficeVoice",
                    "role": "Django Developer",
                    "tech_stack": ["Python", "Django", "DRF", "SQLite"],
                    "description": "Voice office automation app.",
                    "highlights": ["Built DRF endpoints persisted in SQLite."],
                },
            ],
            "experience": [],
        },
    )

    job = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Full-Stack Developer",
            "company": "OneCallLabs",
            "description": "Work with Next.js, React, TypeScript, Supabase, PostgreSQL, and Kubernetes.",
            "skills_required": ["Next.js", "React", "TypeScript", "Supabase", "PostgreSQL", "Kubernetes"],
        },
    ).json()["job"]

    # Preview makes AT MOST 1 compact Ollama call (not 3!)
    prev_res = offline_client.post(
        "/api/applications/preview",
        json={"job_id": job["id"]},
    )
    assert prev_res.status_code == 200
    assert len(calls) == 1
    assert len(calls[0]["user"]) < 2400

    pdata = prev_res.json()
    assert pdata["model_used"] == "ollama:qwen2.5:1.5b"
    assert pdata["grounding"]["grounded"] is True
    # Hallucinated summary, cover letter, and answer were all reverted cleanly
    assert "Kubernetes" not in pdata["customized_cv_markdown"].split("## Projects")[0]
    assert "years of work experience" not in pdata["cover_letter"].lower()
    assert "AWS" not in " ".join(pdata["application_answers"].values())
    # Project highlights preserved in scaffold
    assert "Implemented PostgreSQL Row Level Security policies." in pdata["customized_cv_markdown"]
    assert "Built DRF endpoints persisted in SQLite." in pdata["customized_cv_markdown"]

    # Saving the already-previewed draft via /prepare makes 0 additional LLM calls!
    calls.clear()
    save_res = offline_client.post(
        "/api/applications/prepare",
        json={
            "job_id": job["id"],
            "preferred_cv_id": pdata["selected_cv_id"],
            "role_category": pdata["job_category"],
            "customized_cv_markdown": pdata["customized_cv_markdown"] + "\n- User reviewed line.\n",
            "cover_letter": pdata["cover_letter"],
            "application_answers": pdata["application_answers"],
        },
    )
    assert save_res.status_code == 201
    assert len(calls) == 0

    # Without regenerate=True, preview returns saved draft; with regenerate=True, refreshes from profile
    saved_prev = offline_client.post(
        "/api/applications/preview",
        json={"job_id": job["id"]},
    ).json()
    assert "User reviewed line." in saved_prev["customized_cv_markdown"]
    assert saved_prev["model_used"] == "saved_draft"

    calls.clear()
    regen_prev = offline_client.post(
        "/api/applications/preview",
        json={"job_id": job["id"], "regenerate": True},
    ).json()
    assert "User reviewed line." not in regen_prev["customized_cv_markdown"]
    assert len(calls) == 1


def test_analyzer_keeps_deterministic_score_and_filters_fabrication_tips(offline_client: TestClient, monkeypatch):
    def fake_analyzer_llm(self, system_prompt, user_prompt, fallback_fn):
        return {
            "compatibility_score": 99,
            "recommendation": "strong_match",
            "strengths": ["Strong Python and Django fundamentals."],
            "gaps": ["Docker is not confirmed yet."],
            "improvement_suggestions": [
                "Add Docker to your Technical Skills section.",
                "Place OfficeVoice at the top of your Projects section.",
            ],
            "reasoning": "Good Django fit grounded in verified projects.",
            "_model_used": "ollama:qwen2.5:1.5b",
        }

    monkeypatch.setattr(OllamaClient, "is_configured", property(lambda self: True))
    monkeypatch.setattr(OllamaClient, "chat_json", fake_analyzer_llm)

    job = offline_client.post(
        "/api/jobs",
        json={
            "title": "Junior Django Backend Developer",
            "company": "SafeScoreCo",
            "remote_type": "remote",
            "experience_level": "junior",
            "description": "Django, Python, PostgreSQL, Docker, Kubernetes, Rust.",
            "skills_required": ["Django", "Python", "PostgreSQL", "Docker", "Kubernetes", "Rust"],
        },
    ).json()["job"]

    an = offline_client.post(f"/api/jobs/{job['id']}/analyze").json()
    # Deterministic score NOT overridden by hallucinated LLM 99
    assert an["compatibility_score"] < 90
    assert an["job_requirements"]["job_category"] == "Django Developer"
    assert an["score_breakdown"]["job_category"] == "Django Developer"
    # Fabrication advice filtered out; honest suggestion retained
    joined_tips = " ".join(an["improvement_suggestions"])
    assert "Add Docker" not in joined_tips
    assert "OfficeVoice" in joined_tips
