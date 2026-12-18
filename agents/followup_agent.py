"""Follow-up Agent: detects per-user pending applications without recent response."""

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.base import get_llm_client
from database.models import Application, Profile
from services.audit_service import log_activity
from services.followup_service import (
    create_followup_reminder,
    find_applications_needing_followup,
)
from services.profile_service import get_active_profile


def _fallback_followup_message(
    app: Application, profile: Profile, days_elapsed: int
) -> Dict[str, str]:
    job_title = app.job.title if app.job else "the open role"
    company = app.job.company if app.job else "your team"
    subject = f"Following up on {job_title} application — {profile.full_name}"

    links = []
    if profile.portfolio_url:
        links.append(f"my portfolio ({profile.portfolio_url})")
    if profile.github_username:
        links.append(f"GitHub (https://github.com/{profile.github_username})")
    links_clause = (
        f" and you can also view my recent work on {' and '.join(links)}"
        if links
        else ""
    )

    body = (
        f"Hi {company} Hiring Team,\n\n"
        f"I hope you are doing well. I am writing to briefly follow up on my application "
        f"for the {job_title} position submitted {days_elapsed} days ago.\n\n"
        f"I remain very interested in contributing to {company}{links_clause}. "
        f"Please let me know if there is any additional information I can provide.\n\n"
        f"Thank you for your time,\n{profile.full_name}"
    )
    return {"subject": subject, "draft_message": body}


def scan_and_prepare_followups(
    db: Session,
    after_days: Optional[int] = None,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Identify stale submitted applications for a user and draft follow-up reminders."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    stale_apps = find_applications_needing_followup(
        db, after_days=after_days, user_id=uid
    )
    llm = get_llm_client()
    now = datetime.now(timezone.utc)

    created_ids: List[int] = []
    for app in stale_apps:
        anchor = app.last_contact_at or app.submitted_at or app.created_at
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=timezone.utc)
        days_elapsed = max(1, (now - anchor).days)

        fallback = lambda a=app, d=days_elapsed: _fallback_followup_message(a, profile, d)
        if llm.is_configured:
            ai_res = llm.chat_json(
                system_prompt=(
                    "Write a brief, polite job application follow-up email. "
                    "Never invent details. Return JSON with keys: subject, draft_message."
                ),
                user_prompt=json.dumps(
                    {
                        "candidate_name": profile.full_name,
                        "portfolio_url": profile.portfolio_url,
                        "github_url": f"https://github.com/{profile.github_username}"
                        if profile.github_username
                        else "",
                        "job_title": app.job.title if app.job else "",
                        "company": app.job.company if app.job else "",
                        "days_since_activity": days_elapsed,
                    }
                ),
                fallback_fn=fallback,
            )
            base = fallback()
            subject = ai_res.get("subject") or base["subject"]
            draft_msg = ai_res.get("draft_message") or base["draft_message"]
        else:
            base = fallback()
            subject = base["subject"]
            draft_msg = base["draft_message"]

        fu = create_followup_reminder(
            db=db,
            application_id=app.id,
            days_since_activity=days_elapsed,
            subject=subject,
            draft_message=draft_msg,
            due_at=now,
            user_id=uid,
        )
        created_ids.append(fu.id)

    log_activity(
        db,
        agent_name="FollowUpAgent",
        action="scan_followups",
        summary=f"Scanned pending applications and prepared {len(created_ids)} follow-up reminders.",
        workflow_run_id=workflow_run_id,
        user_id=uid,
    )
    db.commit()
    return {"created_count": len(created_ids), "followup_ids": created_ids}
