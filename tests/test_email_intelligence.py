"""Comprehensive tests for Email Intelligence, Gmail OAuth status, thread tracking, notifications, and safety gates."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from config.settings import get_settings
from database.session import SessionLocal, init_db, reset_engine
from services.application_service import approve_application, create_application_draft
from services.communication_service import (
    DuplicateReplyError,
    approve_and_send_reply,
    ingest_message,
)
from services.job_service import upsert_discovered_job
from services.profile_service import get_active_profile
from services.safety_service import SafetyPolicyError


@pytest.fixture()
def client(tmp_path) -> TestClient:
    settings = get_settings()
    settings.cv_storage_dir = str(tmp_path / "cvs")
    db_file = tmp_path / "test_email_intel.db"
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


def test_promotional_email_ignored_and_creates_no_notification(client: TestClient):
    res = client.post(
        "/api/messages/ingest",
        json={
            "sender_name": "MegaStore Deals",
            "sender_email": "marketing@megastore.example.com",
            "subject": "50% Off Flash Sale - Unsubscribe anytime",
            "body": "Claim your coupon promo code today! Click unsubscribe to opt out.",
            "list_unsubscribe": "<mailto:unsubscribe@megastore.example.com>",
            "auto_draft": True,
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["is_job_related"] is False
    assert data["status"] == "ignored"
    assert data["draft_reply"] == ""

    notifs = client.get("/api/notifications").json()
    assert len(notifs) == 0


def test_eight_category_classification_and_notifications(client: TestClient):
    cases = [
        ("job_offer", "urgent", "Job Offer: Junior Full-Stack Developer", "We are pleased to offer you the Junior Developer position with compensation details."),
        ("interview_invite", "urgent", "Interview Invitation - Tomorrow", "Please share your availability for a zoom call interview tomorrow."),
        ("technical_assessment", "high", "Coding Challenge Invitation", "Please complete this HackerRank technical assessment within 48 hours."),
        ("cv_portfolio_request", "high", "Request for Updated CV and Portfolio", "Could you send your latest CV and GitHub portfolio links?"),
        ("rejection", "normal", "Application Status Update", "Unfortunately we are not moving forward and have selected other candidates."),
        ("follow_up_needed", "normal", "Checking in on your interest", "Following up to ask if you are still interested in the role."),
        ("application_confirmation", "low", "Thank you for applying to Acme", "We received your application successfully."),
        ("recruiter_inquiry", "high", "Quick question from Hiring Manager", "Hi Kinza, we saw your Next.js work and wanted to ask about your notice period."),
    ]
    for idx, (expected_cat, expected_urg, subj, body) in enumerate(cases):
        res = client.post(
            "/api/messages/ingest",
            json={
                "sender_name": f"Recruiter {idx}",
                "sender_email": f"recruiter{idx}@techco.example.com",
                "subject": subj,
                "body": body,
                "auto_draft": True,
            },
        )
        assert res.status_code == 201
        msg = res.json()
        assert msg["is_job_related"] is True
        assert msg["classification"] == expected_cat
        assert msg["urgency"] == expected_urg

    notifs = client.get("/api/notifications?unread_only=true").json()
    urgent_notifs = [n for n in notifs if n["priority"] == "urgent"]
    assert len(urgent_notifs) >= 2

    # Mark one read and verify remaining unread
    first_id = notifs[0]["id"]
    client.post(f"/api/notifications/{first_id}/read")
    remaining = client.get("/api/notifications?unread_only=true").json()
    assert len(remaining) == len(notifs) - 1

    # Mark all read
    mark_all = client.post("/api/notifications/mark-all-read").json()
    assert mark_all["marked_read"] == len(remaining)


def test_thread_history_duplicate_reply_prevention_and_controlled_automation(
    client: TestClient, monkeypatch
):
    with SessionLocal() as db:
        profile = get_active_profile(db)
        job, _ = upsert_discovered_job(
            db, {"title": "Junior Full-Stack Developer", "company": "ThreadCo", "source": "sample"}
        )
        db.commit()
        app = create_application_draft(
            db, job=job, profile=profile, customized_cv_markdown="CV", cover_letter="CL"
        )
        approve_application(db, app.id, user_id=profile.user_id)
        app_id = app.id

    # Ingest two messages in same Gmail thread
    m1 = client.post(
        "/api/messages/ingest",
        json={
            "sender_name": "Thread Recruiter",
            "sender_email": "hr@threadco.example.com",
            "subject": "Your application to ThreadCo",
            "body": "Thank you for applying! We received your application.",
            "gmail_thread_id": "thread-abc-1",
            "application_id": app_id,
            "auto_draft": True,
        },
    ).json()
    m2 = client.post(
        "/api/messages/ingest",
        json={
            "sender_name": "Thread Recruiter",
            "sender_email": "hr@threadco.example.com",
            "subject": "Re: Your application to ThreadCo",
            "body": "We would love to invite you for an interview! Please share your availability.",
            "gmail_thread_id": "thread-abc-1",
            "application_id": app_id,
            "auto_draft": True,
        },
    ).json()

    # Thread history returns both chronologically
    thread = client.get(f"/api/messages/{m2['id']}/thread").json()
    assert len(thread) == 2

    # Application communication history works
    comm_hist = client.get(f"/api/applications/{app_id}/communications").json()
    assert len(comm_hist["messages"]) == 2
    assert len(comm_hist["interviews"]) >= 1

    # Sending reply works once, duplicate send returns 409 Conflict
    send1 = client.post(
        f"/api/messages/{m2['id']}/approve-send",
        json={"edited_reply": "Thanks! Looking forward to speaking Tuesday."},
    )
    assert send1.status_code == 200
    send2 = client.post(
        f"/api/messages/{m2['id']}/approve-send",
        json={"edited_reply": "Thanks! Looking forward to speaking Tuesday."},
    )
    assert send2.status_code == 409

    # Controlled automation: sensitive interview invite CANNOT auto-send even when routine rule enabled
    with SessionLocal() as db:
        from database.models import AutomationRule

        rule = (
            db.query(AutomationRule)
            .filter(AutomationRule.rule_name == "auto_reply_routine_emails")
            .first()
        )
        rule.enabled = True
        rule.require_approval = False
        db.commit()

        # Sensitive interview invite blocked
        invite_msg, _ = ingest_message(
            db,
            {
                "sender_email": "hr@threadco.example.com",
                "subject": "Interview invite & salary expectations",
                "body": "Can you confirm your interview tomorrow and salary expectations?",
                "draft_reply": "Confirmed!",
                "classification": "interview_invite",
            },
        )
        with pytest.raises(SafetyPolicyError):
            approve_and_send_reply(db, invite_msg.id, auto_triggered=True)

        # Routine application confirmation stays draft when email_mode is approve_before_sending or Gmail is disconnected
        routine_msg, _ = ingest_message(
            db,
            {
                "sender_email": "noreply@threadco.example.com",
                "subject": "Thank you for applying",
                "body": "We received your application.",
            },
        )
        from agents.communication_agent import process_recruiter_message

        unconnected_routine = process_recruiter_message(db, routine_msg.id)
        assert unconnected_routine.classification == "application_confirmation"
        assert unconnected_routine.status == "draft_pending_approval"
        assert unconnected_routine.auto_sent is False

        # Routine application confirmation IS auto-sent when controlled_auto_send is enabled AND Gmail is connected
        rule.config = {**(rule.config or {}), "email_mode": "controlled_auto_send"}
        db.commit()

        sent_calls = []

        class _FakeConnectedGmail:
            is_configured = True

            def fetch_thread_messages(self, thread_id):
                return []

            def send_reply(self, to, subject, body, thread_id=None, **kwargs):
                sent_calls.append({"to": to, "subject": subject, "body": body})
                return {"sent": True, "id": "fake-sent-1"}

        monkeypatch.setattr(
            "agents.communication_agent.get_user_gmail_client",
            lambda _db, _uid: _FakeConnectedGmail(),
        )
        processed_routine = process_recruiter_message(db, routine_msg.id)
        assert processed_routine.classification == "application_confirmation"
        assert processed_routine.status == "sent"
        assert processed_routine.auto_sent is True
        assert len(sent_calls) == 1


def test_calendar_conflict_check_before_confirming_interview(client: TestClient):
    with SessionLocal() as db:
        profile = get_active_profile(db)
        job, _ = upsert_discovered_job(
            db, {"title": "Next.js Developer", "company": "CalCo", "source": "sample"}
        )
        db.commit()
        app = create_application_draft(
            db, job=job, profile=profile, customized_cv_markdown="CV", cover_letter="CL"
        )
        approve_application(db, app.id, user_id=profile.user_id)
        app_id = app.id

    msg = client.post(
        "/api/messages/ingest",
        json={
            "sender_name": "Cal HR",
            "sender_email": "cal@calco.example.com",
            "subject": "Interview invitation - CalCo",
            "body": "Let's schedule an interview next week.",
            "application_id": app_id,
            "auto_draft": True,
        },
    ).json()

    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(minutes=45)

    ok_res = client.post(
        f"/api/messages/{msg['id']}/confirm-interview",
        json={"slot_start": start.isoformat(), "slot_end": end.isoformat(), "sync_to_calendar": False},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["interview"]["status"] == "scheduled"

    # Overlapping slot must be blocked with 409 conflict
    conflict_res = client.post(
        f"/api/messages/{msg['id']}/confirm-interview",
        json={"slot_start": start.isoformat(), "slot_end": end.isoformat(), "sync_to_calendar": False},
    )
    assert conflict_res.status_code == 409


def test_gmail_oauth_status_endpoint(client: TestClient):
    res = client.get("/api/messages/oauth-status")
    assert res.status_code == 200
    body = res.json()
    assert body["configured_user_email"] == "kinzaw133@gmail.com"
    assert len(body["scopes"]) == 3
