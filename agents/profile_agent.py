"""Profile Agent: maintains per-user candidate skills, education, projects, and leadership."""

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import Job, Profile
from services.audit_service import log_activity
from services.profile_service import get_active_profile, update_profile
from services.safety_service import extract_verified_facts


def load_profile_context(
    db: Session,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Retrieve and log the verified candidate profile snapshot for downstream agents."""
    profile = get_active_profile(db, user_id=user_id)
    facts = extract_verified_facts(profile)
    log_activity(
        db,
        agent_name="ProfileAgent",
        action="load_profile_context",
        summary=(
            f"Loaded verified profile for {profile.full_name} "
            f"({len(profile.skills or [])} skills, {len(profile.projects or [])} projects)."
        ),
        workflow_run_id=workflow_run_id,
        entity_type="profile",
        entity_id=profile.id,
        user_id=profile.user_id,
    )
    db.commit()
    return facts


def update_profile_details(
    db: Session, updates: Dict[str, Any], user_id: Optional[int] = None
) -> Profile:
    """Update editable profile details cleanly for user_id."""
    return update_profile(db, updates, user_id=user_id)


def rank_relevant_projects(profile: Profile, job: Job) -> List[Dict[str, Any]]:
    """Rank candidate projects by overlap with a job's title, skills, and description."""
    job_text = f"{job.title} {job.description} {' '.join(job.skills_required or [])}".lower()
    scored: List[tuple[int, Dict[str, Any]]] = []
    for proj in profile.projects or []:
        stack = proj.get("tech_stack") or []
        desc = (proj.get("description") or "").lower()
        name = proj.get("name", "")
        hits = sum(1 for tech in stack if tech.lower() in job_text)
        if "ai" in job_text and "ai" in f"{name} {desc}".lower():
            hits += 2
        if any(w in job_text for w in ("full-stack", "fullstack", "web", "backend", "frontend")):
            hits += 1
        scored.append((hits, proj))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [proj for _, proj in scored]
