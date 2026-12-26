"""Service layer for managing per-user centralized knowledge base profiles."""

from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import Profile, User
from database.session import _load_default_profile_data, seed_defaults
from integrations.github_client import normalize_github_username
from services.audit_service import log_activity


def resolve_user_id(db: Session, user_id: Optional[int] = None) -> int:
    """Resolve an explicit user_id, or fall back to the active/default user in dev/tests only."""
    if user_id is not None:
        return int(user_id)
    if get_settings().is_production:
        raise RuntimeError(
            "Explicit user_id is required in production (no implicit default-user fallback)."
        )
    active_uid = (
        db.query(Profile.user_id)
        .filter(Profile.is_active.is_(True))
        .order_by(Profile.id.asc())
        .scalar()
    )
    if active_uid is not None:
        return int(active_uid)
    first_uid = db.query(User.id).order_by(User.id.asc()).scalar()
    if first_uid is not None:
        return int(first_uid)
    seed_defaults(db)
    seeded_uid = db.query(User.id).order_by(User.id.asc()).scalar()
    return int(seeded_uid) if seeded_uid is not None else 1


def get_active_profile(db: Session, user_id: Optional[int] = None) -> Profile:
    """
    Return the active candidate profile for the given user.
    If user_id is omitted in dev/tests, returns the first active profile (seeding if empty).
    In production, user_id must always be explicitly provided.
    If user_id is explicitly provided for a new user without a profile, creates an
    isolated blank profile (never leaks another user's data).
    """
    if user_id is None:
        if get_settings().is_production:
            raise RuntimeError(
                "Explicit user_id is required in production (no implicit default-profile fallback)."
            )
        existing_any = (
            db.query(Profile)
            .filter(Profile.is_active.is_(True))
            .order_by(Profile.id.asc())
            .first()
        )
        if existing_any is not None:
            return existing_any
        seed_defaults(db)
        seeded = (
            db.query(Profile)
            .filter(Profile.is_active.is_(True))
            .order_by(Profile.id.asc())
            .first()
        )
        assert seeded is not None
        return seeded

    profile = (
        db.query(Profile)
        .filter(Profile.user_id == user_id, Profile.is_active.is_(True))
        .first()
    )
    if profile is not None:
        return profile

    user = db.query(User).filter(User.id == user_id).first()
    profile = Profile(
        user_id=user_id,
        full_name=user.full_name if user else "New Candidate",
        headline="",
        profession="",
        email=user.email if user else "",
        phone="",
        location="",
        work_preference="remote",
        salary_expectation="",
        experience_years=0.0,
        desired_roles=[],
        github_username="",
        portfolio_url="",
        summary="",
        skills=[],
        experience=[],
        education=[],
        certifications=[],
        projects=[],
        preferences={"remote_only": True, "min_compatibility_score": 60},
        links={},
        onboarding_completed=False,
        is_active=True,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def update_profile(
    db: Session, updates: Dict[str, Any], user_id: Optional[int] = None
) -> Profile:
    """Update editable fields on the user's candidate profile."""
    profile = get_active_profile(db, user_id=user_id)
    editable_fields = {
        "full_name",
        "headline",
        "profession",
        "email",
        "phone",
        "location",
        "work_preference",
        "salary_expectation",
        "experience_years",
        "desired_roles",
        "github_username",
        "portfolio_url",
        "summary",
        "skills",
        "experience",
        "education",
        "certifications",
        "projects",
        "preferences",
        "links",
        "onboarding_completed",
    }
    changed = []
    for key, value in updates.items():
        if key in editable_fields and value is not None:
            if key == "github_username":
                value = normalize_github_username(str(value))
            elif key == "links" and isinstance(value, dict):
                value = dict(value)
                if value.get("github"):
                    gh_clean = normalize_github_username(str(value["github"]))
                    value["github"] = f"https://github.com/{gh_clean}" if gh_clean else ""
            setattr(profile, key, value)
            changed.append(key)

    if updates.get("profession") and not updates.get("headline") and not profile.headline:
        profile.headline = updates["profession"]
    if updates.get("headline") and not updates.get("profession") and not profile.profession:
        profile.profession = updates["headline"]

    db.add(profile)
    log_activity(
        db,
        agent_name="ProfileAgent",
        action="update_profile",
        summary=f"Updated profile fields: {', '.join(changed) if changed else 'none'}",
        entity_type="profile",
        entity_id=profile.id,
        details={"updated_fields": changed},
        user_id=profile.user_id,
    )
    db.commit()
    db.refresh(profile)
    return profile


def reset_profile_to_default(db: Session, user_id: Optional[int] = None) -> Profile:
    """Reset the seeded demo user's profile back to sample_profile.json without leaking demo PII to other users."""
    data = _load_default_profile_data()
    default_email = (data.get("email") or "").strip().lower()
    profile = get_active_profile(db, user_id=user_id)
    user = db.query(User).filter(User.id == profile.user_id).first()
    user_email = (user.email if user else profile.email or "").strip().lower()
    if default_email and user_email != default_email:
        raise PermissionError(
            "Resetting to the sample demo profile is restricted to the demo account."
        )
    return update_profile(db, data, user_id=profile.user_id)
