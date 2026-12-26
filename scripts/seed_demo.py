"""Seed demo jobs, compatibility analyses, application drafts, recruiter messages, interviews, and follow-ups."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agents.application_agent import prepare_application_for_job
from agents.communication_agent import process_recruiter_message
from agents.followup_agent import scan_and_prepare_followups
from agents.job_analyzer_agent import analyze_jobs_for_profile
from agents.job_finder_agent import discover_jobs
from config.settings import get_settings
from database.models import Application, FollowUp, Interview, RecruiterMessage, User
from database.session import db_session_scope, init_db
from services.application_service import approve_application, submit_application
from services.communication_service import ingest_message
from services.interview_service import create_interview


def seed_demo_data() -> None:
    if get_settings().is_production:
        raise RuntimeError("Refusing to seed demo data when APP_ENV=production.")
    init_db()
    with db_session_scope() as db:
        default_user = db.query(User).order_by(User.id.asc()).first()
        uid = default_user.id if default_user else 1
        discovered = discover_jobs(db, sources=["sample"], limit_per_source=10, user_id=uid)
        analyze_jobs_for_profile(db, job_ids=discovered["job_ids"], user_id=uid)

        # Prepare application draft for first strong match
        if discovered["job_ids"]:
            first_job_id = discovered["job_ids"][0]
            existing_apps = db.query(Application).filter(Application.user_id == uid).count()
            if existing_apps == 0:
                app1 = prepare_application_for_job(db, first_job_id, user_id=uid)
                # Create a submitted older application on job #2 so follow-up demo works
                if len(discovered["job_ids"]) > 1:
                    app2 = prepare_application_for_job(db, discovered["job_ids"][1], user_id=uid)
                    approve_application(db, app2.id, user_id=uid)
                    submit_application(db, app2.id, user_id=uid)
                    stale_dt = datetime.now(timezone.utc) - timedelta(days=7)
                    app2.submitted_at = stale_dt
                    app2.last_contact_at = stale_dt
                    db.commit()

                # Demo recruiter message requesting CV & interview slots
                if db.query(RecruiterMessage).filter(RecruiterMessage.user_id == uid).count() == 0:
                    msg, _ = ingest_message(
                        db,
                        {
                            "sender_name": "Ayesha Talent Team",
                            "sender_email": "talent@novastack.example.com",
                            "subject": "Interview & Portfolio Request — Junior Full-Stack Developer",
                            "body": (
                                "Hi Kinza, we reviewed your application for NovaStack Labs! "
                                "Could you share your latest CV, your portfolio link, and a few time slots next week?"
                            ),
                            "application_id": app1.id,
                        },
                        user_id=uid,
                    )
                    process_recruiter_message(db, msg.id, user_id=uid)

                # Demo scheduled interview if none exists
                if db.query(Interview).filter(Interview.user_id == uid).count() == 0 and len(discovered["job_ids"]) > 1:
                    start = (datetime.now(timezone.utc) + timedelta(days=3)).replace(
                        hour=11, minute=0, second=0, microsecond=0
                    )
                    create_interview(
                        db,
                        application_id=app1.id,
                        job_id=first_job_id,
                        title="Technical Intro — NovaStack Labs",
                        interviewer_name="Ayesha Khan",
                        interviewer_email="talent@novastack.example.com",
                        scheduled_start=start,
                        scheduled_end=start + timedelta(minutes=45),
                        timezone_str="Asia/Karachi",
                        status="proposed",
                        notes="Demo proposed interview record.",
                        user_id=uid,
                    )

        if db.query(FollowUp).filter(FollowUp.user_id == uid).count() == 0:
            scan_and_prepare_followups(db, after_days=5, user_id=uid)

    print("Demo data seeded successfully.")


if __name__ == "__main__":
    seed_demo_data()
