"""Service layer for per-user CV versioning, original file preservation, and GitHub/Portfolio knowledge."""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import CVDocument, GitHubRepository
from integrations.document_parser import (
    extract_text_and_links_from_bytes,
    parse_cv_structured,
    save_original_cv_file,
)
from integrations.github_client import GitHubClient
from database.models import CVDocument, GitHubRepository, Profile
from services.audit_service import log_activity
from services.profile_service import get_active_profile, update_profile


def _slugify_group(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "general").lower()).strip("-")
    return slug or "general"


def upload_and_parse_cv(
    db: Session,
    original_filename: str,
    file_bytes: bytes,
    title: Optional[str] = None,
    role_focus: str = "Full-Stack Developer",
    version_group: Optional[str] = None,
    replace_cv_id: Optional[int] = None,
    is_default: bool = False,
    notes: str = "",
    user_id: Optional[int] = None,
) -> CVDocument:
    """
    Upload a PDF/DOCX/TXT CV, preserve original bytes safely in per-user storage,
    extract structured sections, and manage version lineage cleanly.
    """
    settings = get_settings()
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id

    user_storage_dir = str(Path(settings.cv_storage_dir) / f"user_{uid}")
    stored_meta = save_original_cv_file(
        user_storage_dir, original_filename, file_bytes
    )
    extracted_text, embedded_links = extract_text_and_links_from_bytes(
        file_bytes, stored_meta["file_format"]
    )
    parsed = parse_cv_structured(
        extracted_text, role_focus=role_focus, embedded_urls=embedded_links
    )

    target_group = _slugify_group(version_group or role_focus)
    next_version = 1

    previous_versions: List[CVDocument] = []
    if replace_cv_id is not None:
        target_old = (
            db.query(CVDocument)
            .filter(CVDocument.id == replace_cv_id, CVDocument.user_id == uid)
            .first()
        )
        if target_old is not None:
            target_group = target_old.version_group
            role_focus = role_focus or target_old.role_focus
            previous_versions = (
                db.query(CVDocument)
                .filter(
                    CVDocument.user_id == uid,
                    CVDocument.profile_id == profile.id,
                    CVDocument.version_group == target_group,
                )
                .all()
            )
    else:
        previous_versions = (
            db.query(CVDocument)
            .filter(
                CVDocument.user_id == uid,
                CVDocument.profile_id == profile.id,
                CVDocument.version_group == target_group,
            )
            .all()
        )

    if previous_versions:
        next_version = max(v.version_number for v in previous_versions) + 1

    if is_default:
        db.query(CVDocument).filter(
            CVDocument.user_id == uid,
            CVDocument.profile_id == profile.id,
        ).update({"is_default": False})

    new_cv = CVDocument(
        user_id=uid,
        profile_id=profile.id,
        version_group=target_group,
        version_number=next_version,
        title=title or f"{profile.full_name} — {role_focus} CV (v{next_version})",
        role_focus=role_focus,
        original_filename=original_filename,
        stored_path=stored_meta["stored_path"],
        file_format=stored_meta["file_format"],
        file_size_bytes=stored_meta["file_size_bytes"],
        file_hash=stored_meta["file_hash"],
        extracted_text=extracted_text,
        parsed_sections={
            "contact_info": parsed.get("contact_info", {}),
            "summary": parsed.get("summary", ""),
            "skills": parsed.get("skills", []),
            "education": parsed.get("education", []),
            "certifications": parsed.get("certifications", []),
            "experience": parsed.get("experience", []),
            "projects": parsed.get("projects", []),
        },
        skills=parsed.get("skills", []),
        projects=parsed.get("projects", []),
        is_latest=True,
        is_default=is_default,
        is_archived=False,
        notes=notes,
    )
    db.add(new_cv)
    db.flush()

    for old_cv in previous_versions:
        if old_cv.id != new_cv.id:
            old_cv.is_latest = False
            if old_cv.replaced_by_id is None:
                old_cv.replaced_by_id = new_cv.id
            if is_default:
                old_cv.is_default = False

    log_activity(
        db,
        agent_name="CVPortfolioAgent",
        action="upload_cv",
        summary=(
            f"Uploaded CV '{new_cv.title}' (v{new_cv.version_number}, "
            f"{len(new_cv.skills)} skills extracted). Original file preserved."
        ),
        entity_type="cv_document",
        entity_id=new_cv.id,
        details={
            "version_group": target_group,
            "version_number": next_version,
            "replaced_cv_id": replace_cv_id,
            "file_hash": new_cv.file_hash,
        },
        user_id=uid,
    )
    db.commit()
    db.refresh(new_cv)
    return new_cv


def update_cv_metadata(
    db: Session,
    cv_id: int,
    title: Optional[str] = None,
    role_focus: Optional[str] = None,
    is_default: Optional[bool] = None,
    is_archived: Optional[bool] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Optional[CVDocument]:
    """Update CV organization metadata without altering the preserved original file."""
    q = db.query(CVDocument).filter(CVDocument.id == cv_id)
    if user_id is not None:
        q = q.filter(CVDocument.user_id == user_id)
    cv = q.first()
    if cv is None:
        return None

    if is_default:
        db.query(CVDocument).filter(
            CVDocument.user_id == cv.user_id,
            CVDocument.profile_id == cv.profile_id,
        ).update({"is_default": False})
        cv.is_default = True
    elif is_default is False:
        cv.is_default = False

    if title is not None:
        cv.title = title
    if role_focus is not None:
        cv.role_focus = role_focus
    if is_archived is not None:
        cv.is_archived = is_archived
    if notes is not None:
        cv.notes = notes

    log_activity(
        db,
        agent_name="CVPortfolioAgent",
        action="update_cv_metadata",
        summary=f"Updated CV #{cv.id} ({cv.title}).",
        entity_type="cv_document",
        entity_id=cv.id,
        user_id=cv.user_id,
    )
    db.commit()
    db.refresh(cv)
    return cv


def list_cvs(
    db: Session,
    include_archived: bool = False,
    latest_only: bool = False,
    user_id: Optional[int] = None,
) -> List[CVDocument]:
    """List user's CV documents ordered by latest version and upload time."""
    profile = get_active_profile(db, user_id=user_id)
    query = db.query(CVDocument).filter(
        CVDocument.user_id == profile.user_id,
        CVDocument.profile_id == profile.id,
    )
    if not include_archived:
        query = query.filter(CVDocument.is_archived.is_(False))
    if latest_only:
        query = query.filter(CVDocument.is_latest.is_(True))
    return query.order_by(
        CVDocument.is_latest.desc(),
        CVDocument.is_default.desc(),
        CVDocument.version_number.desc(),
        CVDocument.id.desc(),
    ).all()


def get_cv_detail(
    db: Session, cv_id: int, user_id: Optional[int] = None
) -> Optional[CVDocument]:
    """Fetch a single CVDocument by ID, scoped to user_id when provided."""
    q = db.query(CVDocument).filter(CVDocument.id == cv_id)
    if user_id is not None:
        q = q.filter(CVDocument.user_id == user_id)
    return q.first()


def check_cv_freshness(
    db: Session, cv_id: int, user_id: Optional[int] = None
) -> Dict[str, Any]:
    """Verify whether a CV is current (not superseded or archived)."""
    cv = get_cv_detail(db, cv_id, user_id=user_id)
    if cv is None:
        return {"exists": False, "is_current": False, "warning": f"CV #{cv_id} not found."}

    if cv.is_archived:
        return {
            "exists": True,
            "is_current": False,
            "warning": f"CV '{cv.title}' (v{cv.version_number}) is archived.",
        }

    if not cv.is_latest:
        newer = (
            db.query(CVDocument)
            .filter(
                CVDocument.user_id == cv.user_id,
                CVDocument.profile_id == cv.profile_id,
                CVDocument.version_group == cv.version_group,
                CVDocument.is_latest.is_(True),
            )
            .first()
        )
        newer_label = (
            f" Newer version available: '{newer.title}' (v{newer.version_number}, ID #{newer.id})."
            if newer
            else ""
        )
        return {
            "exists": True,
            "is_current": False,
            "warning": f"CV '{cv.title}' (v{cv.version_number}) is outdated.{newer_label}",
            "newer_cv_id": newer.id if newer else None,
        }

    return {"exists": True, "is_current": True, "warning": ""}


def get_extracted_profile_preview(
    db: Session, cv_id: int, user_id: Optional[int] = None
) -> Optional[Dict[str, Any]]:
    """Return structured contact, education, certs, skills, experience & projects extracted from cv_id."""
    cv = get_cv_detail(db, cv_id, user_id=user_id)
    if cv is None:
        return None
    ps = cv.parsed_sections or {}
    contact = ps.get("contact_info") or {}
    if not contact and cv.extracted_text:
        re_parsed = parse_cv_structured(cv.extracted_text, role_focus=cv.role_focus)
        contact = re_parsed.get("contact_info", {})
    return {
        "cv_id": cv.id,
        "title": cv.title,
        "original_filename": cv.original_filename,
        "full_name": contact.get("full_name", ""),
        "headline": contact.get("headline", "") or cv.role_focus,
        "profession": contact.get("profession", "") or cv.role_focus,
        "email": contact.get("email", ""),
        "phone": contact.get("phone", ""),
        "location": contact.get("location", ""),
        "github_username": contact.get("github_username", ""),
        "portfolio_url": contact.get("portfolio_url", ""),
        "links": contact.get("links", {}),
        "summary": ps.get("summary", ""),
        "skills": list(cv.skills or ps.get("skills", []) or []),
        "education": list(ps.get("education", []) or []),
        "certifications": list(ps.get("certifications", []) or []),
        "experience": list(ps.get("experience", []) or []),
        "projects": list(cv.projects or ps.get("projects", []) or []),
    }


def _merge_unique_dicts(
    existing: List[Dict[str, Any]],
    incoming: List[Dict[str, Any]],
    key_field: str,
) -> List[Dict[str, Any]]:
    merged = list(existing or [])
    seen = {
        str(item.get(key_field, "")).strip().lower()
        for item in merged
        if isinstance(item, dict) and item.get(key_field)
    }
    for item in incoming or []:
        if not isinstance(item, dict):
            continue
        k = str(item.get(key_field, "")).strip().lower()
        if not k or k not in seen:
            merged.append(item)
            if k:
                seen.add(k)
    return merged


def apply_cv_to_profile(
    db: Session,
    cv_id: int,
    reviewed_data: Optional[Dict[str, Any]] = None,
    replace_lists: bool = False,
    user_id: Optional[int] = None,
) -> Optional[Profile]:
    """
    Save user-reviewed & confirmed CV extraction into the reusable Profile.
    Preserves the original uploaded CV unchanged and marks onboarding completed.
    """
    preview = get_extracted_profile_preview(db, cv_id, user_id=user_id)
    if preview is None:
        return None
    cv = get_cv_detail(db, cv_id, user_id=user_id)
    assert cv is not None
    profile = get_active_profile(db, user_id=cv.user_id)

    data = dict(preview)
    for k, v in (reviewed_data or {}).items():
        if v is not None:
            data[k] = v

    updates: Dict[str, Any] = {"onboarding_completed": True}
    for scalar in (
        "full_name",
        "headline",
        "profession",
        "email",
        "phone",
        "location",
        "github_username",
        "portfolio_url",
        "summary",
    ):
        val = (data.get(scalar) or "").strip() if isinstance(data.get(scalar), str) else data.get(scalar)
        if val:
            updates[scalar] = val

    merged_links = dict(profile.links or {})
    for lk_key, lk_val in (data.get("links") or {}).items():
        if lk_val:
            merged_links[lk_key] = lk_val
    if merged_links:
        updates["links"] = merged_links

    raw_skills = [str(s).strip() for s in (data.get("skills") or []) if str(s).strip()]
    if replace_lists or (reviewed_data and "skills" in reviewed_data):
        updates["skills"] = raw_skills
    elif raw_skills:
        existing_lower = {s.lower() for s in (profile.skills or [])}
        updates["skills"] = list(profile.skills or []) + [
            s for s in raw_skills if s.lower() not in existing_lower
        ]

    for field_name, key_field in (
        ("education", "degree"),
        ("certifications", "name"),
        ("experience", "title"),
        ("projects", "name"),
    ):
        inc_items = [
            x if isinstance(x, dict) else {key_field: str(x)}
            for x in (data.get(field_name) or [])
        ]
        if replace_lists or (reviewed_data and field_name in reviewed_data):
            updates[field_name] = inc_items
        elif inc_items:
            updates[field_name] = _merge_unique_dicts(
                list(getattr(profile, field_name) or []), inc_items, key_field
            )

    updated_profile = update_profile(db, updates, user_id=profile.user_id)
    log_activity(
        db,
        agent_name="CVPortfolioAgent",
        action="apply_cv_to_profile",
        summary=f"Saved verified profile data from CV #{cv.id} ('{cv.title}') without altering original file.",
        entity_type="profile",
        entity_id=updated_profile.id,
        details={"cv_id": cv.id, "replace_lists": replace_lists},
        user_id=profile.user_id,
    )
    db.commit()
    db.refresh(updated_profile)
    return updated_profile


def sync_github_repositories(
    db: Session, username: Optional[str] = None, user_id: Optional[int] = None
) -> Dict[str, Any]:
    """Retrieve public repositories from GitHub API and cache them per user."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    target_user = (username or profile.github_username or "").strip()
    if not target_user and uid == 1 and not get_settings().is_production:
        target_user = get_settings().github_username
    if not target_user:
        return {
            "synced_from_github": False,
            "username": "",
            "cached_count": 0,
            "error": "No GitHub username configured on profile.",
        }

    client = GitHubClient(username=target_user)
    fetch_res = client.fetch_public_repositories(username=target_user)

    if not fetch_res.get("ok"):
        existing_count = (
            db.query(GitHubRepository)
            .filter(
                GitHubRepository.user_id == uid,
                GitHubRepository.profile_id == profile.id,
            )
            .count()
        )
        log_activity(
            db,
            agent_name="CVPortfolioAgent",
            action="sync_github_repositories",
            status="warning",
            summary=f"GitHub API sync unavailable ({fetch_res.get('error')}); using {existing_count} cached repos.",
            user_id=uid,
        )
        db.commit()
        return {
            "synced_from_github": False,
            "username": target_user,
            "cached_count": existing_count,
            "error": fetch_res.get("error"),
        }

    upserted = 0
    for repo_data in fetch_res["repositories"]:
        existing = (
            db.query(GitHubRepository)
            .filter(
                GitHubRepository.user_id == uid,
                GitHubRepository.full_name == repo_data["full_name"],
            )
            .first()
        )
        if existing is None:
            db.add(
                GitHubRepository(user_id=uid, profile_id=profile.id, **repo_data)
            )
        else:
            for key, val in repo_data.items():
                setattr(existing, key, val)
        upserted += 1

    if target_user and profile.github_username != target_user:
        profile.github_username = target_user

    log_activity(
        db,
        agent_name="CVPortfolioAgent",
        action="sync_github_repositories",
        summary=f"Synced {upserted} public GitHub repositories for '{target_user}'.",
        entity_type="profile",
        entity_id=profile.id,
        user_id=uid,
    )
    db.commit()
    return {
        "synced_from_github": True,
        "username": target_user,
        "upserted_count": upserted,
    }


def list_github_repositories(
    db: Session, user_id: Optional[int] = None
) -> List[GitHubRepository]:
    """List cached GitHub repositories for the active user's profile."""
    profile = get_active_profile(db, user_id=user_id)
    return (
        db.query(GitHubRepository)
        .filter(
            GitHubRepository.user_id == profile.user_id,
            GitHubRepository.profile_id == profile.id,
        )
        .order_by(GitHubRepository.stars_count.desc(), GitHubRepository.id.asc())
        .all()
    )
