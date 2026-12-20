"""Tests for PyMuPDF/python-docx CV upload, original preservation, versioning, CV selection, and GitHub sync."""

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from config.settings import get_settings
from database.session import init_db, reset_engine


@pytest.fixture()
def client(tmp_path) -> TestClient:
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
