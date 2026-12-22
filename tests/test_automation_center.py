"""Tests for Smart Discovery, Safe Auto-Apply Agent, Scheduler Controls, and Automation Center."""

from datetime import datetime, timedelta, timezone

import pytest

from agents.auto_apply_agent import run_auto_apply_for_job
from agents.communication_agent import process_recruiter_message
from automation.scheduler import (
    get_scheduler_status,
    pause_scheduler,
    resume_scheduler,
    start_scheduler,
    stop_scheduler,
)
from config.settings import get_settings
from database.models import ActivityLog, Application, AutomationRule, Job
from database.session import SessionLocal, init_db, reset_engine
from integrations.job_scraper import (
    JobScraper,
    infer_experience_level,
    is_expired_listing,
    is_worldwide_remote,
)
from services.communication_service import ingest_message
from services.job_service import upsert_discovered_job
from services.profile_service import get_active_profile


@pytest.fixture()
def db_session(tmp_path):
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_automation.db"
    engine = reset_engine(f"sqlite:///{db_file}")
    init_db(engine)
    with SessionLocal() as db:
        yield db


def test_smart_discovery_helpers_and_jobicy_parser(monkeypatch):
    assert is_worldwide_remote("Worldwide Remote") is True
    assert is_worldwide_remote("Remote - Anywhere") is True
    assert is_worldwide_remote("Berlin, Germany (Onsite)") is False

    assert infer_experience_level("Software Engineer Intern", "Paid internship") == "intern"
    assert infer_experience_level("Associate Python Developer", "") == "associate"
    assert infer_experience_level("Junior Full-Stack Developer", "") == "junior"

    old_date = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    assert is_expired_listing({"title": "Dev", "description": "", "posted_at": old_date}) is True
    assert (
        is_expired_listing(
            {"title": "Dev", "description": "This position has been filled and job closed."}
        )
        is True
    )

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "jobs": [
                    {
                        "id": 991,
                        "jobTitle": "Junior Python Developer",
                        "companyName": "GlobalPy",
                        "jobGeo": "Worldwide",
                        "jobLevel": "Entry-Level",
                        "jobType": ["Full-time"],
                        "jobDescription": "<p>Build FastAPI and Django APIs.</p><script>bad()</script>",
                        "url": "https://example.com/jobs/991",
                    }
                ]
            }

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get(self, url, params=None):
            return _FakeResp()

    monkeypatch.setattr("integrations.job_scraper.httpx.Client", _FakeClient)
    items = JobScraper().fetch_jobicy_jobs(query="python", limit=5)
    assert len(items) == 1
    assert items[0]["source"] == "jobicy"
    assert items[0]["raw_data"]["worldwide_remote"] is True
    assert "script" not in items[0]["description"].lower()
    assert "Python" in items[0]["skills_required"]


def test_auto_apply_blocks_sample_and_requires_verified_submission(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id

    # Enable explicit auto mode for test
    rule = (
        db_session.query(AutomationRule)
        .filter(
            AutomationRule.user_id == uid,
            AutomationRule.rule_name == "auto_submit_applications",
        )
        .first()
    )
    rule.enabled = True
    rule.require_approval = False
    rule.min_compatibility_score = 0.0
    rule.max_daily_actions = 5
    rule.config = {"approval_mode": "auto", "never_bypass_captcha": True}
    db_session.commit()

    # 1. Sample jobs must ALWAYS be blocked from auto-submission
    sample_job, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Junior Full-Stack Developer",
            "company": "DemoCo",
            "source": "sample",
            "source_url": "https://example.com/sample",
            "description": "Python FastAPI React",
            "skills_required": ["Python", "FastAPI"],
        },
        user_id=uid,
    )
    db_session.commit()
    res_sample = run_auto_apply_for_job(db_session, sample_job.id, user_id=uid)
    assert res_sample["submitted"] is False
    assert "sample" in res_sample["reason"].lower()

    # 2. Unverified external submission must NOT mark application as submitted
    real_job, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Junior Full-Stack Developer",
            "company": "RealTech",
            "source": "remotive",
            "source_url": "https://realtech.example.com/apply/1",
            "description": "Python, FastAPI, React, TypeScript, PostgreSQL",
            "skills_required": ["Python", "FastAPI", "React"],
        },
        user_id=uid,
    )
    db_session.commit()

    class _UnverifiedBrowser:
        def fill_and_submit_application(self, **kwargs):
            return {
                "ok": False,
                "submitted": False,
                "verified": False,
                "blocked": True,
                "reason": "CAPTCHA detected; stopped.",
            }

    res_unv = run_auto_apply_for_job(
        db_session,
        real_job.id,
        user_id=uid,
        browser_client=_UnverifiedBrowser(),
    )
    assert res_unv["submitted"] is False
    assert res_unv["verified"] is False
    app_row = db_session.query(Application).filter(Application.job_id == real_job.id).first()
    assert app_row.status != "submitted"

    # 3. Verified external submission DOES mark application submitted
    class _VerifiedBrowser:
        def fill_and_submit_application(self, **kwargs):
            assert kwargs["allow_submit"] is True
            assert kwargs["cv_pdf_path"].endswith(".pdf")
            return {
                "ok": True,
                "submitted": True,
                "verified": True,
                "blocked": False,
                "uploaded_cv": True,
                "filled_fields": ["full_name", "email"],
                "confirmation_url": "https://realtech.example.com/apply/thank-you",
                "confirmation_text": "thank you for applying",
            }

    res_ok = run_auto_apply_for_job(
        db_session,
        real_job.id,
        user_id=uid,
        browser_client=_VerifiedBrowser(),
    )
    assert res_ok["submitted"] is True
    assert res_ok["verified"] is True
    db_session.refresh(app_row)
    assert app_row.status == "submitted"


def test_scheduler_start_pause_resume_stop_lifecycle():
    start_scheduler()
    st = get_scheduler_status()
    assert st["state"] == "running"
    assert any(j["id"] == "careerpilot_recheck_saved_jobs" for j in st["jobs"])

    st_paused = pause_scheduler()
    assert st_paused["state"] == "paused"

    st_resumed = resume_scheduler()
    assert st_resumed["state"] == "running"

    st_stopped = stop_scheduler()
    assert st_stopped["state"] == "stopped"


def test_email_assessment_updates_status_and_unconnected_gmail_never_auto_sends(db_session):
    profile = get_active_profile(db_session)
    uid = profile.user_id

    job, _ = upsert_discovered_job(
        db_session,
        {
            "title": "Python Developer",
            "company": "AssessCorp",
            "source": "remotive",
            "description": "Python and Django APIs",
            "skills_required": ["Python", "Django"],
        },
        user_id=uid,
    )
    db_session.commit()
    app_row = Application(
        user_id=uid,
        job_id=job.id,
        profile_id=profile.id,
        dedup_signature="assess-corp-sig",
        status="submitted",
        customized_cv_markdown="CV",
        cover_letter="CL",
    )
    db_session.add(app_row)
    db_session.commit()

    msg, _ = ingest_message(
        db_session,
        {
            "sender_name": "AssessCorp Hiring",
            "sender_email": "talent@assesscorp.example.com",
            "subject": "Technical Assessment for Python Developer at AssessCorp",
            "body": "Hi! Please complete our coding test / technical assessment link within 48 hours.",
            "application_id": app_row.id,
        },
        user_id=uid,
    )
    process_recruiter_message(db_session, msg.id, user_id=uid)
    db_session.refresh(app_row)
    assert app_row.status == "assessment"

    # Enable controlled auto-send WITHOUT Gmail connected -> must keep draft, NOT fake sent
    email_rule = (
        db_session.query(AutomationRule)
        .filter(
            AutomationRule.user_id == uid,
            AutomationRule.rule_name == "auto_reply_routine_emails",
        )
        .first()
    )
    email_rule.enabled = True
    email_rule.require_approval = False
    email_rule.config = {
        "email_mode": "controlled_auto_send",
        "allowed_classifications": ["application_confirmation"],
    }
    db_session.commit()

    conf_msg, _ = ingest_message(
        db_session,
        {
            "sender_name": "AssessCorp ATS",
            "sender_email": "no-reply@assesscorp.example.com",
            "subject": "Thank you for applying to AssessCorp",
            "body": "We received your application for Python Developer.",
            "application_id": app_row.id,
        },
        user_id=uid,
    )
    updated = process_recruiter_message(db_session, conf_msg.id, user_id=uid)
    assert updated.status != "sent"
    skipped_log = (
        db_session.query(ActivityLog)
        .filter(ActivityLog.action == "auto_send_skipped_unconnected_gmail")
        .first()
    )
    assert skipped_log is not None
