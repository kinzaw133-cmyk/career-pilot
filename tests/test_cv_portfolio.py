"""Tests for PyMuPDF/python-docx CV upload, original preservation, versioning, CV selection, and GitHub sync."""

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from config.settings import get_settings
from database.session import init_db, reset_engine
from integrations.ollama_client import OllamaClient


@pytest.fixture()
def client(tmp_path, monkeypatch) -> TestClient:
    """Fast TestClient disabling live Ollama for deterministic CV/portfolio API tests."""
    monkeypatch.setattr(OllamaClient, "is_configured", property(lambda self: False))
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_cv_portfolio.db"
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


def _make_sample_docx_bytes(text: str) -> bytes:
    import docx

    doc = docx.Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_sample_pdf_bytes(text: str) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    return doc.tobytes()


def test_upload_pdf_and_docx_preserves_originals_and_versions(client: TestClient):
    pdf_bytes = _make_sample_pdf_bytes(
        "KINZA NOOR\nFULL-STACK DEVELOPER\n"
        "Skills: JavaScript, TypeScript, Next.js, React.js, Tailwind CSS, Supabase, PostgreSQL\n"
        "Projects: Nimza, EduVista, Stayscape"
    )
    up1 = client.post(
        "/api/cv/upload",
        files={"file": ("kinza_fullstack.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Full-Stack PDF CV", "role_focus": "Full-Stack Developer", "is_default": "true"},
    )
    assert up1.status_code == 201
    cv1 = up1.json()
    assert cv1["file_format"] == "pdf"
    assert "Next.js" in cv1["skills"]
    assert Path(cv1["stored_path"]).read_bytes() == pdf_bytes

    # Download preserved original file
    dl = client.get(f"/api/cv/{cv1['id']}/download")
    assert dl.status_code == 200
    assert dl.content == pdf_bytes

    # Replace with DOCX version
    docx_bytes = _make_sample_docx_bytes(
        "KINZA NOOR\nFULL-STACK DEVELOPER\n"
        "TECHNICAL SKILLS\nNext.js, TypeScript, React.js, Supabase, PostgreSQL, Tailwind CSS, Zod\n"
        "EDUCATION\nBSCS - Allama Iqbal Open University"
    )
    up2 = client.post(
        f"/api/cv/{cv1['id']}/replace",
        files={
            "file": (
                "kinza_fullstack_v2.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "Full-Stack DOCX CV v3"},
    )
    assert up2.status_code == 201
    cv2 = up2.json()
    assert cv2["file_format"] == "docx"
    assert cv2["is_latest"] is True
    assert "Zod" in cv2["skills"]

    # Confirm original cv1 is preserved and marked outdated
    old_detail = client.get(f"/api/cv/{cv1['id']}").json()
    assert old_detail["is_latest"] is False
    assert Path(old_detail["stored_path"]).read_bytes() == pdf_bytes


def test_intelligent_cv_selection_distinguishes_fullstack_vs_python_roles(client: TestClient):
    # Create Python/Django job
    py_job = client.post(
        "/api/jobs",
        json={
            "title": "Junior Python & Django Voice AI Developer",
            "company": "VoiceTech",
            "description": "Build Django, DRF, SpeechRecognition, and OpenAI API voice bots.",
            "skills_required": ["Python", "Django", "Django REST Framework (DRF)", "OpenAI API", "Kubernetes"],
        },
    ).json()["job"]

    sel_py = client.post(f"/api/cv/select-for-job/{py_job['id']}").json()
    assert "Python" in sel_py["selected_cv_title"]
    assert "Kubernetes" in sel_py["missing_skills"]
    assert sel_py["selection_reason"]

    # Create Next.js/Supabase job
    fs_job = client.post(
        "/api/jobs",
        json={
            "title": "Junior Next.js & Supabase Full-Stack Developer",
            "company": "WebCraft",
            "description": "React.js, Next.js, TypeScript, Tailwind CSS, Supabase RLS.",
            "skills_required": ["Next.js", "React.js", "TypeScript", "Tailwind CSS", "Supabase"],
        },
    ).json()["job"]

    sel_fs = client.post(f"/api/cv/select-for-job/{fs_job['id']}").json()
    assert "Full-Stack" in sel_fs["selected_cv_title"]
    assert any(p["name"] in ("Nimza", "EduVista", "Stayscape") for p in sel_fs["recommended_projects"])

    # Prepare application & test manual CV selection override
    app = client.post(
        "/api/applications/prepare",
        json={"job_id": fs_job["id"]},
    ).json()
    assert app["selected_cv_id"] == sel_fs["selected_cv_id"]
    assert "https://kinzanoor-portfoli.vercel.app/" in app["portfolio_links_included"]

    override = client.patch(
        f"/api/applications/{app['id']}/select-cv",
        json={"cv_id": sel_py["selected_cv_id"], "reason": "Manual test override"},
    )
    assert override.status_code == 200
    assert override.json()["manual_cv_override"] is True
    assert override.json()["selected_cv_id"] == sel_py["selected_cv_id"]


def test_portfolio_endpoint_returns_kinza_noor_repos_and_links(client: TestClient):
    res = client.get("/api/portfolio")
    assert res.status_code == 200
    data = res.json()
    assert data["portfolio_url"] == "https://kinzanoor-portfoli.vercel.app/"
    assert data["github_profile_url"] == "https://github.com/kinzaw133-cmyk"
    repo_names = {r["repo_name"] for r in data["repositories"]}
    assert {"officevoice", "voxa-ai1", "zuno", "nimza", "eduvista", "stayscape"}.issubset(repo_names)


def test_one_time_cv_extraction_review_and_reusable_profile_isolation(client: TestClient):
    import fitz

    # Register a brand-new user with an empty profile
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "zara.khan@example.com",
            "password": "ZaraPassword123!",
            "full_name": "Zara Khan",
        },
    )
    assert reg.status_code == 201
    zara_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Build a CV PDF with clickable links, standalone bullet dots, projects only (no work experience)
    doc = fitz.open()
    page = doc.new_page()
    cv_text = (
        "ZARA KHAN\n"
        "PYTHON DEVELOPER\n"
        "Lahore, Pakistan | +92 3001234567 | zara.khan@example.com\n"
        "PROFESSIONAL SUMMARY\n"
        "Final-year CS student building Django APIs and automation tools.\n"
        "TECHNICAL SKILLS\n"
        "Programming Languages: Python, SQL, JavaScript\n"
        "Frameworks: Django, FastAPI, PostgreSQL\n"
        "PROJECTS\n"
        "SmartBudget - Personal Finance App\n"
        "•\nBuilt REST APIs with FastAPI and PostgreSQL.\n"
        "EDUCATION\n"
        "BS Computer Science — Punjab University | Expected 2026\n"
        "CERTIFICATIONS\n"
        "•\nPython for Data Science — Coursera | June 2025\n"
    )
    page.insert_text((50, 60), cv_text)
    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 40, 200, 60), "uri": "https://github.com/zarakhan-dev"})
    pdf_bytes = doc.tobytes()

    up = client.post(
        "/api/cv/upload",
        headers=zara_headers,
        files={"file": ("zara_cv.pdf", pdf_bytes, "application/pdf")},
        data={"role_focus": "Python Developer", "is_default": "true"},
    )
    assert up.status_code == 201
    cv_id = up.json()["id"]

    # Review extracted profile preview
    prev = client.get(f"/api/cv/{cv_id}/extracted-profile", headers=zara_headers)
    assert prev.status_code == 200
    pdata = prev.json()
    assert pdata["full_name"] == "Zara Khan"
    assert pdata["email"] == "zara.khan@example.com"
    assert pdata["github_username"] == "zarakhan-dev"
    assert "Python" in pdata["skills"]
    assert "FastAPI" in pdata["skills"]
    assert len(pdata["education"]) >= 1
    assert pdata["education"][0]["degree"] == "BS Computer Science"
    assert len(pdata["certifications"]) >= 1
    assert pdata["experience"] == []  # Must NOT invent work experience from projects
    assert any(p["name"] == "SmartBudget" for p in pdata["projects"])

    # Default user (User 1) must NOT see Zara's extracted CV profile (404 isolation)
    assert client.get(f"/api/cv/{cv_id}/extracted-profile").status_code == 404

    # Zara reviews, tweaks location, and saves to her reusable profile
    applied = client.post(
        f"/api/cv/{cv_id}/apply-to-profile",
        headers=zara_headers,
        json={"location": "Lahore, Pakistan (Remote OK)", "replace_lists": True},
    )
    assert applied.status_code == 200
    prof = applied.json()
    assert prof["onboarding_completed"] is True
    assert prof["location"] == "Lahore, Pakistan (Remote OK)"
    assert "FastAPI" in prof["skills"]
    assert prof["experience"] == []
    assert any(p["name"] == "SmartBudget" for p in prof["projects"])


def test_cv_upload_size_limit_and_download_path_containment(client: TestClient, monkeypatch):
    from database.models import CVDocument
    from database.session import SessionLocal

    settings = get_settings()
    monkeypatch.setattr(settings, "cv_max_upload_bytes", 120)

    oversized = b"A" * 200
    up_big = client.post(
        "/api/cv/upload",
        files={"file": ("huge.txt", oversized, "text/plain")},
        data={"role_focus": "Python Developer"},
    )
    assert up_big.status_code == 413

    # Upload a small valid CV, then verify oversized replace also returns 413
    small_up = client.post(
        "/api/cv/upload",
        files={"file": ("small.txt", b"Python developer CV", "text/plain")},
        data={"role_focus": "Python Developer"},
    )
    assert small_up.status_code == 201
    cv_id = small_up.json()["id"]

    rep_big = client.post(
        f"/api/cv/{cv_id}/replace",
        files={"file": ("huge_v2.txt", oversized, "text/plain")},
    )
    assert rep_big.status_code == 413

    # Tampered stored_path outside user directory must be blocked with 403
    with SessionLocal() as db:
        doc = db.query(CVDocument).filter(CVDocument.id == cv_id).first()
        doc.stored_path = str(Path(settings.cv_storage_dir).parent / "outside_secret.txt")
        db.commit()

    dl_bad = client.get(f"/api/cv/{cv_id}/download")
    assert dl_bad.status_code == 403

    # Non-demo user cannot call /api/profile/reset to pull demo user's sample_profile.json
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "nondemo@example.com",
            "password": "NonDemoPassword123!",
            "full_name": "Non Demo",
        },
    )
    assert reg.status_code == 201
    non_demo_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    reset_res = client.post("/api/profile/reset", headers=non_demo_headers)
    assert reset_res.status_code == 403


def test_cv_parser_aliases_leadership_type_and_project_metadata():
    from types import SimpleNamespace
    from integrations.document_parser import parse_cv_structured
    from services.safety_service import has_verified_work_experience

    leadership_cv = (
        "AMNA TARIQ\n"
        "DJANGO & FULL-STACK DEVELOPER\n"
        "Karachi, Pakistan • +92 3011234567 • amna.tariq@example.com\n"
        "GitHub: https://github.com/amnatariq-dev\n"
        "PROFESSIONAL SUMMARY\n"
        "CS student building Django APIs and Next.js web platforms.\n"
        "TECHNICAL SKILLS\n"
        "Backend: Python / Django / DRF; Celery; pytest; Postgres\n"
        "Frontend: NextJS / ReactJS; TailwindCSS\n"
        "ACADEMIC LEADERSHIP\n"
        "Team Leader — CampusPortal | 2025 - 2026\n"
        "• Coordinated a team of 2 delivering the frontend.\n"
        "PROJECTS\n"
        "HirePulse - Django Job Tracker\n"
        "Role: Backend Developer\n"
        "Tech Stack: Python, Django, DRF, PostgreSQL\n"
        "Built REST APIs for job tracking.\n"
        "• Implemented filtering and JWT authentication.\n"
        "• Added automated pytest coverage for core endpoints.\n"
        "Repository: https://github.com/amnatariq-dev/hirepulse\n"
        "Live Demo: https://hirepulse.vercel.app\n"
        "EDUCATION\n"
        "BS Computer Science — FAST-NUCES | Expected 2027\n"
        "CERTIFICATIONS\n"
        "Django Web Framework — Meta | May 2026\n"
    )
    parsed = parse_cv_structured(leadership_cv, role_focus="Django Developer")
    skills_low = {s.lower() for s in parsed["skills"]}
    assert "next.js" in skills_low
    assert "react.js" in skills_low
    assert "tailwind css" in skills_low
    assert "postgresql" in skills_low
    assert "django rest framework (drf)" in skills_low
    assert "celery" in skills_low
    assert "pytest" in skills_low
    assert parsed["contact_info"]["full_name"] == "Amna Tariq"

    # Academic Leadership must NOT be classified as Work Experience
    assert len(parsed["experience"]) == 1
    assert parsed["experience"][0]["type"] == "Academic Leadership"
    fake_profile = SimpleNamespace(experience=parsed["experience"])
    assert has_verified_work_experience(fake_profile) is False

    # Short prose continuation & metadata lines must NOT spawn bogus project entries
    assert len(parsed["projects"]) == 1
    proj = parsed["projects"][0]
    assert proj["name"] == "HirePulse"
    assert proj["role"] == "Backend Developer"
    assert proj["url"] == "https://github.com/amnatariq-dev/hirepulse"
    assert proj["live_url"] == "https://hirepulse.vercel.app"
    assert len(proj["highlights"]) >= 2

    # Real employment & internship sections keep accurate types
    employed_cv = (
        "OMAR REHMAN\n"
        "PYTHON DEVELOPER\n"
        "omar@example.com\n"
        "WORK EXPERIENCE\n"
        "Junior Python Developer — Acme Labs | 2024 - 2026\n"
        "• Built Django APIs.\n"
    )
    emp_parsed = parse_cv_structured(employed_cv)
    assert emp_parsed["experience"][0]["type"] == "Work Experience"
    assert has_verified_work_experience(SimpleNamespace(experience=emp_parsed["experience"])) is True


def test_parse_cv_structured_grounds_llm_output_and_budgets_prompt(monkeypatch):
    from integrations.document_parser import parse_cv_structured
    from integrations.ollama_client import OllamaClient

    captured = {}

    def fake_chat_json(self, system_prompt, user_prompt, fallback_fn):
        captured["user_prompt"] = user_prompt
        return {
            "full_name": "Hallucinated Person",
            "email": "fake@evil.example",
            "phone": "+1 9999999999",
            "location": "Mars",
            "summary": "Experienced Docker and Kubernetes architect with 10 years.",
            "skills": ["Python", "Django", "Kubernetes", "AWS"],
            "education": [
                {"degree": "PhD in AI", "institution": "MIT", "graduation_year": "2020"}
            ],
            "certifications": [
                {"name": "AWS Certified Solutions Architect", "issuer": "Amazon", "date": "2025"}
            ],
            "experience": [
                {"title": "Senior Engineer", "organization": "Google", "period": "2020-2025", "highlights": ["Led cloud"]}
            ],
            "projects": [
                {
                    "name": "GhostApp",
                    "role": "Lead",
                    "tech_stack": ["Rust", "Kubernetes"],
                    "description": "Invented app",
                    "url": "https://evil.example/ghost",
                },
                {
                    "name": "TaskFlow",
                    "role": "Developer",
                    "tech_stack": ["Python", "Django", "Kubernetes"],
                    "description": "Built REST API with Django and Python.",
                    "url": "https://evil.example/fake",
                },
            ],
        }

    monkeypatch.setattr(OllamaClient, "is_configured", property(lambda self: True))
    monkeypatch.setattr(OllamaClient, "chat_json", fake_chat_json)

    # Make a long CV (> 4200 chars) to verify section-balanced prompt trimming
    filler = ("Built clean maintainable Django REST views and unit tests.\n") * 180
    long_cv = (
        "BILAL SHAH\n"
        "DJANGO DEVELOPER\n"
        "Lahore, Pakistan | +92 3211112233 | bilal.shah@example.com\n"
        "PROFESSIONAL SUMMARY\n"
        "Python and Django developer focused on backend APIs.\n"
        "TECHNICAL SKILLS\n"
        "Python, Django, PostgreSQL, Git\n"
        "PROJECTS\n"
        "TaskFlow - Backend API\n"
        f"• {filler}"
        "EDUCATION\n"
        "BS Software Engineering — UET Lahore | 2025\n"
        "CERTIFICATIONS\n"
        "Python Basics — Coursera | 2024\n"
    )
    assert len(long_cv) > 8000

    parsed = parse_cv_structured(long_cv, role_focus="Django Developer")
    # Prompt stayed compact for num_ctx=2048 and preserved tail sections
    assert len(captured["user_prompt"]) < 4800
    assert "EDUCATION:" in captured["user_prompt"]
    assert "CERTIFICATIONS:" in captured["user_prompt"]

    # Every hallucinated field rejected; real CV facts preserved
    assert parsed["contact_info"]["full_name"] == "Bilal Shah"
    assert parsed["contact_info"]["email"] == "bilal.shah@example.com"
    assert "Docker" not in parsed["summary"]
    skills_low = {s.lower() for s in parsed["skills"]}
    assert "python" in skills_low and "django" in skills_low
    assert "kubernetes" not in skills_low and "aws" not in skills_low
    assert all("MIT" not in (e.get("institution") or "") for e in parsed["education"])
    assert any("BS Software Engineering" in (e.get("degree") or "") for e in parsed["education"])
    assert all("AWS" not in (c.get("name") or "") for c in parsed["certifications"])
    assert any("Python Basics" in (c.get("name") or "") for c in parsed["certifications"])
    assert parsed["experience"] == []  # No Experience section in CV!
    proj_names = {p["name"] for p in parsed["projects"]}
    assert "TaskFlow" in proj_names and "GhostApp" not in proj_names
    tf = next(p for p in parsed["projects"] if p["name"] == "TaskFlow")
    assert "Kubernetes" not in tf["tech_stack"]
    assert "evil.example" not in (tf.get("url") or "")


def test_edited_cv_sections_persist_to_profile_without_mutating_original(client: TestClient):
    raw_docx = _make_sample_docx_bytes(
        "HINA MALIK\n"
        "FULL-STACK DEVELOPER\n"
        "hina@example.com\n"
        "TECHNICAL SKILLS\n"
        "Next.js, TypeScript, Supabase\n"
        "PROJECTS\n"
        "NoteBox - Note App\n"
        "• Built with Next.js and Supabase.\n"
        "EDUCATION\n"
        "BSCS — Karachi University | 2026\n"
        "CERTIFICATIONS\n"
        "Web Dev — IBM | 2025\n"
    )
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "hina@example.com",
            "password": "HinaPassword123!",
            "full_name": "Hina Malik",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    up = client.post(
        "/api/cv/upload",
        headers=headers,
        files={
            "file": (
                "hina_cv.docx",
                raw_docx,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"role_focus": "Full-Stack Developer", "is_default": "true"},
    )
    assert up.status_code == 201
    cv_id = up.json()["id"]
    stored_path = Path(up.json()["stored_path"])

    # User reviews & edits all list sections before saving
    applied = client.post(
        f"/api/cv/{cv_id}/apply-to-profile",
        headers=headers,
        json={
            "education": [
                {"degree": "BS Computer Science", "institution": "University of Karachi", "graduation_year": "2026", "focus": "Web Engineering"}
            ],
            "certifications": [
                {"name": "Web Development", "issuer": "IBM SkillsBuild", "date": "2025"}
            ],
            "experience": [],
            "projects": [
                {
                    "name": "NoteBox",
                    "role": "Solo Developer",
                    "tech_stack": ["Next.js", "TypeScript", "Supabase"],
                    "description": "Cloud-synced note app.",
                    "highlights": ["Built auth and realtime sync."],
                    "url": "",
                    "live_url": "",
                }
            ],
            "replace_lists": True,
        },
    )
    assert applied.status_code == 200
    prof = applied.json()
    assert prof["education"][0]["focus"] == "Web Engineering"
    assert prof["certifications"][0]["issuer"] == "IBM SkillsBuild"
    assert prof["projects"][0]["highlights"] == ["Built auth and realtime sync."]
    assert prof["experience"] == []
    # Preserved original DOCX bytes remain byte-for-byte identical
    assert stored_path.read_bytes() == raw_docx


def test_ground_project_entries_merges_exact_raw_heading_and_preserves_metadata():
    from integrations.document_parser import _ground_project_entries

    cv_text = (
        "HirePulse - Django Job Tracker\n"
        "Role: Backend Developer\n"
        "Tech Stack: Python, Django, DRF, PostgreSQL\n"
        "Built REST APIs for job tracking.\n"
        "Implemented filtering and JWT authentication.\n"
        "https://github.com/amnatariq-dev/hirepulse\n"
        "https://hirepulse.vercel.app\n"
    )
    heuristic_entries = [
        {
            "name": "HirePulse",
            "raw_heading": "HirePulse - Django Job Tracker",
            "role": "Backend Developer",
            "tech_stack": ["Python", "Django REST Framework (DRF)", "PostgreSQL"],
            "description": "Django Job Tracker. Built REST APIs for job tracking.",
            "highlights": ["Implemented filtering and JWT authentication."],
            "url": "https://github.com/amnatariq-dev/hirepulse",
            "live_url": "https://hirepulse.vercel.app",
        }
    ]
    llm_raw = [
        {
            "name": "HirePulse — Django Job Tracker",
            "role": "",
            "tech_stack": ["Python", "Django"],
            "description": "Built REST APIs for job tracking.",
            "url": "",
            "live_url": "",
        },
        {
            "name": "HirePulse",
            "role": "Developer",
            "tech_stack": ["Python"],
            "description": "Duplicate short-name entry.",
            "url": "",
            "live_url": "",
        },
    ]

    merged = _ground_project_entries(
        llm_raw=llm_raw,
        heuristic_entries=heuristic_entries,
        text_lower=cv_text.lower(),
        allowed_urls=[
            "https://github.com/amnatariq-dev/hirepulse",
            "https://hirepulse.vercel.app",
        ],
    )
    assert len(merged) == 1
    proj = merged[0]
    assert proj["name"] == "HirePulse"
    assert proj["raw_heading"] == "HirePulse - Django Job Tracker"
    assert proj["role"] == "Backend Developer"
    assert proj["url"] == "https://github.com/amnatariq-dev/hirepulse"
    assert proj["live_url"] == "https://hirepulse.vercel.app"
    assert proj["highlights"] == ["Implemented filtering and JWT authentication."]
    stack_low = {s.lower() for s in proj["tech_stack"]}
    assert {"python", "django", "django rest framework (drf)", "postgresql"} <= stack_low


def test_ground_project_entries_keeps_shared_prefix_projects_separate():
    from integrations.document_parser import _ground_project_entries

    cv_text = (
        "HirePulse - Django Web Tracker\n"
        "https://github.com/dev/hirepulse\n"
        "HirePulse Mobile - React Native Companion\n"
        "https://github.com/dev/hirepulse-mobile\n"
    )
    heuristic_entries = [
        {
            "name": "HirePulse",
            "raw_heading": "HirePulse - Django Web Tracker",
            "role": "Backend Developer",
            "tech_stack": ["Python", "Django"],
            "description": "Django Web Tracker.",
            "highlights": ["Built web API."],
            "url": "https://github.com/dev/hirepulse",
            "live_url": "",
        },
        {
            "name": "HirePulse Mobile",
            "raw_heading": "HirePulse Mobile - React Native Companion",
            "role": "Mobile Developer",
            "tech_stack": ["TypeScript"],
            "description": "React Native Companion.",
            "highlights": ["Built mobile UI."],
            "url": "https://github.com/dev/hirepulse-mobile",
            "live_url": "",
        },
    ]
    llm_raw = [
        {
            "name": "HirePulse",
            "role": "Backend Developer",
            "tech_stack": ["Django"],
            "description": "Django Web Tracker.",
            "url": "https://github.com/dev/hirepulse",
            "live_url": "",
        },
        {
            "name": "HirePulse Mobile",
            "role": "Mobile Developer",
            "tech_stack": ["TypeScript"],
            "description": "React Native Companion.",
            "url": "https://github.com/dev/hirepulse-mobile",
            "live_url": "",
        },
    ]

    merged = _ground_project_entries(
        llm_raw=llm_raw,
        heuristic_entries=heuristic_entries,
        text_lower=cv_text.lower(),
        allowed_urls=[
            "https://github.com/dev/hirepulse",
            "https://github.com/dev/hirepulse-mobile",
        ],
    )
    assert len(merged) == 2
    by_name = {p["name"]: p for p in merged}
    assert set(by_name.keys()) == {"HirePulse", "HirePulse Mobile"}
    assert by_name["HirePulse"]["url"] == "https://github.com/dev/hirepulse"
    assert by_name["HirePulse Mobile"]["url"] == "https://github.com/dev/hirepulse-mobile"
