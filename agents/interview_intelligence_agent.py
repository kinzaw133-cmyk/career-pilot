"""Interview Intelligence Agent: grounded Q&A prep, mock answer evaluation, and prep progress tracking."""

import json
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.base import get_llm_client
from database.models import Job, JobAnalysis
from services.audit_service import log_activity
from services.profile_service import get_active_profile
from services.safety_service import has_verified_work_experience, verify_grounded_content


def build_interview_prep_kit(
    db: Session,
    job_id: int,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Generate grounded technical & behavioral interview questions + practice answers for a job."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    job = db.query(Job).filter(Job.id == job_id, Job.user_id == uid).first()
    if job is None:
        return {"ok": False, "error": f"Job #{job_id} not found."}

    analysis = (
        db.query(JobAnalysis)
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.job_id == job.id,
            JobAnalysis.profile_id == profile.id,
        )
        .first()
    )
    matched = list(analysis.matching_skills or []) if analysis else list(profile.skills or [])[:6]
    missing = list(analysis.missing_skills or []) if analysis else []
    proj_names = list(analysis.relevant_projects or []) if analysis else [
        str(p.get("name") or "") for p in (profile.projects or [])[:3] if p.get("name")
    ]
    lead_proj = proj_names[0] if proj_names else "your main project"
    has_paid = has_verified_work_experience(profile)

    questions: List[Dict[str, str]] = [
        {
            "id": "tech_proj",
            "category": "Technical / Project",
            "question": f"Walk us through {lead_proj} and explain the architecture and trade-offs relevant to {job.title}.",
            "suggested_answer": (
                f"In {lead_proj}, I focused on building clean, maintainable features using "
                f"{', '.join(matched[:4]) or 'my core stack'}. I can walk through how I structured data flow, "
                f"API validation, debugging, and testing."
            ),
        },
        {
            "id": "tech_stack",
            "category": "Technical",
            "question": f"How have you used {', '.join(matched[:3]) or 'your primary stack'} in real builds, and how do you handle bugs or edge cases?",
            "suggested_answer": (
                f"I have applied {', '.join(matched[:4]) or 'these technologies'} directly in projects such as "
                f"{', '.join(proj_names[:2]) or lead_proj}, reproducing issues systematically and verifying fixes with tests."
            ),
        },
        {
            "id": "behav_role",
            "category": "Behavioral",
            "question": f"Why are you interested in {job.company} and this {job.title} position?",
            "suggested_answer": (
                f"This role directly aligns with my verified skills ({', '.join(matched[:4]) or 'full-stack & Python development'}) "
                f"and my interest in contributing to practical production software at {job.company}."
            ),
        },
        {
            "id": "behav_team",
            "category": "Behavioral",
            "question": "Describe a technical challenge or collaboration moment you handled well.",
            "suggested_answer": (
                f"While building {lead_proj}, I broke complex requirements into small testable milestones, "
                f"communicated progress clearly, and verified deliverables carefully."
                + ("" if has_paid else " (Framed honestly around academic/project leadership experience.)")
            ),
        },
    ]

    if missing:
        questions.append(
            {
                "id": "gap_strategy",
                "category": "Skill Gap Strategy",
                "question": f"This posting mentions {', '.join(missing[:3])}. What is your current level and how would you ramp up?",
                "suggested_answer": (
                    f"To be transparent, I do not yet claim hands-on experience with {', '.join(missing[:3])}. "
                    f"However, my background in {', '.join(matched[:3]) or 'related tools'} gives me a strong foundation "
                    f"to learn those quickly via documentation and small focused prototypes."
                ),
            }
        )

    llm = get_llm_client()
    if llm.is_configured:
        ai_res = llm.chat_json(
            system_prompt=(
                "Generate 2 additional concise interview questions (1 technical, 1 behavioral) tailored to the role "
                "using ONLY verified candidate facts. Return JSON: {\"extra\": [{\"category\": \"...\", \"question\": \"...\", \"suggested_answer\": \"...\"}]}."
            ),
            user_prompt=json.dumps(
                {
                    "job_title": job.title,
                    "company": job.company,
                    "verified_skills": matched[:8],
                    "projects": proj_names[:3],
                    "missing_skills": missing[:5],
                    "has_paid_experience": has_paid,
                }
            ),
            fallback_fn=lambda: {"extra": []},
        )
        for idx, item in enumerate(ai_res.get("extra") or []):
            if not isinstance(item, dict) or not item.get("question"):
                continue
            ans = str(item.get("suggested_answer") or "").strip()
            if ans and not verify_grounded_content(ans, profile, missing_skills=missing)["grounded"]:
                continue
            questions.append(
                {
                    "id": f"ai_extra_{idx + 1}",
                    "category": str(item.get("category") or "Technical"),
                    "question": str(item["question"]).strip(),
                    "suggested_answer": ans or "Answer honestly using your verified projects.",
                }
            )

    prefs = dict(profile.preferences or {})
    progress_map = dict(prefs.get("interview_prep_progress") or {})
    practiced_ids = list(progress_map.get(str(job.id), []))

    log_activity(
        db,
        agent_name="InterviewIntelligenceAgent",
        action="build_prep_kit",
        summary=f"Prepared {len(questions)} grounded interview questions for '{job.title}' ({job.company}).",
        entity_type="job",
        entity_id=job.id,
        user_id=uid,
    )
    db.commit()

    return {
        "ok": True,
        "job_id": job.id,
        "job_title": job.title,
        "company": job.company,
        "questions": questions,
        "practiced_ids": practiced_ids,
        "progress_pct": round((len(practiced_ids) / max(len(questions), 1)) * 100),
    }


def evaluate_mock_answer(
    db: Session,
    job_id: int,
    question_id: str,
    question: str,
    user_answer: str,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Give grounded, truthful feedback on a mock interview response and mark progress."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    job = db.query(Job).filter(Job.id == job_id, Job.user_id == uid).first()
    if job is None:
        return {"ok": False, "error": f"Job #{job_id} not found."}
    answer_clean = (user_answer or "").strip()
    words = [w for w in re.findall(r"[a-zA-Z0-9]+", answer_clean)]
    word_count = len(words)

    grounding = verify_grounded_content(answer_clean, profile)
    strengths: List[str] = []
    tips: List[str] = []

    if word_count >= 40:
        strengths.append("Good depth and clear explanation length.")
    else:
        tips.append("Expand slightly (target 45–120 words) with concrete context and outcome.")

    ans_low = answer_clean.lower()
    if any(str(p.get("name") or "").lower() in ans_low for p in (profile.projects or []) if p.get("name")):
        strengths.append("Referenced a verified project by name.")
    else:
        tips.append("Anchor your answer in a specific verified project (e.g., architecture, role, outcome).")

    if any(k in ans_low for k in ("result", "built", "improved", "reduced", "tested", "delivered", "deployed")):
        strengths.append("Action/outcome language present (STAR-aligned).")
    else:
        tips.append("Add a concrete Action + Result (what you built, fixed, or delivered).")

    if not grounding["grounded"]:
        tips.append(
            "Safety check: verify claims match your real profile ("
            + "; ".join(grounding.get("warnings", []))
            + ")."
        )

    score = min(100, 40 + (20 if word_count >= 40 else 8) + (20 if len(strengths) >= 2 else 10) + (20 if grounding["grounded"] else 0))

    # Persist progress in Profile.preferences
    prefs = dict(profile.preferences or {})
    progress_map = dict(prefs.get("interview_prep_progress") or {})
    done_list = list(dict.fromkeys(list(progress_map.get(str(job_id), [])) + [question_id]))
    progress_map[str(job_id)] = done_list
    prefs["interview_prep_progress"] = progress_map
    profile.preferences = prefs
    db.add(profile)
    log_activity(
        db,
        agent_name="InterviewIntelligenceAgent",
        action="mock_practice",
        summary=f"Evaluated mock interview answer ({score}/100) for job #{job_id}.",
        entity_type="job",
        entity_id=job_id,
        user_id=uid,
    )
    db.commit()

    return {
        "ok": True,
        "question_id": question_id,
        "score": score,
        "word_count": word_count,
        "strengths": strengths,
        "improvements": tips,
        "grounding": grounding,
        "practiced_ids": done_list,
    }
