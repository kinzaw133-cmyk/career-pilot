
"""Unit tests for database models, deduplication, CV freshness, and safety guardrails."""

import pytest
from sqlalchemy.orm import Session

from database.session import init_db, reset_engine
from services.application_service import (
    approve_application,
    create_application_draft,
    submit_application,
)
from services.cv_portfolio_service import list_cvs, upload_and_parse_cv
from services.job_service import save_job_analysis, upsert_discovered_job
from services.profile_service import get_active_profile, update_profile
from services.safety_service import (
    DuplicateApplicationError,
    SafetyPolicyError,
    verify_grounded_content,
)

@pytest.fixture()
def db_session(tmp_path) -> Session:
    from config.settings import get_settings

    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    engine = reset_engine("sqlite:///:memory:")
    init_db(engine)
    from database.session import SessionLocal

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def test_default_profile_seeded_with_kinza_noor_knowledge_base(db_session: Session):
    profile = get_active_profile(db_session)
    assert profile.full_name == "Kinza Noor"
    assert profile.github_username == "kinzaw133-cmyk"
    assert profile.portfolio_url == "https://kinzanoor-portfoli.vercel.app/"

    skills_lower = {s.lower() for s in profile.skills}
    for expected in [
        "javascript",
        "typescript",
        "react.js",
        "next.js",
        "python",
        "django",
        "tailwind css",
        "supabase",
        "postgresql",
    ]:
        assert expected in skills_lower

    project_names = {p["name"] for p in profile.projects}
    for proj in [
        "Nimza",
        "EduVista",
        "Stayscape",
        "OfficeVoice",
        "Voxa AI",
        "Zuno",
        "Personal Portfolio",
    ]:
        assert proj in project_names

    cvs = list_cvs(db_session)
    assert len(cvs) == 2

def test_profile_update(db_session: Session):
    updated = update_profile(
        db_session,
        {"location": "Karachi, Pakistan (Remote)"},
    )
    assert updated.location == "Karachi, Pakistan (Remote)"

def test_job_deduplication_and_analysis_upsert(db_session: Session):
    profile = get_active_profile(db_session)
    job_payload = {
        "external_id": "job-101",
        "source": "sample",
        "source_url": "https://example.com/101",
        "title": "Junior Full-Stack Developer",
        "company": "Acme Corp",
        "description": "Next.js, React.js, TypeScript, Supabase, PostgreSQL",
        "skills_required": ["Next.js", "React.js", "TypeScript", "Supabase", "PostgreSQL"],
    }
    job1, created1 = upsert_discovered_job(db_session, job_payload)
    db_session.commit()
    job2, created2 = upsert_discovered_job(db_session, job_payload)

    assert created1 is True
    assert created2 is False
    assert job1.id == job2.id

    analysis = save_job_analysis(
        db_session,
        job1.id,
        profile.id,
        {
            "compatibility_score": 88.5,
            "recommendation": "strong_match",
            "matching_skills": ["Next.js", "TypeScript", "Supabase", "PostgreSQL"],
            "missing_skills": [],
            "relevant_projects": ["Nimza", "EduVista"],
            "strengths": ["Strong full-stack fit"],
            "gaps": [],
            "reasoning": "Matches core stack.",
            "model_used": "heuristic",
        },
    )
    db_session.commit()
    assert float(analysis.compatibility_score) == 88.5
    assert job1.status == "shortlisted"

def test_duplicate_application_blocked_and_approval_required(db_session: Session):
    profile = get_active_profile(db_session)

    job_a, _ = upsert_discovered_job(
        db_session,
        {
            "external_id": "dup-1",
            "source": "sample",
            "title": "Junior Full-Stack Engineer",
            "company": "Nova Labs",
        },
    )
    upsert_discovered_job(
        db_session,
        {
            "external_id": "dup-2",
            "source": "remotive",
            "title": "Junior Full-Stack Engineer",
            "company": "Nova Labs",
        },
    )
    db_session.commit()

    app = create_application_draft(
        db_session,
        job=job_a,
        profile=profile,
        customized_cv_markdown="# CV\nBuilt Nimza and EduVista with Next.js and Supabase.",
        cover_letter="Dear Hiring Manager, I built Nimza and EduVista.",
    )
    assert app.status == "pending_approval"
    assert app.approved_by_user is False

    with pytest.raises(SafetyPolicyError):
        submit_application(db_session, app.id, user_id=profile.user_id)

    approve_application(db_session, app.id, user_id=profile.user_id)

    submitted = submit_application(
        db_session,
        app.id,
        user_id=profile.user_id,
    )
    assert submitted is not None
    assert submitted.status == "submitted"
    assert submitted.submitted_at is not None

def test_outdated_cv_blocked_until_checked(db_session: Session):
    profile = get_active_profile(db_session)

    v1 = upload_and_parse_cv(
        db_session,
        original_filename="cv_v1.txt",
        file_bytes=b"Kinza Noor Full-Stack Developer Next.js TypeScript",
        role_focus="Full-Stack Developer",
    )
    v2 = upload_and_parse_cv(
        db_session,
        original_filename="cv_v2.txt",
        file_bytes=b"Kinza Noor Full-Stack Developer Next.js TypeScript Supabase",
        role_focus="Full-Stack Developer",
        replace_cv_id=v1.id,
    )
    assert v2.version_number >= 2

    db_session.refresh(v1)
    assert v1.is_latest is False
    assert v2.is_latest is True

    job, _ = upsert_discovered_job(
        db_session,
        {
            "external_id": "cv-check-1",
            "source": "sample",
            "title": "Next.js Dev",
            "company": "TestCo",
        },
    )
    db_session.commit()

    app = create_application_draft(
        db_session,
        job=job,
        profile=profile,
        customized_cv_markdown="CV",
        cover_letter="Cover",
        selected_cv_id=v1.id,
    )
    approve_application(db_session, app.id, user_id=profile.user_id)

    with pytest.raises(SafetyPolicyError):
        submit_application(
            db_session,
            app.id,
            acknowledge_outdated_cv=False,
            user_id=profile.user_id,
        )

    submitted = submit_application(
        db_session,
        app.id,
        acknowledge_outdated_cv=True,
        user_id=profile.user_id,
    )
    assert submitted.status == "submitted"

def test_grounding_safety_check_flags_exaggerated_years(db_session: Session):
    profile = get_active_profile(db_session)

    ok_check = verify_grounded_content(
        "Built Nimza and Stayscape using Next.js, Supabase, and PostgreSQL.",
        profile,
    )
    assert ok_check["grounded"] is True
    assert "Nimza" in ok_check["verified_projects"]
    assert "Stayscape" in ok_check["verified_projects"]

    bad_check = verify_grounded_content(
        "I have 10+ years of professional experience leading enterprise teams.",
        profile,
    )
    assert bad_check["grounded"] is False
    assert len(bad_check["warnings"]) >= 1

def test_grounding_checks_unverified_tech_word_boundaries_and_aliases(db_session: Session):
    from database.models import Profile
    from services.auth_service import register_user

    profile = get_active_profile(db_session)

    alias_ok = verify_grounded_content(
        "Proficient with Next.js 15, React 19, and DRF. Built projects hosted on GitHub.",
        profile,
    )
    assert alias_ok["grounded"] is True
    assert "Git" not in alias_ok["verified_skills"]

    unverified_tech = verify_grounded_content(
        "Technical Skills: Python, AWS, Docker\nExperienced with Kubernetes.",
        profile,
        missing_skills=None,
    )
    assert unverified_tech["grounded"] is False
    joined_warnings = " ".join(unverified_tech["warnings"])
    assert "AWS" in joined_warnings
    assert "Docker" in joined_warnings
    assert "Kubernetes" in joined_warnings

    u2 = register_user(
        db_session,
        "solo@example.com",
        "SoloPassword123!",
        "Solo Dev",
    )
    p2 = db_session.query(Profile).filter(Profile.user_id == u2.id).first()
    p2.skills = ["Python", "SQLite"]
    p2.experience = []
    db_session.commit()

    sqlite_only = verify_grounded_content("Built tools with SQLite.", p2)
    assert sqlite_only["grounded"] is True

    fake_emp = verify_grounded_content("I previously worked at Acme Corp.", p2)
    assert fake_emp["grounded"] is False

def test_reset_profile_blocked_for_non_demo_user(db_session: Session):
    from services.auth_service import register_user
    from services.profile_service import reset_profile_to_default

    u2 = register_user(
        db_session,
        "other@example.com",
        "OtherPassword123!",
        "Other User",
    )
    with pytest.raises(PermissionError):
        reset_profile_to_default(db_session, user_id=u2.id)


def test_application_service_requires_user_id_and_isolates_users(db_session: Session):
    from services.application_service import (
        approve_application,
        get_application_detail,
        list_applications,
        reject_application,
        select_application_cv,
        submit_application,
        update_application_status,
    )
    from services.auth_service import register_user

    profile_a = get_active_profile(db_session)
    user_b = register_user(
        db_session,
        "isolated.b@example.com",
        "IsolatedPass123!",
        "User B",
    )
    job_a, _ = upsert_discovered_job(
        db_session,
        {
            "external_id": "iso-job-1",
            "source": "sample",
            "title": "Backend Engineer",
            "company": "IsoCorp",
        },
        user_id=profile_a.user_id,
    )
    db_session.commit()
    app_a = create_application_draft(
        db_session,
        job=job_a,
        profile=profile_a,
        customized_cv_markdown="CV",
        cover_letter="CL",
    )
    cv_b = upload_and_parse_cv(
        db_session,
        original_filename="b_cv.txt",
        file_bytes=b"User B Python",
        role_focus="Python Developer",
        user_id=user_b.id,
    )

    # All scoped operations must reject missing user_id via TypeError
    with pytest.raises(TypeError):
        list_applications(db_session)
    with pytest.raises(TypeError):
        reject_application(db_session, app_a.id)
    with pytest.raises(TypeError):
        submit_application(db_session, app_a.id)
    with pytest.raises(TypeError):
        update_application_status(db_session, app_a.id, "rejected")

    # User B must not read, list, attach CV to, or mutate User A's application
    assert list_applications(db_session, user_id=user_b.id) == []
    assert len(list_applications(db_session, user_id=profile_a.user_id)) == 1
    assert get_application_detail(db_session, app_a.id, user_id=user_b.id) is None
    assert approve_application(db_session, app_a.id, user_id=user_b.id) is None
    assert reject_application(db_session, app_a.id, user_id=user_b.id) is None
    assert submit_application(db_session, app_a.id, user_id=user_b.id) is None
    assert (
        update_application_status(db_session, app_a.id, "rejected", user_id=user_b.id)
        is None
    )
    assert select_application_cv(db_session, app_a.id, cv_b.id, user_id=user_b.id) is None

    # User A cannot attach User B's CV either
    with pytest.raises(SafetyPolicyError):
        select_application_cv(
            db_session, app_a.id, cv_b.id, user_id=profile_a.user_id
        )
    with pytest.raises(SafetyPolicyError):
        approve_application(
            db_session, app_a.id, user_id=profile_a.user_id, selected_cv_id=cv_b.id
        )

    # Owner can still update and reject normally
    updated = update_application_status(
        db_session, app_a.id, "assessment", user_id=profile_a.user_id
    )
    assert updated is not None and updated.status == "assessment"
    rejected = reject_application(
        db_session, app_a.id, user_id=profile_a.user_id, reason="Not pursuing"
    )
    assert rejected is not None and rejected.status == "withdrawn"
