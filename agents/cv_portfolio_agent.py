"""CV & Portfolio Intelligence Agent: per-user CV selection, project recommendations, and KB queries."""

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import Application, CVDocument, Job, Profile
from integrations.ollama_client import OllamaClient
from services.audit_service import log_activity
from services.cv_customization_service import (
    detect_job_category,
    rank_projects_with_category,
)
from services.cv_portfolio_service import (
    check_cv_freshness,
    list_cvs,
    list_github_repositories,
)
from services.profile_service import get_active_profile
from services.safety_service import (
    canonical_skill_key,
    contains_term,
    skill_matches_text,
)

logger = logging.getLogger("careerpilot.agents.cv_portfolio")


def build_discovery_queries(
    db: Session,
    fallback_query: str = "Junior Full-Stack Developer",
    user_id: Optional[int] = None,
) -> List[str]:
    """Derive targeted search queries from the user's Knowledge Base, latest CVs, and GitHub repos."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    repos = list_github_repositories(db, user_id=uid)
    cvs = list_cvs(db, include_archived=False, latest_only=True, user_id=uid)

    queries: List[str] = []
    if fallback_query:
        queries.append(fallback_query)

    for role in (getattr(profile, "desired_roles", None) or [])[:3]:
        if role and role not in queries:
            queries.append(role)

    if getattr(profile, "profession", "") and profile.profession not in queries:
        queries.append(profile.profession)

    for role in (profile.preferences or {}).get("target_roles", [])[:3]:
        if role and role not in queries:
            queries.append(role)

    for cv in cvs:
        if cv.role_focus and cv.role_focus not in queries:
            queries.append(cv.role_focus)

    top_langs = {r.primary_language for r in repos if r.primary_language}
    if "Python" in top_langs and not any("python" in q.lower() for q in queries):
        queries.append("Python Developer")
    if "TypeScript" in top_langs and not any("typescript" in q.lower() for q in queries):
        queries.append("Next.js TypeScript")

    return queries[:5]


def recommend_projects_for_job(
    db: Session,
    job: Job,
    profile: Optional[Profile] = None,
    max_projects: Optional[int] = None,
    user_id: Optional[int] = None,
    role_category: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Rank all verified user projects by job-category weights and alias-aware technology overlap
    without removing genuine projects. Top relevant projects are prioritized first.
    """
    active_profile = profile or get_active_profile(db, user_id=user_id)
    uid = active_profile.user_id
    repos = list_github_repositories(db, user_id=uid)
    category = detect_job_category(
        job.title,
        job.description,
        job.skills_required,
        override_category=role_category,
    )
    job_text = f"{job.title} {job.description} {' '.join(job.skills_required or [])}".lower()
    ordered = rank_projects_with_category(
        projects=list(active_profile.projects or []),
        repos=repos,
        job_text=job_text,
        required_skills=list(job.skills_required or []),
        category=category,
    )
    if max_projects is not None:
        return ordered[:max_projects]
    return ordered


def _score_cv_against_job(
    cv: CVDocument, job: Job, role_category: Optional[str] = None
) -> Dict[str, Any]:
    """Deterministically score a CV's relevance to a job posting with alias-safe matching."""
    job_text = (
        f"{job.title} {job.description} {' '.join(job.skills_required or [])} "
        f"{' '.join(job.requirements or [])}"
    ).lower()
    category = role_category or detect_job_category(
        job.title, job.description, job.skills_required
    )

    cv_skills = cv.skills or []
    matched = [s for s in cv_skills if skill_matches_text(str(s), job_text)]

    role_bonus = 0
    role_lower = (cv.role_focus or "").lower()
    if category == "Django Developer":
        if "django" in role_lower:
            role_bonus += 6
        elif "python" in role_lower:
            role_bonus += 4
    elif category == "Python Developer":
        if "python" in role_lower:
            role_bonus += 5
        elif "django" in role_lower:
            role_bonus += 3
    elif category == "Full-Stack Developer":
        if any(k in role_lower for k in ("full-stack", "fullstack", "full stack", "frontend")):
            role_bonus += 5
    else:
        if "python" in role_lower and any(
            contains_term(job_text, k) for k in ("python", "django", "drf", "fastapi", "ai")
        ):
            role_bonus += 4
        if ("full-stack" in role_lower or "fullstack" in role_lower) and any(
            contains_term(job_text, k)
            for k in ("next.js", "react", "typescript", "supabase", "tailwind", "frontend", "full-stack")
        ):
            role_bonus += 4

    proj_hits = 0
    matched_projects = []
    for proj in cv.projects or []:
        if not isinstance(proj, dict):
            continue
        p_name = proj.get("name", "")
        p_stack = proj.get("tech_stack") or []
        if any(skill_matches_text(str(t), job_text) for t in p_stack):
            proj_hits += 1
            if p_name:
                matched_projects.append(p_name)

    freshness_bonus = 2 if cv.is_latest else -10
    total_score = len(matched) * 3 + role_bonus + proj_hits * 2 + freshness_bonus
    return {
        "cv": cv,
        "score": total_score,
        "matched_skills": matched,
        "matched_projects": matched_projects,
    }


def select_best_cv_for_job(
    db: Session,
    job: Job,
    profile: Optional[Profile] = None,
    preferred_cv_id: Optional[int] = None,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
    role_category: Optional[str] = None,
    use_llm: bool = False,
) -> Dict[str, Any]:
    """
    Compare job requirements against the user's stored CVs and verified Knowledge Base.
    Selects the best CV (unless manually overridden), explains why deterministically
    (optional LLM phrasing via use_llm=True), flags outdated CVs, and identifies missing skills
    strictly without fabricating qualifications.
    """
    active_profile = profile or get_active_profile(db, user_id=user_id)
    uid = active_profile.user_id
    all_cvs = list_cvs(db, include_archived=False, latest_only=False, user_id=uid)
    latest_cvs = [c for c in all_cvs if c.is_latest] or all_cvs

    job_category = detect_job_category(
        job.title,
        job.description,
        job.skills_required,
        override_category=role_category,
    )
    job_skills = list(job.skills_required or [])
    profile_keys = {canonical_skill_key(str(s)) for s in (active_profile.skills or [])}
    missing_skills = [
        req for req in job_skills if canonical_skill_key(str(req)) not in profile_keys
    ]

    recommended_projects = recommend_projects_for_job(
        db,
        job,
        active_profile,
        max_projects=None,
        user_id=uid,
        role_category=job_category,
    )

    if not all_cvs:
        return {
            "job_category": job_category,
            "selected_cv_id": None,
            "selected_cv_title": None,
            "selection_reason": (
                f"No uploaded CVs found in storage; using centralized Knowledge Base profile "
                f"tailored for {job_category}."
            ),
            "outdated_warning": "",
            "missing_skills": missing_skills,
            "recommended_projects": recommended_projects,
            "portfolio_links": _collect_portfolio_links(active_profile, recommended_projects),
        }

    chosen_cv: Optional[CVDocument] = None
    outdated_warning = ""
    if preferred_cv_id is not None:
        chosen_cv = next((c for c in all_cvs if c.id == preferred_cv_id), None)

    ranked = sorted(
        [_score_cv_against_job(cv, job, role_category=job_category) for cv in latest_cvs],
        key=lambda item: (item["score"], item["cv"].is_default),
        reverse=True,
    )
    best_entry = ranked[0]

    if chosen_cv is None:
        chosen_cv = best_entry["cv"]
        matched_skills = best_entry["matched_skills"]
        matched_projs = best_entry["matched_projects"]
    else:
        entry = _score_cv_against_job(chosen_cv, job, role_category=job_category)
        matched_skills = entry["matched_skills"]
        matched_projs = entry["matched_projects"]

    freshness = check_cv_freshness(db, chosen_cv.id, user_id=uid)
    if not freshness.get("is_current", True):
        outdated_warning = freshness.get("warning", "Selected CV may be outdated.")

    default_reason = (
        f"Selected '{chosen_cv.title}' (v{chosen_cv.version_number}, focus: {chosen_cv.role_focus}) "
        f"for {job_category} because it aligns with {len(matched_skills)} required skills "
        f"({', '.join(matched_skills[:6]) or 'core stack'})"
        + (
            f" and highlights relevant projects ({', '.join(matched_projs)})"
            if matched_projs
            else ""
        )
        + "."
    )

    selection_reason = default_reason
    if use_llm:
        llm = OllamaClient()
        if llm.is_configured:
            cv_summaries = [
                {
                    "id": item["cv"].id,
                    "title": item["cv"].title,
                    "role_focus": item["cv"].role_focus,
                    "matched_skills": item["matched_skills"],
                    "matched_projects": item["matched_projects"],
                    "is_latest": item["cv"].is_latest,
                }
                for item in ranked
            ]
            ai_res = llm.chat_json(
                system_prompt=(
                    "Explain concisely why the selected CV best fits this job using ONLY "
                    "the verified skills and projects provided. Return JSON: {\"selection_reason\": string}."
                ),
                user_prompt=json.dumps(
                    {
                        "job_title": job.title,
                        "job_category": job_category,
                        "company": job.company,
                        "job_skills": job_skills,
                        "chosen_cv_id": chosen_cv.id,
                        "candidates": cv_summaries,
                        "missing_skills": missing_skills,
                    }
                ),
                fallback_fn=lambda: {"selection_reason": default_reason},
            )
            selection_reason = ai_res.get("selection_reason") or default_reason

    log_activity(
        db,
        agent_name="CVPortfolioAgent",
        action="select_best_cv",
        summary=(
            f"Selected CV #{chosen_cv.id} ('{chosen_cv.title}') for job #{job.id} "
            f"({job.title}, category: {job_category})."
            + (f" WARNING: {outdated_warning}" if outdated_warning else "")
        ),
        workflow_run_id=workflow_run_id,
        entity_type="job",
        entity_id=job.id,
        details={
            "job_category": job_category,
            "selected_cv_id": chosen_cv.id,
            "missing_skills": missing_skills,
            "outdated_warning": outdated_warning,
        },
        user_id=uid,
    )
    db.commit()

    return {
        "job_category": job_category,
        "selected_cv_id": chosen_cv.id,
        "selected_cv_title": chosen_cv.title,
        "selected_cv_filename": chosen_cv.original_filename,
        "selected_cv_role_focus": chosen_cv.role_focus,
        "selection_reason": selection_reason,
        "outdated_warning": outdated_warning,
        "missing_skills": missing_skills,
        "recommended_projects": recommended_projects,
        "portfolio_links": _collect_portfolio_links(active_profile, recommended_projects),
    }


def _collect_portfolio_links(
    profile: Profile, recommended_projects: List[Dict[str, Any]]
) -> List[str]:
    links: List[str] = []
    if profile.portfolio_url:
        links.append(profile.portfolio_url)
    gh_url = (profile.links or {}).get("github") or (
        f"https://github.com/{profile.github_username}"
        if profile.github_username
        else ""
    )
    if gh_url and gh_url not in links:
        links.append(gh_url)
    for proj in recommended_projects:
        for key in ("live_url", "github_url"):
            u = proj.get(key)
            if u and u not in links:
                links.append(u)
    return links[:6]


def prepare_recruiter_attachment_package(
    db: Session,
    subject: str,
    body: str,
    application: Optional[Application] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    When a recruiter email requests a CV, resume, or portfolio/GitHub projects,
    identify the user's up-to-date CV and portfolio links to attach cleanly.
    """
    uid = user_id if user_id is not None else (application.user_id if application else None)
    profile = get_active_profile(db, user_id=uid)
    uid = profile.user_id
    text = f"{subject} {body}".lower()

    requested: List[str] = []
    if any(k in text for k in ("cv", "resume", "curriculum vitae")):
        requested.append("cv")
    if any(k in text for k in ("portfolio", "website", "work samples", "live demo")):
        requested.append("portfolio")
    if any(k in text for k in ("github", "repo", "code samples", "projects")):
        requested.append("github")

    cvs = list_cvs(db, include_archived=False, latest_only=True, user_id=uid)
    selected_cv: Optional[CVDocument] = None
    outdated_warning = ""

    if application and application.selected_cv_id:
        fresh = check_cv_freshness(db, application.selected_cv_id, user_id=uid)
        if fresh.get("is_current"):
            selected_cv = next(
                (c for c in cvs if c.id == application.selected_cv_id), None
            )
        else:
            outdated_warning = fresh.get("warning", "")

    if selected_cv is None and cvs:
        if any(k in text for k in ("python", "django", "drf", "ai", "voice", "backend")):
            selected_cv = next(
                (c for c in cvs if "python" in c.role_focus.lower()), cvs[0]
            )
        else:
            selected_cv = next(
                (c for c in cvs if "full-stack" in c.role_focus.lower() or c.is_default),
                cvs[0],
            )

    portfolio_links: List[str] = []
    if profile.portfolio_url:
        portfolio_links.append(profile.portfolio_url)
    if profile.github_username:
        portfolio_links.append(f"https://github.com/{profile.github_username}")
    for proj in (profile.projects or [])[:3]:
        if proj.get("live_url") and proj["live_url"] not in portfolio_links:
            portfolio_links.append(proj["live_url"])

    return {
        "requested_documents": requested,
        "attached_cv_id": selected_cv.id if selected_cv else None,
        "attached_cv_title": selected_cv.title if selected_cv else None,
        "attached_cv_filename": selected_cv.original_filename if selected_cv else None,
        "outdated_warning": outdated_warning,
        "attached_portfolio_links": portfolio_links,
    }
