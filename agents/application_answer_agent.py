"""AI Application Answer Agent with a reusable user-isolated answer bank."""

import json
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.base import get_llm_client
from database.models import Job, Profile
from services.audit_service import log_activity
from services.profile_service import get_active_profile
from services.safety_service import has_verified_work_experience, verify_grounded_content


def classify_question(question: str) -> str:
    q = (question or "").lower()
    if any(k in q for k in ("experience", "years", "worked", "role", "previous")):
        return "experience"
    if any(k in q for k in ("skill", "tech", "language", "framework", "stack", "tool")):
        return "skills"
    if any(k in q for k in ("education", "degree", "university", "college", "study", "gpa")):
        return "education"
    if any(k in q for k in ("project", "built", "portfolio", "github", "proud")):
        return "projects"
    if any(k in q for k in ("why", "motivat", "interest", "company", "excited", "fit")):
        return "motivation"
    return "general"


def get_answer_bank(db: Session, user_id: Optional[int] = None) -> List[Dict[str, str]]:
    profile = get_active_profile(db, user_id=user_id)
    prefs = dict(profile.preferences or {})
    raw = prefs.get("answer_bank") or []
    return [item for item in raw if isinstance(item, dict) and item.get("question")]


def save_answer_bank_entry(
    db: Session,
    question: str,
    answer: str,
    category: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    profile = get_active_profile(db, user_id=user_id)
    q_clean = (question or "").strip()
    a_clean = (answer or "").strip()
    cat = category or classify_question(q_clean)

    prefs = dict(profile.preferences or {})
    bank: List[Dict[str, str]] = [
        item for item in (prefs.get("answer_bank") or []) if isinstance(item, dict)
    ]
    norm_q = re.sub(r"\s+", " ", q_clean.lower())

    updated = False
    for entry in bank:
        if re.sub(r"\s+", " ", str(entry.get("question", "")).lower()) == norm_q:
            entry["answer"] = a_clean
            entry["category"] = cat
            updated = True
            break
    if not updated:
        bank.append({"question": q_clean, "answer": a_clean, "category": cat})

    prefs["answer_bank"] = bank[-100:]
    profile.preferences = prefs
    db.add(profile)
    log_activity(
        db,
        agent_name="ApplicationAnswerAgent",
        action="save_answer_bank",
        summary=f"Saved reusable answer ({cat}) for: {q_clean[:80]}",
        user_id=profile.user_id,
    )
    db.commit()
    return {"question": q_clean, "answer": a_clean, "category": cat}


def _find_reusable_answer(bank: List[Dict[str, str]], question: str) -> Optional[Dict[str, str]]:
    q_norm = re.sub(r"[^a-z0-9 ]+", " ", (question or "").lower()).strip()
    q_tokens = {t for t in q_norm.split() if len(t) > 2}
    for entry in bank:
        e_norm = re.sub(r"[^a-z0-9 ]+", " ", str(entry.get("question", "")).lower()).strip()
        if e_norm == q_norm and entry.get("answer"):
            return entry
        e_tokens = {t for t in e_norm.split() if len(t) > 2}
        if q_tokens and e_tokens and len(q_tokens & e_tokens) / max(len(q_tokens), 1) >= 0.75:
            return entry
    return None


def _grounded_fallback_answer(
    profile: Profile, question: str, category: str, job: Optional[Job]
) -> str:
    skills = ", ".join((profile.skills or [])[:8]) or "my verified skills"
    proj_list = profile.projects or []
    lead_proj = proj_list[0] if proj_list else {}
    proj_name = str(lead_proj.get("name") or "my project portfolio")
    proj_stack = ", ".join((lead_proj.get("tech_stack") or [])[:5]) or skills
    role_title = job.title if job else (profile.profession or "this role")
    company = job.company if job else "your team"

    edu = (profile.education or [{}])[0] if profile.education else {}
    edu_text = (
        f"{edu.get('degree', '')} at {edu.get('institution', '')}".strip(" at")
        if isinstance(edu, dict)
        else ""
    )
    paid_exp = has_verified_work_experience(profile)

    if category == "skills":
        return f"My verified technical skills include {skills}, applied across hands-on builds including {proj_name}."
    if category == "education":
        return (
            f"I completed/am pursuing {edu_text}, paired with hands-on software projects such as {proj_name}."
            if edu_text
            else f"My technical background is grounded in project work including {proj_name} ({proj_stack})."
        )
    if category == "projects":
        return f"A strong example is {proj_name}, where I worked with {proj_stack}."
    if category == "experience":
        if paid_exp:
            years = float(getattr(profile, "experience_years", 0.0) or 0.0)
            return f"I bring {years:.1f} years of verified experience across {skills}, including building {proj_name}."
        return (
            f"My background is built through hands-on academic and personal projects rather than formal paid employment, "
            f"most notably {proj_name} using {proj_stack}."
        )
    if category == "motivation":
        return (
            f"I am interested in the {role_title} opportunity at {company} because it aligns directly "
            f"with my verified skills ({skills}) and project experience building {proj_name}."
        )
    return f"Grounded in my verified profile ({skills}) and projects ({proj_name}), I am ready to contribute effectively to {company}."


def generate_application_answers(
    db: Session,
    questions: List[str],
    job_id: Optional[int] = None,
    use_answer_bank: bool = True,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Generate personalized, grounded answers for a list of application form questions."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    job = db.query(Job).filter(Job.id == job_id, Job.user_id == uid).first() if job_id else None
    bank = get_answer_bank(db, user_id=uid) if use_answer_bank else []
    llm = get_llm_client()

    results: List[Dict[str, Any]] = []
    for raw_q in questions:
        q = (raw_q or "").strip()
        if not q:
            continue
        category = classify_question(q)

        reused = _find_reusable_answer(bank, q)
        if reused:
            results.append(
                {
                    "question": q,
                    "category": category,
                    "answer": reused["answer"],
                    "source": "answer_bank",
                    "grounding": verify_grounded_content(reused["answer"], profile),
                }
            )
            continue

        fallback_ans = _grounded_fallback_answer(profile, q, category, job)
        answer = fallback_ans
        source = "grounded_profile"

        if llm.is_configured:
            work_rule = (
                ""
                if has_verified_work_experience(profile)
                else "Candidate has PROJECT experience only — NEVER claim paid employment or work experience. "
            )
            ai_res = llm.chat_json(
                system_prompt=(
                    "Answer this job application question concisely and honestly using ONLY verified profile facts. "
                    f"{work_rule}Never fabricate skills, degrees, employers, or metrics. Return JSON: {{\"answer\": \"...\"}}."
                ),
                user_prompt=json.dumps(
                    {
                        "question": q,
                        "category": category,
                        "verified_skills": (profile.skills or [])[:15],
                        "projects": [
                            {"name": p.get("name"), "stack": p.get("tech_stack", [])[:5]}
                            for p in (profile.projects or [])[:4]
                            if isinstance(p, dict)
                        ],
                        "education": (profile.education or [])[:2],
                        "has_paid_experience": has_verified_work_experience(profile),
                        "job_title": job.title if job else "",
                        "company": job.company if job else "",
                    }
                ),
                fallback_fn=lambda: {"answer": fallback_ans},
            )
            cand = str(ai_res.get("answer") or "").strip()
            if cand and verify_grounded_content(cand, profile)["grounded"]:
                answer = cand
                source = str(ai_res.get("_model_used") or "ollama")

        results.append(
            {
                "question": q,
                "category": category,
                "answer": answer,
                "source": source,
                "grounding": verify_grounded_content(answer, profile),
            }
        )

    log_activity(
        db,
        agent_name="ApplicationAnswerAgent",
        action="generate_answers",
        summary=f"Generated {len(results)} grounded application answers" + (f" for job #{job.id}." if job else "."),
        entity_type="job" if job else None,
        entity_id=job.id if job else None,
        user_id=uid,
    )
    db.commit()
    return {"answers": results, "answer_bank_count": len(bank)}
