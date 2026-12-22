"""Safety, anti-duplication, anti-fabrication, CV freshness, and user-scoped approval checks."""

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import Application, AutomationRule, CVDocument, Job, Profile


class SafetyPolicyError(Exception):
    """Raised when an operation violates CareerPilot AI safety or approval rules."""


class DuplicateApplicationError(SafetyPolicyError):
    """Raised when attempting to create a duplicate job application."""


def normalize_text(value: str) -> str:
    """Normalize text for reliable duplicate comparison."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def compute_job_hash(
    source: str,
    external_id: Optional[str],
    company: str,
    title: str,
    source_url: str = "",
) -> str:
    """Compute a deterministic SHA-256 hash to prevent duplicate job ingestion."""
    if external_id:
        raw = f"{normalize_text(source)}::{external_id.strip().lower()}"
    elif source_url:
        raw = f"{normalize_text(source)}::{source_url.strip().lower()}"
    else:
        raw = f"{normalize_text(source)}::{normalize_text(company)}::{normalize_text(title)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_application_dedup_signature(
    company: str, title: str, profile_id: int
) -> str:
    """Compute unique normalized application signature to block duplicate applications."""
    raw = f"{normalize_text(company)}::{normalize_text(title)}::{profile_id}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def check_duplicate_application(
    db: Session, job: Job, profile_id: int, user_id: Optional[int] = None
) -> Tuple[bool, str, Optional[int]]:
    """Verify whether an application already exists for this job or company+title."""
    by_job_q = db.query(Application).filter(
        Application.job_id == job.id,
        Application.profile_id == profile_id,
    )
    if user_id is not None:
        by_job_q = by_job_q.filter(Application.user_id == user_id)
    by_job = by_job_q.first()
    if by_job is not None:
        return (
            True,
            f"Application #{by_job.id} already exists for job #{job.id} ({job.title} at {job.company}).",
            by_job.id,
        )

    sig = compute_application_dedup_signature(job.company, job.title, profile_id)
    by_sig_q = db.query(Application).filter(Application.dedup_signature == sig)
    if user_id is not None:
        by_sig_q = by_sig_q.filter(Application.user_id == user_id)
    by_sig = by_sig_q.first()
    if by_sig is not None:
        return (
            True,
            f"Duplicate company/role detected: Application #{by_sig.id} already targets '{job.title}' at '{job.company}'.",
            by_sig.id,
        )

    return False, "", None


def extract_verified_facts(profile: Profile) -> Dict[str, Any]:
    """Extract only verified facts from the user's Knowledge Base Profile."""
    return {
        "full_name": profile.full_name,
        "headline": profile.headline,
        "profession": getattr(profile, "profession", "") or profile.headline,
        "email": profile.email,
        "phone": profile.phone,
        "location": profile.location,
        "work_preference": getattr(profile, "work_preference", "remote"),
        "salary_expectation": getattr(profile, "salary_expectation", ""),
        "experience_years": float(getattr(profile, "experience_years", 0.0) or 0.0),
        "desired_roles": list(getattr(profile, "desired_roles", []) or []),
        "github_username": profile.github_username,
        "portfolio_url": profile.portfolio_url,
        "skills": list(profile.skills or []),
        "project_names": [
            p.get("name", "") for p in (profile.projects or []) if p.get("name")
        ],
        "projects": list(profile.projects or []),
        "experience": list(profile.experience or []),
        "education": list(profile.education or []),
        "certifications": list(profile.certifications or []),
        "links": dict(profile.links or {}),
    }


def has_verified_work_experience(profile: Profile) -> bool:
    """Return True only when the user profile contains genuine employment/internship entries."""
    for exp in profile.experience or []:
        if not isinstance(exp, dict):
            continue
        exp_type = str(exp.get("type", "")).lower()
        title = str(exp.get("title", "")).lower()
        if any(k in exp_type or k in title for k in ("academic", "student project", "coursework")):
            continue
        if title or exp.get("organization") or exp.get("company"):
            return True
    return False


_SKILL_ALIAS_GROUPS: Tuple[Tuple[str, ...], ...] = (
    ("next.js", "nextjs", "next js"),
    ("react", "react.js", "reactjs"),
    ("django rest framework (drf)", "django rest framework", "drf"),
    ("postgresql", "postgres"),
    ("tailwind css", "tailwindcss", "tailwind"),
    ("node.js", "nodejs", "node js"),
    ("express.js", "expressjs", "express"),
    ("html5", "html"),
    ("css3", "css"),
    ("rest apis", "rest api", "restful apis", "restful api"),
    ("scikit-learn", "sklearn"),
    ("vue.js", "vuejs", "vue"),
    ("vs code", "vscode"),
    ("ci/cd", "cicd"),
)

_HIGH_RISK_TECH_TERMS: Tuple[str, ...] = (
    "Docker",
    "Kubernetes",
    "AWS",
    "Azure",
    "GCP",
    "Google Cloud",
    "Terraform",
    "Ansible",
    "Jenkins",
    "Rust",
    "Golang",
    "C++",
    "C#",
    "Java",
    "Spring Boot",
    "PHP",
    "Laravel",
    "Ruby",
    "Ruby on Rails",
    "Vue.js",
    "Angular",
    "Svelte",
    "Next.js",
    "React.js",
    "Django",
    "Django REST Framework (DRF)",
    "Flask",
    "FastAPI",
    "Node.js",
    "Express.js",
    "GraphQL",
    "Redis",
    "Celery",
    "Kafka",
    "PyTorch",
    "TensorFlow",
    "LangChain",
    "Supabase",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "SQLite",
    "TypeScript",
    "JavaScript",
    "Python",
    "Tailwind CSS",
    "Scikit-learn",
    "Pandas",
    "NumPy",
    "OpenAI API",
)


def strip_tech_version(term: str) -> str:
    """Normalize trailing major/minor versions (e.g., 'Next.js 15' -> 'next.js')."""
    lowered = re.sub(r"\s+", " ", (term or "").strip().lower())
    return re.sub(r"\s+\d+(?:\.\d+)?$", "", lowered).strip()


def skill_variants(skill: str) -> List[str]:
    """Return canonical alias/version variants for safe word-boundary matching."""
    raw = re.sub(r"\s+", " ", (skill or "").strip().lower())
    if not raw:
        return []
    stripped = strip_tech_version(raw)
    variants = {raw}
    if stripped:
        variants.add(stripped)
    for group in _SKILL_ALIAS_GROUPS:
        if raw in group or stripped in group:
            variants.update(group)
    return sorted(variants, key=len, reverse=True)


def contains_term(text_lower: str, term: str) -> bool:
    """Check whether term appears on word/token boundaries inside text_lower."""
    clean = (term or "").strip().lower()
    if not clean:
        return False
    pattern = rf"(?<![a-z0-9]){re.escape(clean)}(?![a-z0-9])"
    return re.search(pattern, text_lower) is not None


def skill_matches_text(skill: str, text_lower: str) -> bool:
    """Match a skill/technology or its known aliases cleanly on token boundaries."""
    return any(contains_term(text_lower, v) for v in skill_variants(skill))


def canonical_skill_key(skill: str) -> str:
    """Return a stable deduplication key uniting known aliases and version suffixes."""
    raw = re.sub(r"\s+", " ", (skill or "").strip().lower())
    stripped = strip_tech_version(raw)
    for group in _SKILL_ALIAS_GROUPS:
        if raw in group or stripped in group:
            return group[0]
    return stripped or raw


# Backwards-compatible internal aliases
_strip_tech_version = strip_tech_version
_skill_variants = skill_variants
_contains_term = contains_term
_skill_matches_text = skill_matches_text


def _verified_skill_variants(profile: Profile) -> set[str]:
    """Collect canonical skill/tech variants from profile skills and verified project stacks."""
    verified: set[str] = set()
    for skill in profile.skills or []:
        verified.update(_skill_variants(str(skill)))
    for proj in profile.projects or []:
        if not isinstance(proj, dict):
            continue
        for tech in proj.get("tech_stack") or []:
            verified.update(_skill_variants(str(tech)))
    return verified


def verify_grounded_content(
    text: str,
    profile: Profile,
    missing_skills: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Validate generated application text against the candidate's actual Profile.
    Flags:
    - Exaggerated years of experience inconsistent with profile
    - Claiming professional/work experience when only project experience exists
    - Claiming missing/unconfirmed job requirements OR unverified known technologies as possessed skills
    """
    lowered = (text or "").lower()
    verified_skills = [
        skill for skill in (profile.skills or []) if _skill_matches_text(skill, lowered)
    ]
    verified_projects = [
        proj.get("name", "")
        for proj in (profile.projects or [])
        if proj.get("name") and _contains_term(lowered, proj["name"])
    ]

    warnings: List[str] = []
    years_matches = re.findall(
        r"(\d+)\+?\s+years?\s+of\s+(?:professional\s+|work\s+)?experience", lowered
    )
    actual_years = float(getattr(profile, "experience_years", 0.0) or 0.0)
    for yrs_str in years_matches:
        try:
            yrs = int(yrs_str)
            if yrs > max(actual_years + 1, 2) or (
                yrs >= 3
                and (
                    "junior" in (profile.headline or "").lower()
                    or "student" in (profile.summary or "").lower()
                )
            ):
                warnings.append(
                    f"Detected unverified claim of '{yrs} years of experience' inconsistent with profile."
                )
        except ValueError:
            pass

    if not has_verified_work_experience(profile):
        for phrase in (
            "years of professional experience",
            "years of work experience",
            "previous employment",
            "prior corporate experience",
            "employed by ",
            "previously worked at ",
        ):
            if phrase in lowered:
                warnings.append(
                    f"Profile has project/academic background only; phrase '{phrase.strip()}' overstates work history."
                )

    verified_variants = _verified_skill_variants(profile)
    skill_line_blobs: List[str] = []
    in_skills_section = False
    for raw_line in lowered.splitlines():
        line_s = raw_line.strip()
        if line_s.startswith("#"):
            in_skills_section = bool(
                re.match(
                    r"^#{1,3}\s+(?:technical skills|skills|core competencies|technologies)\b",
                    line_s,
                )
            )
            continue
        if re.match(
            r"^\s*[-*]?\s*\*{0,2}(?:technical skills|relevant verified skills|priority verified skills|additional confirmed skills|confirmed skills)\b",
            line_s,
        ) or (
            in_skills_section
            and line_s
            and not any(
                skip_kw in line_s
                for skip_kw in ("unconfirmed", "missing", "do not add", "gap")
            )
        ):
            skill_line_blobs.append(line_s)
    skill_lines_text = "\n".join(skill_line_blobs)

    flagged_terms: set[str] = set()

    def _check_unverified_term(term: str, label: str) -> None:
        variants = _skill_variants(term)
        if not variants or any(v in verified_variants for v in variants):
            return
        canonical_key = variants[0]
        if canonical_key in flagged_terms:
            return
        for v in variants:
            escaped = re.escape(v)
            claim_patterns = (
                rf"(?:proficient|experienced|skilled|expert|certified|worked|built|developed|specialized|strong)\s+(?:with|in|using)\s+{escaped}(?![a-z0-9])",
            )
            if any(re.search(pat, lowered) for pat in claim_patterns) or (
                skill_lines_text and _contains_term(skill_lines_text, v)
            ):
                flagged_terms.add(canonical_key)
                warnings.append(
                    f"Detected unconfirmed {label} '{term}' framed as a verified skill."
                )
                return

    for req in missing_skills or []:
        req_clean = (req or "").strip()
        if req_clean:
            _check_unverified_term(req_clean, "requirement")

    for tech in _HIGH_RISK_TECH_TERMS:
        _check_unverified_term(tech, "technology")

    return {
        "grounded": len(warnings) == 0,
        "verified_skills": verified_skills,
        "verified_projects": verified_projects,
        "warnings": warnings,
    }


def check_cv_not_outdated(
    db: Session, cv_id: Optional[int], user_id: Optional[int] = None
) -> Tuple[bool, str]:
    """
    Safety rule: Never submit an outdated or cross-user CV without checking.
    Returns (is_valid, message).
    """
    if cv_id is None:
        return True, "No external CV file attached."
    q = db.query(CVDocument).filter(CVDocument.id == cv_id)
    if user_id is not None:
        q = q.filter(CVDocument.user_id == user_id)
    cv = q.first()
    if cv is None:
        return False, f"Selected CV #{cv_id} does not exist."
    if cv.is_archived:
        return False, f"Selected CV '{cv.title}' (v{cv.version_number}) is archived and outdated."
    if not cv.is_latest:
        return (
            False,
            f"Selected CV '{cv.title}' (v{cv.version_number}) is outdated because a newer version exists in group '{cv.version_group}'.",
        )
    return True, "Selected CV is current and latest."


def is_auto_action_permitted(
    db: Session,
    rule_name: str,
    compatibility_score: Optional[float] = None,
    source: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Tuple[bool, str]:
    """
    Evaluate whether an automatic action is permitted under the user's explicit
    automation rules and global safety configuration.
    """
    settings = get_settings()

    rule_q = db.query(AutomationRule).filter(AutomationRule.rule_name == rule_name)
    if user_id is not None:
        rule_q = rule_q.filter(AutomationRule.user_id == user_id)
    rule = rule_q.first()

    if rule_name == "auto_submit_applications" and settings.require_application_approval:
        cfg_mode = str((rule.config or {}).get("approval_mode") or "").lower() if rule else ""
        explicit_auto = bool(
            rule
            and rule.enabled
            and not rule.require_approval
            and rule.max_daily_actions > 0
            and (cfg_mode == "auto" or settings.auto_apply_max_per_day > 0)
        )
        if not explicit_auto:
            return False, "Human approval required before submitting applications."

    if rule_name == "auto_send_messages" and settings.require_message_approval:
        if not (rule and rule.enabled and not rule.require_approval):
            return False, "Human approval required before sending external messages."

    if rule is None or not rule.enabled:
        return False, f"Automation rule '{rule_name}' is disabled."

    if rule.require_approval:
        return False, f"Automation rule '{rule_name}' requires manual user approval."

    if compatibility_score is not None and float(compatibility_score) < float(
        rule.min_compatibility_score
    ):
        return (
            False,
            f"Compatibility score {compatibility_score} is below threshold {rule.min_compatibility_score}.",
        )

    if source and rule.allowed_sources and source.lower() not in [
        s.lower() for s in rule.allowed_sources
    ]:
        return False, f"Source '{source}' is not in allowed_sources for '{rule_name}'."

    if rule_name == "auto_submit_applications":
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        sub_q = db.query(Application).filter(
            Application.submitted_at.isnot(None),
            Application.submitted_at >= today_start,
        )
        if user_id is not None:
            sub_q = sub_q.filter(Application.user_id == user_id)
        submitted_today = sub_q.count()
        cap = min(
            rule.max_daily_actions,
            settings.auto_apply_max_per_day or rule.max_daily_actions,
        )
        if settings.auto_apply_max_per_day == 0 or submitted_today >= cap:
            return False, f"Daily auto-submit limit reached ({submitted_today}/{cap})."

    return True, "Permitted by approved automation rule."
