"""Application Agent: job-specific CV customization, prioritization, preview, and grounded drafts."""

import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.base import get_llm_client
from agents.cv_portfolio_agent import select_best_cv_for_job
from agents.job_analyzer_agent import analyze_single_job
from database.models import Application, Job, JobAnalysis, Profile
from services.application_service import create_application_draft
from services.audit_service import log_activity
from services.cv_customization_service import (
    AVAILABLE_JOB_CATEGORIES,
    build_role_tailored_summary,
    detect_job_category,
    order_skills_for_job,
)
from services.profile_service import get_active_profile
from services.safety_service import (
    DuplicateApplicationError,
    check_duplicate_application,
    has_verified_work_experience,
    verify_grounded_content,
)


def _format_project_markdown(proj: Dict[str, Any], is_top: bool) -> str:
    """Format a verified project block, emphasizing job-matched technologies & highlights without fabrication."""
    name = proj.get("name", "Project")
    role = proj.get("role", "Contributor")
    stack = proj.get("tech_stack") or []
    matched_stack = proj.get("matched_stack") or []
    desc = (proj.get("description") or "").strip()
    highlights = [
        str(h).strip()
        for h in (proj.get("highlights") or [])
        if str(h).strip()
    ]
    live_url = proj.get("live_url") or ""
    repo_url = proj.get("github_url") or proj.get("url") or ""

    badge = " [Key Match]" if is_top and matched_stack else ""
    lines = [f"### {name} — {role}{badge}"]
    if desc:
        lines.append(f"- {desc}")
    desc_low = desc.lower()
    for bullet in highlights[:3]:
        if bullet.lower() not in desc_low:
            lines.append(f"- {bullet}")
    if matched_stack:
        lines.append(
            f"- Relevant Technologies Highlighted: {', '.join(matched_stack)}"
            + (
                f" (Full Stack: {', '.join(s for s in stack if s not in matched_stack)})"
                if any(s not in matched_stack for s in stack)
                else ""
            )
        )
    elif stack:
        lines.append(f"- Technologies Used: {', '.join(stack)}")

    links_parts = []
    if live_url:
        links_parts.append(f"Live: {live_url}")
    if repo_url:
        links_parts.append(f"GitHub: {repo_url}")
    if links_parts:
        lines.append(f"- Links: {' | '.join(links_parts)}")
    return "\n".join(lines)


def _build_grounded_fallback_documents(
    profile: Profile,
    job: Job,
    analysis: Optional[JobAnalysis],
    cv_selection: Dict[str, Any],
    screening_questions: List[str],
    job_category: Optional[str] = None,
    custom_summary: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate truthful, ATS-friendly customized CV markdown, cover letter, and answers:
    - Keeps personal info, education, certificates, and genuine facts consistent
    - Prioritizes matching verified skills & relevant projects FIRST without deleting less relevant genuine projects
    - Never claims professional/work experience if the user only has project experience
    - Never claims missing job requirements
    """
    category = job_category or cv_selection.get("job_category") or detect_job_category(
        job.title, job.description, job.skills_required
    )
    all_skills = list(profile.skills or [])
    matched_skills = list(analysis.matching_skills) if analysis and analysis.matching_skills else []
    priority_skills, additional_skills = order_skills_for_job(
        all_skills, matched_skills, category
    )

    # Keep ALL verified projects ordered by relevance (relevant first, remaining right after)
    ranked_projects = cv_selection.get("recommended_projects") or list(profile.projects or [])
    if not ranked_projects and profile.projects:
        ranked_projects = list(profile.projects)

    project_blocks = "\n\n".join(
        _format_project_markdown(p, is_top=(idx < 3))
        for idx, p in enumerate(ranked_projects)
    ) or "- Verified projects available in saved Candidate Profile."

    edu_lines = "\n".join(
        f"- **{e.get('degree', '')}** — {e.get('institution', '')}"
        + (f" ({e['graduation_year']})" if e.get("graduation_year") else "")
        for e in (profile.education or [])
        if e.get("degree") or e.get("institution")
    )
    exp_lines = "\n".join(
        f"- **{exp.get('title', '')}** — {exp.get('organization', exp.get('company', ''))}"
        + (f" [{exp['type']}]" if exp.get("type") else "")
        + (f" ({exp['period']})" if exp.get("period") else "")
        + (
            "\n" + "\n".join(f"  - {h}" for h in (exp.get("highlights") or []))
            if exp.get("highlights")
            else ""
        )
        for exp in (profile.experience or [])
        if exp.get("title") or exp.get("organization")
    )
    cert_lines = "\n".join(
        f"- **{c.get('name', '')}**"
        + (f" — {c['issuer']}" if c.get("issuer") else "")
        + (f" ({c['date']})" if c.get("date") else "")
        for c in (profile.certifications or [])
        if c.get("name")
    )

    role_label = (
        category
        if category != "Software Developer"
        else (getattr(profile, "profession", "") or profile.headline or "Software Developer")
    )
    contact_bits = [bit for bit in (profile.location, profile.email, profile.phone) if bit]
    links_parts = []
    if profile.portfolio_url:
        links_parts.append(f"Portfolio: {profile.portfolio_url}")
    if profile.github_username:
        links_parts.append(f"GitHub: https://github.com/{profile.github_username}")
    linkedin = (profile.links or {}).get("linkedin")
    if linkedin:
        links_parts.append(f"LinkedIn: {linkedin}")

    portfolio_links = cv_selection.get("portfolio_links") or []

    skills_section_lines = []
    if priority_skills:
        skills_section_lines.append(
            f"- **Relevant Verified Skills ({job.title}):** {', '.join(priority_skills)}"
        )
    if additional_skills:
        skills_section_lines.append(
            f"- **Additional Confirmed Skills:** {', '.join(additional_skills)}"
        )
    if not skills_section_lines:
        skills_section_lines.append("- Verified skills listed in uploaded CV.")

    top_projs = ranked_projects[:3]
    summary_text = (custom_summary or "").strip() or build_role_tailored_summary(
        profile=profile,
        job_title=job.title,
        category=category,
        priority_skills=priority_skills,
        top_projects=top_projs,
    )

    cv_sections = [
        f"# {profile.full_name}",
        f"**{role_label}**" + (f" | {' | '.join(contact_bits)}" if contact_bits else ""),
        " | ".join(links_parts) if links_parts else "",
        "",
        f"## Summary\n{summary_text}",
        "",
        "## Technical Skills\n" + "\n".join(skills_section_lines),
    ]
    if exp_lines:
        heading = (
            "## Work & Leadership Experience"
            if has_verified_work_experience(profile)
            else "## Leadership & Academic Experience"
        )
        cv_sections.extend(["", f"{heading}\n{exp_lines}"])
    cv_sections.extend(["", f"## Projects (Prioritized for {job.title})\n{project_blocks}"])
    if edu_lines:
        cv_sections.extend(["", f"## Education\n{edu_lines}"])
    if cert_lines:
        cv_sections.extend(["", f"## Certifications\n{cert_lines}"])

    cv_md = "\n".join(line for line in cv_sections if line is not None).strip() + "\n"

    proj_names = ", ".join(p.get("name", "") for p in top_projs if p.get("name"))
    skill_summary = ", ".join(priority_skills[:6]) or ", ".join(all_skills[:6]) or "core technical skills"
    edu_snippet = ""
    if profile.education and profile.education[0].get("degree"):
        edu_snippet = f" backed by my background in {profile.education[0]['degree']}"

    if has_verified_work_experience(profile):
        exp_phrase = "hands-on engineering experience and verified projects"
    else:
        exp_phrase = "practical project experience and hands-on development"

    project_para = (
        f"Through my prioritized projects—such as {proj_names}—I built working solutions "
        f"using verified technologies relevant to your team's stack.\n\n"
        if proj_names
        else ""
    )
    links_sentence = (
        f"You can review my projects via {' and '.join(links_parts)}. "
        if links_parts
        else ""
    )

    cover_letter = (
        f"Dear {job.company} Hiring Team,\n\n"
        f"I am pleased to apply for the {job.title} position at {job.company}. "
        f"As a {role_label}{edu_snippet}, I bring {exp_phrase} across {skill_summary}.\n\n"
        f"{project_para}"
        f"{links_sentence}Thank you for your time and consideration.\n\n"
        f"Sincerely,\n{profile.full_name}"
    )

    lead_proj = top_projs[0] if top_projs else {}
    lead_proj_name = lead_proj.get("name") or "my recent project work"
    lead_proj_role = lead_proj.get("role") or "Developer"
    lead_proj_stack = ", ".join(lead_proj.get("tech_stack", [])[:5]) or skill_summary

    answers: Dict[str, str] = {
        "Why are you interested in this role?": (
            f"The {job.title} role at {job.company} aligns closely with my verified skills "
            f"in {skill_summary} and my goal to contribute effectively as a {role_label}."
        ),
        "Highlight a relevant project and your contribution": (
            f"In {lead_proj_name}, I served as {lead_proj_role}, building with {lead_proj_stack}."
        ),
    }
    for q in screening_questions:
        if q not in answers:
            answers[q] = (
                f"Grounded in my verified skills ({skill_summary})"
                + (f" and projects ({proj_names})" if proj_names else "")
                + ", I bring hands-on project implementation experience."
            )

    return {
        "customized_cv_markdown": cv_md,
        "cover_letter": cover_letter,
        "application_answers": answers,
        "portfolio_links_included": portfolio_links,
        "job_category": category,
    }


def _generate_tailored_bundle(
    db: Session,
    job: Job,
    profile: Profile,
    analysis: JobAnalysis,
    cv_selection: Dict[str, Any],
    screening_questions: Optional[List[str]] = None,
    job_category: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate tailored CV markdown, cover letter & answers with AT MOST 1 compact
    local Ollama (qwen2.5:1.5b) call. The deterministic scaffold guarantees contact
    details, skills, education, certs, highlights, and ALL genuine projects are never dropped.
    """
    questions = screening_questions or []
    category = job_category or cv_selection.get("job_category") or detect_job_category(
        job.title, job.description, job.skills_required
    )
    base = _build_grounded_fallback_documents(
        profile, job, analysis, cv_selection, questions, job_category=category
    )
    fallback = lambda: {
        "tailored_summary": "",
        "cover_letter": base["cover_letter"],
        "application_answers": base["application_answers"],
    }

    llm = get_llm_client()
    missing = list(analysis.missing_skills or cv_selection.get("missing_skills") or [])
    model_used = "heuristic_offline"

    if llm.is_configured:
        work_exp_rule = (
            ""
            if has_verified_work_experience(profile)
            else "Candidate has PROJECT experience only — NEVER claim paid work or professional employment. "
        )
        system_prompt = (
            "You are a strictly truthful job application assistant. Using ONLY the verified facts below, "
            "write concise tailored prose for this target role category. "
            f"{work_exp_rule}"
            "NEVER claim missing skills or invent experience/degrees/employers. "
            "Return JSON with keys: tailored_summary (2-3 sentences), cover_letter (concise), "
            "application_answers (dict mapping each question to a short grounded answer)."
        )
        top_proj_brief = [
            {
                "name": p.get("name", ""),
                "role": p.get("role", ""),
                "matched_stack": (p.get("matched_stack") or [])[:6],
                "desc": (p.get("description") or "")[:160],
            }
            for p in (cv_selection.get("recommended_projects") or [])[:3]
        ]
        priority_skills, _ = order_skills_for_job(
            list(profile.skills or []),
            list(analysis.matching_skills or []),
            category,
        )
        user_prompt = json.dumps(
            {
                "target_category": category,
                "candidate_name": profile.full_name,
                "has_paid_experience": has_verified_work_experience(profile),
                "verified_matching_skills": priority_skills[:12],
                "education": [
                    e.get("degree", "") for e in (profile.education or [])[:2] if e.get("degree")
                ],
                "top_projects": top_proj_brief,
                "job_title": job.title,
                "company": job.company,
                "jd_excerpt": (job.description or "")[:900],
                "missing_skills_do_not_claim": missing[:10],
                "questions": list(base["application_answers"].keys())[:5],
            },
            ensure_ascii=False,
        )
        generated = llm.chat_json(system_prompt, user_prompt, fallback)
        model_used = str(generated.get("_model_used") or llm.model)

        # Splice only a grounded tailored summary into the deterministic ATS CV scaffold
        cand_summary = str(generated.get("tailored_summary") or "").strip()
        if cand_summary and verify_grounded_content(
            cand_summary, profile, missing_skills=missing
        )["grounded"]:
            rebuilt = _build_grounded_fallback_documents(
                profile,
                job,
                analysis,
                cv_selection,
                questions,
                job_category=category,
                custom_summary=cand_summary,
            )
            cv_md = rebuilt["customized_cv_markdown"]
        else:
            cv_md = base["customized_cv_markdown"]

        cover_cand = str(generated.get("cover_letter") or "").strip()
        if cover_cand and verify_grounded_content(
            cover_cand, profile, missing_skills=missing
        )["grounded"]:
            if not cover_cand.lower().startswith("dear "):
                cover_cand = f"Dear {job.company} Hiring Team,\n\n{cover_cand}"
            if profile.full_name and profile.full_name.lower() not in cover_cand.lower():
                cover_cand = f"{cover_cand}\n\nSincerely,\n{profile.full_name}"
            cover = cover_cand
        else:
            cover = base["cover_letter"]

        raw_answers = generated.get("application_answers")
        if isinstance(raw_answers, dict):
            safe_answers: Dict[str, str] = {}
            for q_key, ans_val in raw_answers.items():
                ans_text = str(ans_val or "").strip()
                ans_ground = verify_grounded_content(
                    ans_text, profile, missing_skills=missing
                )
                if ans_text and ans_ground["grounded"]:
                    safe_answers[str(q_key)] = ans_text
                elif q_key in base["application_answers"]:
                    safe_answers[str(q_key)] = base["application_answers"][q_key]
            for base_q, base_a in base["application_answers"].items():
                safe_answers.setdefault(base_q, base_a)
            answers = safe_answers or base["application_answers"]
        else:
            answers = base["application_answers"]
    else:
        cv_md = base["customized_cv_markdown"]
        cover = base["cover_letter"]
        answers = base["application_answers"]

    answers_text = "\n".join(str(v) for v in (answers or {}).values() if v)
    grounding = verify_grounded_content(
        f"{cv_md}\n\n{cover}\n\n{answers_text}", profile, missing_skills=missing
    )
    return {
        "customized_cv_markdown": cv_md,
        "cover_letter": cover,
        "application_answers": answers,
        "portfolio_links_included": cv_selection.get("portfolio_links", []),
        "grounding": grounding,
        "job_category": category,
        "model_used": model_used,
    }


def preview_customized_application(
    db: Session,
    job_id: int,
    preferred_cv_id: Optional[int] = None,
    screening_questions: Optional[List[str]] = None,
    user_id: Optional[int] = None,
    role_category: Optional[str] = None,
    regenerate: bool = False,
) -> Dict[str, Any]:
    """
    Generate a live editable customization preview & match analysis for job_id
    BEFORE saving/approving or exporting final PDF. Never alters original CVs or saved Profile.
    Makes at most 1 compact local Ollama call.
    """
    q = db.query(Job).filter(Job.id == job_id)
    if user_id is not None:
        q = q.filter(Job.user_id == user_id)
    job = q.first()
    if job is None:
        raise ValueError(f"Job #{job_id} not found.")
    uid = user_id if user_id is not None else job.user_id
    profile = get_active_profile(db, user_id=uid)

    analysis = (
        db.query(JobAnalysis)
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.job_id == job.id,
            JobAnalysis.profile_id == profile.id,
        )
        .first()
    )
    if analysis is None:
        analysis = analyze_single_job(
            db, job.id, user_id=uid, role_category=role_category, use_llm=False
        )

    cv_selection = select_best_cv_for_job(
        db,
        job,
        profile,
        preferred_cv_id=preferred_cv_id or analysis.recommended_cv_id,
        user_id=uid,
        role_category=role_category,
        use_llm=False,
    )
    resolved_category = cv_selection.get("job_category") or detect_job_category(
        job.title, job.description, job.skills_required, override_category=role_category
    )
    existing_app = (
        db.query(Application)
        .filter(Application.user_id == uid, Application.job_id == job.id)
        .first()
    )

    if (
        existing_app
        and not regenerate
        and preferred_cv_id is None
        and role_category is None
    ):
        cv_md = existing_app.customized_cv_markdown
        cover = existing_app.cover_letter
        answers = existing_app.application_answers or {}
        grounding = verify_grounded_content(
            f"{cv_md}\n\n{cover}\n\n" + "\n".join(str(v) for v in answers.values() if v),
            profile,
            missing_skills=list(analysis.missing_skills or []),
        )
        portfolio_links = existing_app.portfolio_links_included or cv_selection.get("portfolio_links", [])
        model_used = "saved_draft"
    else:
        bundle = _generate_tailored_bundle(
            db,
            job,
            profile,
            analysis,
            cv_selection,
            screening_questions,
            job_category=resolved_category,
        )
        cv_md = bundle["customized_cv_markdown"]
        cover = bundle["cover_letter"]
        answers = bundle["application_answers"]
        grounding = bundle["grounding"]
        portfolio_links = bundle["portfolio_links_included"]
        model_used = bundle["model_used"]

    return {
        "job_id": job.id,
        "job_title": job.title,
        "company": job.company,
        "job_category": resolved_category,
        "available_categories": list(AVAILABLE_JOB_CATEGORIES),
        "model_used": model_used,
        "existing_application_id": existing_app.id if existing_app else None,
        "selected_cv_id": cv_selection.get("selected_cv_id"),
        "selected_cv_title": cv_selection.get("selected_cv_title"),
        "cv_selection_reason": cv_selection.get("selection_reason", ""),
        "outdated_warning": cv_selection.get("outdated_warning", ""),
        "customized_cv_markdown": cv_md,
        "cover_letter": cover,
        "application_answers": answers,
        "prioritized_projects": cv_selection.get("recommended_projects", []),
        "matching_skills": list(analysis.matching_skills or []),
        "missing_skills": list(analysis.missing_skills or []),
        "portfolio_links_included": portfolio_links,
        "grounding": grounding,
        "analysis": {
            "compatibility_score": float(analysis.compatibility_score),
            "recommendation": analysis.recommendation,
            "job_requirements": analysis.job_requirements or {},
            "score_breakdown": analysis.score_breakdown or {},
            "improvement_suggestions": analysis.improvement_suggestions or [],
            "reasoning": analysis.reasoning,
        },
    }


def prepare_application_for_job(
    db: Session,
    job_id: int,
    screening_questions: Optional[List[str]] = None,
    preferred_cv_id: Optional[int] = None,
    submission_method: str = "manual_assisted",
    notes: str = "",
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
    role_category: Optional[str] = None,
    customized_cv_markdown: Optional[str] = None,
    cover_letter: Optional[str] = None,
    application_answers: Optional[Dict[str, str]] = None,
) -> Application:
    """
    Prepare editable CV selection, tailored CV, cover letter, prioritized projects, and answers.
    When pre-previewed/edited content is supplied, skips re-invoking Ollama (single-step save).
    """
    q = db.query(Job).filter(Job.id == job_id)
    if user_id is not None:
        q = q.filter(Job.user_id == user_id)
    job = q.first()
    if job is None:
        raise ValueError(f"Job #{job_id} not found.")
    uid = user_id if user_id is not None else job.user_id
    profile = get_active_profile(db, user_id=uid)

    is_dup, reason, _ = check_duplicate_application(db, job, profile.id, user_id=uid)
    if is_dup:
        raise DuplicateApplicationError(reason)

    analysis = (
        db.query(JobAnalysis)
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.job_id == job.id,
            JobAnalysis.profile_id == profile.id,
        )
        .first()
    )
    if analysis is None:
        analysis = analyze_single_job(
            db,
            job.id,
            workflow_run_id=workflow_run_id,
            user_id=uid,
            role_category=role_category,
            use_llm=False,
        )

    cv_selection = select_best_cv_for_job(
        db,
        job,
        profile,
        preferred_cv_id=preferred_cv_id or analysis.recommended_cv_id,
        workflow_run_id=workflow_run_id,
        user_id=uid,
        role_category=role_category,
        use_llm=False,
    )

    if customized_cv_markdown is not None:
        base_fallback = _build_grounded_fallback_documents(
            profile,
            job,
            analysis,
            cv_selection,
            screening_questions or [],
            job_category=cv_selection.get("job_category"),
        )
        bundle = {
            "customized_cv_markdown": customized_cv_markdown,
            "cover_letter": cover_letter if cover_letter is not None else base_fallback["cover_letter"],
            "application_answers": (
                application_answers
                if application_answers is not None
                else base_fallback["application_answers"]
            ),
            "portfolio_links_included": cv_selection.get("portfolio_links", []),
        }
    else:
        bundle = _generate_tailored_bundle(
            db,
            job,
            profile,
            analysis,
            cv_selection,
            screening_questions,
            job_category=cv_selection.get("job_category"),
        )

    combined_notes = notes
    if cv_selection.get("outdated_warning"):
        combined_notes = (
            f"{notes}\n[CV CHECK WARNING]: {cv_selection['outdated_warning']}".strip()
        )

    app = create_application_draft(
        db=db,
        job=job,
        profile=profile,
        customized_cv_markdown=bundle["customized_cv_markdown"],
        cover_letter=bundle["cover_letter"],
        application_answers=bundle["application_answers"],
        selected_cv_id=cv_selection.get("selected_cv_id"),
        cv_selection_reason=cv_selection.get("selection_reason", ""),
        recommended_projects=cv_selection.get("recommended_projects", []),
        portfolio_links_included=bundle["portfolio_links_included"],
        submission_method=submission_method,
        notes=combined_notes,
        missing_skills=list(analysis.missing_skills or []),
    )
    if preferred_cv_id is not None:
        app.manual_cv_override = True
        db.commit()
        db.refresh(app)
    return app


def prepare_top_matched_applications(
    db: Session,
    min_score: float = 75.0,
    max_count: int = 3,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Prepare pending-approval drafts for top unapplied jobs meeting min_score for user_id."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    analyses = (
        db.query(JobAnalysis)
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.profile_id == profile.id,
            JobAnalysis.compatibility_score >= min_score,
        )
        .order_by(JobAnalysis.compatibility_score.desc())
        .all()
    )

    prepared_ids: List[int] = []
    skipped_duplicates: int = 0
    for analysis in analyses:
        if len(prepared_ids) >= max_count:
            break
        job = (
            db.query(Job)
            .filter(Job.id == analysis.job_id, Job.user_id == uid)
            .first()
        )
        if not job or job.status == "archived":
            continue
        is_dup, _, _ = check_duplicate_application(db, job, profile.id, user_id=uid)
        if is_dup:
            skipped_duplicates += 1
            continue
        try:
            app = prepare_application_for_job(
                db, job.id, workflow_run_id=workflow_run_id, user_id=uid
            )
            prepared_ids.append(app.id)
        except DuplicateApplicationError:
            skipped_duplicates += 1

    log_activity(
        db,
        agent_name="ApplicationAgent",
        action="prepare_top_matches",
        summary=(
            f"Prepared {len(prepared_ids)} application drafts "
            f"(min_score={min_score}, skipped_duplicates={skipped_duplicates})."
        ),
        workflow_run_id=workflow_run_id,
        user_id=uid,
    )
    db.commit()
    return {
        "prepared_count": len(prepared_ids),
        "prepared_application_ids": prepared_ids,
        "skipped_duplicates": skipped_duplicates,
    }
