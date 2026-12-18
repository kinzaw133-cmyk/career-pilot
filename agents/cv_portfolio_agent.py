"""CV & Portfolio Intelligence Agent: per-user CV selection, project recommendations, and KB queries."""

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import Application, CVDocument, Job, Profile
from integrations.ollama_client import OllamaClient
from services.audit_service import log_activity
from services.cv_portfolio_service import (
    check_cv_freshness,
    list_cvs,
    list_github_repositories,
)
from services.profile_service import get_active_profile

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
) -> List[Dict[str, Any]]:
    """
    Rank all verified user projects by relevance to the job without removing genuine projects.
    Top relevant projects are prioritized first and marked `is_priority=True`.
    """
    active_profile = profile or get_active_profile(db, user_id=user_id)
    uid = active_profile.user_id
    repos = list_github_repositories(db, user_id=uid)
    repo_by_name = {r.repo_name.lower(): r for r in repos}

    job_text = f"{job.title} {job.description} {' '.join(job.skills_required or [])}".lower()
    candidates: List[tuple[int, Dict[str, Any]]] = []

    for proj in active_profile.projects or []:
        name = proj.get("name", "")
        stack = proj.get("tech_stack") or []
        desc = (proj.get("description") or "").lower()
        matched_stack = [tech for tech in stack if tech.lower() in job_text]
        score = len(matched_stack) * 2
        if any(k in job_text for k in ("ai", "chatbot", "voice", "llm", "openai")) and (
            "ai" in f"{name} {desc}".lower()
        ):
            score += 3
        if any(k in job_text for k in ("next", "react", "frontend", "supabase", "full-stack", "fullstack")) and (
            any(t.lower() in ("next.js", "react", "react.js", "react 19", "next.js 15", "supabase") for t in stack)
        ):
            score += 2
        if any(k in job_text for k in ("python", "django", "drf", "backend", "fastapi")) and (
            any(t.lower() in ("python", "django", "fastapi", "django rest framework (drf)") for t in stack)
        ):
            score += 2

        matched_repo = repo_by_name.get(name.lower()) or repo_by_name.get(
            name.lower().replace(" ", "-")
        )
        enriched = {
            "name": name,
            "role": proj.get("role", "Developer"),
            "tech_stack": stack,
            "matched_stack": matched_stack,
            "description": proj.get("description", ""),
            "github_url": (matched_repo.html_url if matched_repo else proj.get("url", "")),
            "live_url": proj.get("live_url") or (matched_repo.homepage_url if matched_repo else ""),
            "relevance_score": score,
        }
        candidates.append((score, enriched))

    candidates.sort(key=lambda item: item[0], reverse=True)
    ordered = [item[1] for item in candidates]
    for idx, item in enumerate(ordered):
        item["is_priority"] = idx < 3 or item["relevance_score"] > 0
    if max_projects is not None:
        return ordered[:max_projects]
    return ordered


def _score_cv_against_job(cv: CVDocument, job: Job) -> Dict[str, Any]:
    """Deterministically score a CV's relevance to a job posting."""
    job_text = (
        f"{job.title} {job.description} {' '.join(job.skills_required or [])} "
        f"{' '.join(job.requirements or [])}"
    ).lower()

    cv_skills = cv.skills or []
    matched = [s for s in cv_skills if s.lower() in job_text]

    role_bonus = 0
    role_lower = (cv.role_focus or "").lower()
    if "python" in role_lower and any(k in job_text for k in ("python", "django", "drf", "fastapi", "ai")):
        role_bonus += 4
    if ("full-stack" in role_lower or "fullstack" in role_lower) and any(
        k in job_text for k in ("next.js", "react", "typescript", "supabase", "tailwind", "frontend", "full-stack")
    ):
        role_bonus += 4

    proj_hits = 0
    matched_projects = []
    for proj in cv.projects or []:
        p_name = proj.get("name", "")
        p_stack = proj.get("tech_stack") or []
        if any(t.lower() in job_text for t in p_stack):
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
) -> Dict[str, Any]:
    """
    Compare job requirements against the user's stored CVs and verified Knowledge Base.
    Selects the best CV (unless manually overridden), explains why, flags outdated CVs,
    and identifies missing skills strictly without fabricating qualifications.
    """
    active_profile = profile or get_active_profile(db, user_id=user_id)
    uid = active_profile.user_id
    all_cvs = list_cvs(db, include_archived=False, latest_only=False, user_id=uid)
    latest_cvs = [c for c in all_cvs if c.is_latest] or all_cvs

    job_skills = list(job.skills_required or [])
    profile_skills_lower = {s.lower() for s in (active_profile.skills or [])}
    missing_skills = [
        req for req in job_skills if req.lower() not in profile_skills_lower
    ]

    recommended_projects = recommend_projects_for_job(
        db, job, active_profile, max_projects=None, user_id=uid
    )

    if not all_cvs:
        return {
            "selected_cv_id": None,
            "selected_cv_title": None,
            "selection_reason": "No uploaded CVs found in storage; using centralized Knowledge Base profile.",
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
        [_score_cv_against_job(cv, job) for cv in latest_cvs],
        key=lambda item: (item["score"], item["cv"].is_default),
        reverse=True,
    )
    best_entry = ranked[0]

    if chosen_cv is None:
        chosen_cv = best_entry["cv"]
        matched_skills = best_entry["matched_skills"]
        matched_projs = best_entry["matched_projects"]
    else:
        entry = _score_cv_against_job(chosen_cv, job)
        matched_skills = entry["matched_skills"]
        matched_projs = entry["matched_projects"]

    freshness = check_cv_freshness(db, chosen_cv.id, user_id=uid)
    if not freshness.get("is_current", True):
        outdated_warning = freshness.get("warning", "Selected CV may be outdated.")

    default_reason = (
        f"Selected '{chosen_cv.title}' (v{chosen_cv.version_number}, focus: {chosen_cv.role_focus}) "
        f"because it aligns with {len(matched_skills)} required skills "
        f"({', '.join(matched_skills[:6]) or 'core stack'})"
        + (
            f" and highlights relevant projects ({', '.join(matched_projs)})"
            if matched_projs
            else ""
        )
        + "."
    )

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
    else:
        selection_reason = default_reason

    log_activity(
        db,
        agent_name="CVPortfolioAgent",
        action="select_best_cv",
        summary=(
            f"Selected CV #{chosen_cv.id} ('{chosen_cv.title}') for job #{job.id} ({job.title})."
            + (f" WARNING: {outdated_warning}" if outdated_warning else "")
        ),
        workflow_run_id=workflow_run_id,
        entity_type="job",
        entity_id=job.id,
        details={
            "selected_cv_id": chosen_cv.id,
            "missing_skills": missing_skills,
            "outdated_warning": outdated_warning,
        },
        user_id=uid,
    )
    db.commit()

    return {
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
