"""Job Eligibility Agent: checks country, Pakistan eligibility, work auth, experience, and location rules."""

import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import Job, Profile
from services.audit_service import log_activity
from services.profile_service import get_active_profile

_RESTRICTED_REGION_PATTERNS = (
    ("US-only restriction", r"\b(?:us only|u\.s\. only|united states only|must (?:be located|reside) in (?:the )?(?:us|u\.s\.|united states)|us-based only|north america only)\b"),
    ("EU/EEA-only restriction", r"\b(?:eu only|eea only|europe only|must reside in (?:the )?eu|european union only)\b"),
    ("UK-only restriction", r"\b(?:uk only|u\.k\. only|united kingdom only|must reside in (?:the )?uk)\b"),
    ("Canada-only restriction", r"\b(?:canada only|must reside in canada)\b"),
    ("US/UK/EU work authorization required", r"\b(?:us citizen|u\.s\. citizen|green card|security clearance|w-?2 only|authorized to work in the (?:us|u\.s\.|united states|uk|eu) without sponsorship)\b"),
    ("No visa sponsorship offered", r"\b(?:no sponsorship|cannot sponsor|unable to sponsor|no visa sponsorship|will not sponsor)\b"),
)

_EXPLICIT_WORLDWIDE_PATTERNS = (
    r"\bworldwide\b",
    r"\bwork from anywhere\b",
    r"\banywhere in the world\b",
    r"\bglobal(?:ly)? remote\b",
    r"\ball countries\b",
    r"\bpakistan\b",
    r"\bsouth asia\b",
    r"\bapac\b",
    r"\bemea\b",
)

_DEGREE_REQUIRED_PATTERNS = (
    r"\b(?:bachelor|bs|b\.s\.|master|ms|degree required|computer science degree)\b",
)


def evaluate_job_eligibility(
    db: Session,
    job_id: int,
    user_id: Optional[int] = None,
    applicant_country: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Strictly classify a job for the candidate WITHOUT assuming worldwide eligibility
    from the word 'Remote' alone.
    Returns status in: Eligible | Possibly Eligible | Not Eligible | Eligibility Unknown.
    """
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    job = db.query(Job).filter(Job.id == job_id, Job.user_id == uid).first()
    if job is None:
        return {"ok": False, "error": f"Job #{job_id} not found."}

    location = (job.location or "").strip()
    desc = (job.description or "").strip()
    combined = f"{job.title} {location} {desc}".lower()
    loc_lower = location.lower()

    candidate_loc = (applicant_country or profile.location or "Pakistan").strip()
    is_pakistan_based = "pakistan" in candidate_loc.lower() or "karachi" in candidate_loc.lower() or "lahore" in candidate_loc.lower() or "islamabad" in candidate_loc.lower()

    blockers: List[str] = []
    cautions: List[str] = []
    passes: List[str] = []

    # 1. Country / Pakistan / Work authorization check
    for label, pattern in _RESTRICTED_REGION_PATTERNS:
        if re.search(pattern, combined, re.IGNORECASE):
            if is_pakistan_based:
                blockers.append(f"{label} detected in posting.")
            else:
                cautions.append(f"{label} detected — verify against your residency ({candidate_loc}).")

    explicit_global = any(re.search(p, f"{loc_lower} {desc[:600].lower()}") for p in _EXPLICIT_WORLDWIDE_PATTERNS)
    pakistan_explicit = "pakistan" in combined
    is_remote_word = "remote" in (job.remote_type or "").lower() or "remote" in loc_lower

    if pakistan_explicit and not blockers:
        passes.append("Posting explicitly mentions Pakistan / South Asia compatibility.")
    elif explicit_global and not blockers:
        passes.append("Posting explicitly states worldwide / anywhere / global remote eligibility.")
    elif is_remote_word and not blockers:
        cautions.append(
            "Says 'Remote' without explicitly confirming worldwide or Pakistan eligibility — verify location rules before applying."
        )
    elif not is_remote_word and not blockers:
        cautions.append(f"Location '{location or 'Unspecified'}' does not confirm remote access.")

    # 2. Experience requirements check
    years_found = [int(m.group(1)) for m in re.finditer(r"\b(\d+)\+?\s*(?:to\s*\d+\s*)?years?\b", desc.lower())]
    max_req_years = max(years_found) if years_found else 0
    cand_years = float(getattr(profile, "experience_years", 0.0) or 0.0)
    if max_req_years >= 4 and cand_years < 2:
        blockers.append(
            f"Requests {max_req_years}+ years experience; saved profile lists {cand_years:.1f} years."
        )
    elif max_req_years > 0 and max_req_years > cand_years + 1:
        cautions.append(
            f"Requests {max_req_years}+ years experience; saved profile lists {cand_years:.1f} years."
        )
    elif max_req_years > 0:
        passes.append(f"Experience requirement ({max_req_years}+ yrs) is within range of profile ({cand_years:.1f} yrs).")
    else:
        passes.append("No strict multi-year experience floor detected.")

    # 3. Education requirements check
    edu_blob = " ".join(
        f"{e.get('degree', '')} {e.get('field', '')}"
        for e in (profile.education or [])
        if isinstance(e, dict)
    ).lower()
    if any(re.search(p, combined) for p in _DEGREE_REQUIRED_PATTERNS):
        if any(k in edu_blob for k in ("bs", "bachelor", "bsc", "computer", "software", "cs", "ms", "master")):
            passes.append("Saved education appears relevant to degree requirement.")
        else:
            cautions.append("Posting references a degree requirement; confirm your saved education matches.")

    # 4. Salary & location details transparency
    salary_note = (
        f"Salary listed: {job.salary_range}"
        if job.salary_range
        else "Salary range not specified in posting."
    )

    # Final classification
    if blockers:
        status = "Not Eligible"
    elif explicit_global or pakistan_explicit:
        status = "Eligible" if not cautions else "Possibly Eligible"
    elif not location and not desc:
        status = "Eligibility Unknown"
    elif is_remote_word:
        status = "Possibly Eligible"
    else:
        status = "Eligibility Unknown"

    result = {
        "ok": True,
        "job_id": job.id,
        "title": job.title,
        "company": job.company,
        "applicant_country": candidate_loc,
        "pakistan_eligible": status == "Eligible" or (pakistan_explicit and not blockers),
        "worldwide_remote_confirmed": bool(explicit_global),
        "status": status,
        "salary_note": salary_note,
        "checks": {
            "passes": passes,
            "cautions": cautions,
            "blockers": blockers,
        },
        "summary": (
            f"{status}: "
            + (blockers[0] if blockers else cautions[0] if cautions else passes[0] if passes else "Insufficient details.")
        ),
    }

    log_activity(
        db,
        agent_name="JobEligibilityAgent",
        action="check_eligibility",
        status="warning" if status in ("Not Eligible", "Eligibility Unknown") else "success",
        entity_type="job",
        entity_id=job.id,
        summary=f"Eligibility for '{job.title}' ({job.company}): {status}.",
        user_id=uid,
    )
    db.commit()
    return result
