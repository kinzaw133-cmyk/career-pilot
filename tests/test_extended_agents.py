"""Tests for Eligibility, Answer Bank, Company Research, Interview Intelligence, and Analytics."""

import pytest

from agents.application_answer_agent import (
    generate_application_answers,
    get_answer_bank,
    save_answer_bank_entry,
)
from agents.company_research_agent import research_company
from agents.interview_intelligence_agent import (
    build_interview_prep_kit,
    evaluate_mock_answer,
)
from agents.job_eligibility_agent import evaluate_job_eligibility
from config.settings import get_settings
from database.models import Application
from database.session import SessionLocal, init_db, reset_engine
from services.analytics_service import get_career_analytics
from services.job_service import upsert_discovered_job
from services.profile_service import get_active_profile


@pytest.fixture()
def db_session(tmp_path):
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_extended.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)
    with SessionLocal() as db:
        yield db


def test_job_eligibility_does_not_assume_remote_means_worldwide(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id

    us_only, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Python Developer",
            "company": "USOnlyCorp",
            "source": "remotive",
            "location": "Remote",
            "remote_type": "remote",
            "description": "US only. Must reside in the United States. No visa sponsorship offered.",
        },
        user_id=uid,
    )
    bare_remote, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Frontend Developer",
            "company": "AmbiguousCo",
            "source": "arbeitnow",
            "location": "Remote",
            "remote_type": "remote",
            "description": "Work with React and TypeScript.",
        },
        user_id=uid,
    )
    global_remote, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Junior Full-Stack Developer",
            "company": "GlobalCo",
            "source": "jobicy",
            "location": "Worldwide Remote",
            "remote_type": "remote",
            "description": "Work from anywhere globally. 1+ year or strong project portfolio.",
        },
        user_id=uid,
    )
    db_session.commit()

    r_us = evaluate_job_eligibility(db_session, us_only.id, user_id=uid, applicant_country="Pakistan")
    assert r_us["status"] == "Not Eligible"

    r_bare = evaluate_job_eligibility(db_session, bare_remote.id, user_id=uid, applicant_country="Pakistan")
    assert r_bare["status"] == "Possibly Eligible"
    assert r_bare["worldwide_remote_confirmed"] is False

    r_glob = evaluate_job_eligibility(db_session, global_remote.id, user_id=uid, applicant_country="Pakistan")
    assert r_glob["status"] == "Eligible"
    assert r_glob["worldwide_remote_confirmed"] is True


def test_application_answer_agent_reuses_bank_and_stays_grounded(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id

    save_answer_bank_entry(
        db_session,
        question="Why are you applying to us?",
        answer="I enjoy building clean full-stack applications with React, Next.js, and FastAPI.",
        user_id=uid,
    )
    assert len(get_answer_bank(db_session, user_id=uid)) == 1

    res = generate_application_answers(
        db_session,
        questions=[
            "Why are you applying to us?",
            "Tell us about your work experience.",
        ],
        user_id=uid,
    )
    assert len(res["answers"]) == 2
    assert res["answers"][0]["source"] == "answer_bank"
    exp_ans = res["answers"][1]["answer"].lower()
    assert "project" in exp_ans or "experience" in exp_ans


def test_company_research_never_fabricates_reputation_or_news(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id
    job, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Python Developer",
            "company": "EduSpark",
            "source": "remotive",
            "description": "EdTech learning platform built with Django and PostgreSQL.",
            "skills_required": ["Python", "Django", "PostgreSQL"],
        },
        user_id=uid,
    )
    db_session.commit()

    brief = research_company(
        db_session,
        company_name="EduSpark",
        job_id=job.id,
        user_id=uid,
        fetch_live=False,
    )
    assert brief["ok"] is True
    assert brief["industry"] == "EdTech"
    assert "not publicly verified" in brief["reputation_summary"].lower()
    assert "not fetched" in brief["recent_news"].lower()


def test_interview_intelligence_prep_and_mock_evaluation(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id
    job, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Junior Full-Stack Developer",
            "company": "StackLabs",
            "source": "remotive",
            "description": "Next.js, React, TypeScript, and Docker.",
            "skills_required": ["Next.js", "React", "TypeScript", "Docker"],
        },
        user_id=uid,
    )
    db_session.commit()

    kit = build_interview_prep_kit(db_session, job.id, user_id=uid)
    assert kit["ok"] is True
    assert len(kit["questions"]) >= 4

    q0 = kit["questions"][0]
    fb = evaluate_mock_answer(
        db_session,
        job_id=job.id,
        question_id=q0["id"],
        question=q0["question"],
        user_answer=(
            "In Nimza, I built the frontend and REST API integration using Next.js and React. "
            "I structured reusable components, handled error states cleanly, tested endpoints, "
            "and delivered the full workflow on schedule with my team."
        ),
        user_id=uid,
    )
    assert fb["score"] >= 70
    assert q0["id"] in fb["practiced_ids"]


def test_career_analytics_returns_real_sql_counts(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id
    j1, _ = upsert_discovered_job(
        db_session,
        {"title": "Full-Stack Dev", "company": "Alpha", "source": "remotive"},
        user_id=uid,
    )
    db_session.commit()
    db_session.add(
        Application(
            user_id=uid,
            job_id=j1.id,
            profile_id=profile.id,
            dedup_signature="alpha-sig",
            status="interviewing",
            customized_cv_markdown="CV",
            cover_letter="CL",
        )
    )
    db_session.commit()

    analytics = get_career_analytics(db_session, user_id=uid)
    s = analytics["summary"]
    assert s["jobs_discovered"] == 1
    assert s["applications_submitted"] == 1
    assert s["interviews_received"] == 1
    assert s["response_rate_pct"] == 100.0
    assert s["interview_conversion_rate_pct"] == 100.0
    assert analytics["by_source"][0]["source"] == "remotive"
