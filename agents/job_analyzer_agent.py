"""Job Analyzer Agent: explainable match scoring, requirements extraction, and zero-fabrication suggestions."""

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.base import format_profile_for_prompt, get_llm_client
from agents.cv_portfolio_agent import select_best_cv_for_job
from database.models import Job, JobAnalysis, Profile
from integrations.document_parser import extract_skills_from_cv_text
from services.audit_service import log_activity
from services.cv_customization_service import (
    detect_job_category,
    filter_grounded_suggestions,
)
from services.job_service import save_job_analysis
from services.profile_service import get_active_profile, resolve_user_id
from services.safety_service import (
    canonical_skill_key,
    skill_matches_text,
    verify_grounded_content,
)

logger = logging.getLogger("careerpilot.agents.job_analyzer")


def extract_job_requirements(job: Job) -> Dict[str, Any]:
    """Extract structured job requirements, responsibilities, qualifications, and skills."""
    required_skills = list(job.skills_required or [])
    if not required_skills and (job.description or job.title):
        required_skills = extract_skills_from_cv_text(f"{job.title}\n{job.description}")

    responsibilities: List[str] = []
    qualifications: List[str] = []
    for req in list(job.requirements or []):
        req_str = str(req).strip()
        if not req_str:
            continue
        low = req_str.lower()
        if any(
            q in low
            for q in ("degree", "bachelor", "bsc", "year", "experience", "proficient", "familiar", "strong", "must have")
        ):
            qualifications.append(req_str)
        else:
            responsibilities.append(req_str)

    if not responsibilities and not qualifications and job.description:
        for line in job.description.splitlines():
            clean = line.strip(" •-*▪\t")
            if 12 <= len(clean) <= 220:
                responsibilities.append(clean)
            if len(responsibilities) >= 5:
                break

    return {
        "required_skills": required_skills,
        "responsibilities": responsibilities[:6],
        "qualifications": qualifications[:6],
        "experience_level": job.experience_level or "not specified",
    }


def _heuristic_analyze(
    job: Job,
    profile: Profile,
    cv_selection: Dict[str, Any],
    role_category: Optional[str] = None,
) -> Dict[str, Any]:
    """Deterministic, explainable compatibility scoring grounded strictly in user's profile."""
    profile_keys = {canonical_skill_key(str(s)) for s in (profile.skills or [])}
    job_reqs = extract_job_requirements(job)
    job_category = cv_selection.get("job_category") or detect_job_category(
        job.title,
        job.description,
        job_reqs["required_skills"],
        override_category=role_category,
    )
    job_reqs["job_category"] = job_category
    job_skills = job_reqs["required_skills"]
    job_text = f"{job.title} {job.description} {' '.join(job.requirements or [])}".lower()

    matching_skills: List[str] = []
    missing_skills: List[str] = []

    if job_skills:
        seen_req: set[str] = set()
        for req in job_skills:
            req_key = canonical_skill_key(str(req))
            if req_key in seen_req:
                continue
            seen_req.add(req_key)
            if req_key in profile_keys:
                matching_skills.append(req)
            else:
                missing_skills.append(req)
    else:
        for skill in profile.skills or []:
            if skill_matches_text(str(skill), job_text):
                matching_skills.append(skill)

    total_req = max(len(job_skills), len(matching_skills) + 2, 1)
    skill_ratio = len(matching_skills) / total_req
    base_points = 35.0
    skill_points = round(skill_ratio * 45.0, 1)
    score = base_points + skill_points

    exp_years = float(getattr(profile, "experience_years", 0.0) or 0.0)
    level = (job.experience_level or "").lower()
    level_adjustment = 0.0
    if any(k in level or k in job_text for k in ("junior", "entry", "graduate", "associate", "intern")):
        if exp_years <= 3.0:
            level_adjustment = 12.0
    elif any(k in level or k in job_text for k in ("senior", "staff", "principal", "8+ years", "5+ years")):
        if exp_years < 4.0:
            level_adjustment = -28.0
    score += level_adjustment

    role_points = 0.0
    desired_terms = [r.lower() for r in (getattr(profile, "desired_roles", None) or []) if r]
    if getattr(profile, "profession", ""):
        desired_terms.append(profile.profession.lower())
    if any(term in job.title.lower() for term in desired_terms if len(term) >= 4):
        role_points = 5.0
    score += role_points

    prefs = profile.preferences or {}
    work_pref = (getattr(profile, "work_preference", "") or "").lower()
    wants_remote = work_pref == "remote" or bool(prefs.get("remote_only"))
    wants_onsite = work_pref == "onsite"
    work_mode_adjustment = 0.0
    if wants_remote and job.remote_type == "remote":
        work_mode_adjustment = 8.0
    elif wants_remote and job.remote_type == "onsite":
        work_mode_adjustment = -12.0
    elif wants_onsite and job.remote_type == "onsite":
        work_mode_adjustment = 6.0
    score += work_mode_adjustment

    score = round(max(5.0, min(98.0, score)), 1)

    if score >= 80:
        recommendation = "strong_match"
    elif score >= 65:
        recommendation = "good_match"
    elif score >= 45:
        recommendation = "partial_match"
    else:
        recommendation = "low_match"

    ranked_projects = cv_selection.get("recommended_projects", [])
    relevant_projects = [
        p["name"]
        for p in ranked_projects
        if p.get("name") and (p.get("relevance_score", 0) > 0 or p.get("is_priority"))
    ] or [p["name"] for p in ranked_projects[:3] if p.get("name")]

    strengths = [
        f"Verified skills matched ({len(matching_skills)}): {', '.join(matching_skills[:6]) or 'Core fundamentals'}",
    ]
    if relevant_projects:
        strengths.append(
            f"Prioritized relevant projects: {', '.join(relevant_projects[:4])}"
        )
    if any(
        "leader" in (exp.get("title", "") + " " + " ".join(exp.get("highlights", []))).lower()
        for exp in (profile.experience or [])
    ):
        strengths.append("Demonstrated team leadership experience.")

    gaps = (
        [f"Missing or unconfirmed requirements: {', '.join(missing_skills)}"]
        if missing_skills
        else []
    )
    if exp_years < 4.0 and ("senior" in level or "8+ years" in job_text):
        gaps.append("Seniority requirement exceeds current profile experience level.")

    # Honest, zero-fabrication CV improvement suggestions
    improvement_suggestions: List[str] = []
    if relevant_projects:
        improvement_suggestions.append(
            f"Place {', '.join(relevant_projects[:2])} at the top of your Projects section "
            f"to emphasize matching experience ({', '.join(matching_skills[:4]) or 'core stack'})."
        )
    if matching_skills:
        improvement_suggestions.append(
            f"Feature your verified skills ({', '.join(matching_skills[:6])}) in the top Technical Skills line."
        )
    if profile.portfolio_url or profile.github_username:
        improvement_suggestions.append(
            "Include direct GitHub repository and live demo URLs from your saved profile for quick recruiter verification."
        )
    if missing_skills:
        improvement_suggestions.append(
            f"Unconfirmed gaps ({', '.join(missing_skills[:4])}): do NOT add these to your CV yet; consider building a real project with them to gain verified experience."
        )
    if not improvement_suggestions:
        improvement_suggestions.append(
            "Keep personal contact details, education, and verified project bullets concise and tailored to the role."
        )

    score_breakdown = {
        "job_category": job_category,
        "base_points": base_points,
        "skill_points": skill_points,
        "skill_match_pct": round(skill_ratio * 100, 1),
        "level_adjustment": level_adjustment,
        "role_alignment_points": role_points,
        "work_mode_adjustment": work_mode_adjustment,
        "matched_skill_count": len(matching_skills),
        "total_required_skills": len(job_skills),
        "final_score": score,
    }

    reasoning = (
        f"Score {score}/100 ({recommendation}): {len(matching_skills)}/{len(job_skills) or len(matching_skills)} "
        f"required skills verified (+{skill_points} pts), level fit ({level_adjustment:+.0f} pts), "
        f"work-mode fit ({work_mode_adjustment:+.0f} pts). {cv_selection.get('selection_reason', '')}"
    ).strip()

    return {
        "compatibility_score": score,
        "recommendation": recommendation,
        "matching_skills": matching_skills,
        "missing_skills": missing_skills,
        "relevant_projects": relevant_projects,
        "strengths": strengths,
        "gaps": gaps,
        "job_requirements": job_reqs,
        "score_breakdown": score_breakdown,
        "improvement_suggestions": improvement_suggestions,
        "reasoning": reasoning,
        "model_used": "heuristic_offline",
    }


def analyze_single_job(
    db: Session,
    job_id: int,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
    role_category: Optional[str] = None,
    use_llm: bool = True,
) -> JobAnalysis:
    """
    Analyze a single job against the owning user's Knowledge Base and select best CV.
    Deterministic score, recommendation, matching/missing skills, and project order remain
    authoritative so small local models (qwen2.5:1.5b) cannot distort or fabricate results.
    """
    q = db.query(Job).filter(Job.id == job_id)
    if user_id is not None:
        q = q.filter(Job.user_id == user_id)
    job = q.first()
    if job is None:
        raise ValueError(f"Job #{job_id} not found.")
    uid = user_id if user_id is not None else job.user_id
    profile = get_active_profile(db, user_id=uid)

    cv_selection = select_best_cv_for_job(
        db,
        job,
        profile,
        workflow_run_id=workflow_run_id,
        user_id=uid,
        role_category=role_category,
        use_llm=False,
    )
    base = _heuristic_analyze(job, profile, cv_selection, role_category=role_category)
    fallback = lambda: base

    llm = get_llm_client()
    if use_llm and llm.is_configured:
        system_prompt = (
            "You are a factual technical career analyst. Explain the deterministic job match "
            "strictly from the verified profile facts provided. NEVER invent skills or work history, "
            "and NEVER suggest adding unconfirmed skills to the CV. Return JSON with keys: "
            "strengths (list), gaps (list), improvement_suggestions (list of truthful tips), reasoning (string)."
        )
        compact_profile = {
            "profession": getattr(profile, "profession", "") or profile.headline,
            "experience_years": float(getattr(profile, "experience_years", 0.0) or 0.0),
            "skills": list(profile.skills or [])[:30],
            "projects": [p.get("name", "") for p in (profile.projects or [])[:8] if p.get("name")],
        }
        user_prompt = json.dumps(
            {
                "job_title": job.title,
                "job_category": base["job_requirements"].get("job_category"),
                "company": job.company,
                "score": base["compatibility_score"],
                "matching_skills": base["matching_skills"],
                "missing_skills": base["missing_skills"],
                "relevant_projects": base["relevant_projects"][:5],
                "candidate": compact_profile,
                "description_excerpt": (job.description or "")[:1200],
            },
            ensure_ascii=False,
        )
        ai_data = llm.chat_json(system_prompt, user_prompt, fallback)

        raw_reasoning = str(ai_data.get("reasoning") or "").strip()
        if raw_reasoning and verify_grounded_content(
            raw_reasoning, profile, missing_skills=base["missing_skills"]
        )["grounded"]:
            reasoning = raw_reasoning
        else:
            reasoning = base["reasoning"]

        safe_tips = filter_grounded_suggestions(
            ai_data.get("improvement_suggestions"), base["missing_skills"]
        )
        safe_strengths = [
            str(s).strip()
            for s in (ai_data.get("strengths") or [])
            if str(s).strip()
            and verify_grounded_content(str(s), profile, missing_skills=base["missing_skills"])["grounded"]
        ]
        safe_gaps = [str(g).strip() for g in (ai_data.get("gaps") or []) if str(g).strip()]

        # Keep deterministic scoring, recommendation, skills, and projects authoritative.
        analysis_payload = {
            "recommended_cv_id": cv_selection.get("selected_cv_id"),
            "cv_selection_reason": cv_selection.get("selection_reason", ""),
            "outdated_cv_warning": cv_selection.get("outdated_warning", ""),
            "compatibility_score": base["compatibility_score"],
            "recommendation": base["recommendation"],
            "matching_skills": base["matching_skills"],
            "missing_skills": base["missing_skills"],
            "relevant_projects": base["relevant_projects"],
            "strengths": safe_strengths or base["strengths"],
            "gaps": safe_gaps or base["gaps"],
            "job_requirements": base["job_requirements"],
            "score_breakdown": base["score_breakdown"],
            "improvement_suggestions": safe_tips or base["improvement_suggestions"],
            "reasoning": reasoning,
            "model_used": ai_data.get("_model_used", llm.model),
        }
    else:
        analysis_payload = dict(base)
        analysis_payload["recommended_cv_id"] = cv_selection.get("selected_cv_id")
        analysis_payload["cv_selection_reason"] = cv_selection.get(
            "selection_reason", ""
        )
        analysis_payload["outdated_cv_warning"] = cv_selection.get(
            "outdated_warning", ""
        )

    saved = save_job_analysis(db, job.id, profile.id, analysis_payload, user_id=uid)
    log_activity(
        db,
        agent_name="JobAnalyzerAgent",
        action="analyze_job",
        summary=(
            f"Analyzed '{job.title}' at {job.company}: {float(saved.compatibility_score)}/100 "
            f"({saved.recommendation}, CV #{saved.recommended_cv_id or 'none'})."
        ),
        workflow_run_id=workflow_run_id,
        entity_type="job",
        entity_id=job.id,
        details={
            "score": float(saved.compatibility_score),
            "recommended_cv_id": saved.recommended_cv_id,
            "missing_skills": saved.missing_skills,
        },
        user_id=uid,
    )
    db.commit()
    db.refresh(saved)
    return saved


def analyze_jobs_for_profile(
    db: Session,
    job_ids: Optional[List[int]] = None,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Analyze requested jobs or unanalyzed jobs belonging to user_id."""
    uid = resolve_user_id(db, user_id)
    if job_ids:
        target_ids = job_ids
    else:
        unanalyzed = (
            db.query(Job)
            .filter(Job.user_id == uid, Job.status == "discovered")
            .order_by(Job.discovered_at.desc())
            .limit(25)
            .all()
        )
        target_ids = [j.id for j in unanalyzed]

    analyzed_ids: List[int] = []
    for jid in target_ids:
        analyze_single_job(db, jid, workflow_run_id=workflow_run_id, user_id=uid)
        analyzed_ids.append(jid)

    return {"analyzed_count": len(analyzed_ids), "job_ids": analyzed_ids}
