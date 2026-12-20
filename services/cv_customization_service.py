"""Pure-Python job-category profiles, alias-aware project/skill ranking, and grounding filters."""

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional, Tuple

from database.models import Profile
from services.safety_service import (
    canonical_skill_key,
    contains_term,
    has_verified_work_experience,
    skill_matches_text,
)


@dataclass(frozen=True)
class JobCategoryProfile:
    """Deterministic ranking, framing, and detection rules for a target job category."""

    name: str
    title_keywords: Tuple[str, ...]
    body_keywords: Tuple[str, ...]
    priority_skills: Tuple[str, ...]
    core_project_skills: Tuple[str, ...]
    secondary_project_skills: Tuple[str, ...]
    summary_focus: str


JOB_CATEGORY_PROFILES: Dict[str, JobCategoryProfile] = {
    "Django Developer": JobCategoryProfile(
        name="Django Developer",
        title_keywords=("django", "drf", "django rest"),
        body_keywords=(
            "django",
            "django rest framework",
            "drf",
            "django orm",
            "celery",
            "gunicorn",
            "wsgi",
            "asgi",
            "mtv",
            "python",
            "postgresql",
            "sqlite",
            "rest api",
            "rest apis",
        ),
        priority_skills=(
            "Django",
            "Django REST Framework (DRF)",
            "Django ORM",
            "Python",
            "PostgreSQL",
            "SQLite",
            "REST APIs",
            "Celery",
            "SQLAlchemy",
            "pytest",
            "JWT",
            "OAuth",
            "Redis",
            "Docker",
            "Gunicorn",
            "Nginx",
            "JavaScript",
            "Git",
            "GitHub",
        ),
        core_project_skills=("django", "django rest framework (drf)", "django orm"),
        secondary_project_skills=("python", "postgresql", "sqlite", "rest apis", "celery"),
        summary_focus="Django web applications, REST APIs, and database-backed services",
    ),
    "Python Developer": JobCategoryProfile(
        name="Python Developer",
        title_keywords=("python", "fastapi", "flask"),
        body_keywords=(
            "python",
            "fastapi",
            "flask",
            "django",
            "drf",
            "scikit-learn",
            "numpy",
            "pandas",
            "speechrecognition",
            "openai api",
            "panda3d",
            "sqlalchemy",
            "alembic",
            "pytest",
            "celery",
            "automation",
        ),
        priority_skills=(
            "Python",
            "FastAPI",
            "Flask",
            "Django",
            "Django REST Framework (DRF)",
            "SQLAlchemy",
            "Alembic",
            "pytest",
            "Scikit-learn",
            "NumPy",
            "Pandas",
            "OpenAI API",
            "AI API Integration",
            "SpeechRecognition",
            "Web Speech API",
            "PostgreSQL",
            "SQLite",
            "REST APIs",
            "Git",
            "GitHub",
        ),
        core_project_skills=("python", "fastapi", "flask", "django", "panda3d"),
        secondary_project_skills=(
            "openai api",
            "speechrecognition",
            "scikit-learn",
            "pandas",
            "numpy",
            "sqlite",
            "postgresql",
        ),
        summary_focus="Python applications, backend APIs, automation, and AI integrations",
    ),
    "Full-Stack Developer": JobCategoryProfile(
        name="Full-Stack Developer",
        title_keywords=(
            "full-stack",
            "fullstack",
            "full stack",
            "frontend",
            "front-end",
            "next.js",
            "nextjs",
            "react",
            "web developer",
            "mern",
        ),
        body_keywords=(
            "next.js",
            "nextjs",
            "react",
            "react.js",
            "typescript",
            "javascript",
            "tailwind css",
            "tailwindcss",
            "supabase",
            "node.js",
            "express.js",
            "html5",
            "css3",
            "postgresql",
            "mongodb",
            "framer motion",
            "zod",
            "leaflet",
            "vercel",
        ),
        priority_skills=(
            "Next.js",
            "React.js",
            "TypeScript",
            "JavaScript",
            "Tailwind CSS",
            "Supabase",
            "PostgreSQL",
            "Node.js",
            "Express.js",
            "HTML5",
            "CSS3",
            "MongoDB",
            "REST APIs",
            "Framer Motion",
            "React Hook Form",
            "Zod",
            "Recharts",
            "Leaflet",
            "Django",
            "Python",
            "Git",
            "GitHub",
            "Vercel",
        ),
        core_project_skills=(
            "next.js",
            "react",
            "typescript",
            "supabase",
            "node.js",
            "express.js",
        ),
        secondary_project_skills=(
            "javascript",
            "tailwind css",
            "postgresql",
            "mongodb",
            "html5",
            "css3",
            "vercel",
        ),
        summary_focus="full-stack web applications and responsive user interfaces",
    ),
    "Software Developer": JobCategoryProfile(
        name="Software Developer",
        title_keywords=(),
        body_keywords=(),
        priority_skills=(),
        core_project_skills=(),
        secondary_project_skills=(),
        summary_focus="software applications grounded in verified skills and projects",
    ),
}

AVAILABLE_JOB_CATEGORIES: Tuple[str, ...] = (
    "Full-Stack Developer",
    "Python Developer",
    "Django Developer",
    "Software Developer",
)

_CATEGORY_ALIASES: Dict[str, str] = {
    "full-stack": "Full-Stack Developer",
    "fullstack": "Full-Stack Developer",
    "full stack": "Full-Stack Developer",
    "full-stack developer": "Full-Stack Developer",
    "frontend": "Full-Stack Developer",
    "frontend developer": "Full-Stack Developer",
    "python": "Python Developer",
    "python developer": "Python Developer",
    "django": "Django Developer",
    "django developer": "Django Developer",
    "python / django developer": "Django Developer",
    "python/django developer": "Django Developer",
    "software developer": "Software Developer",
    "software engineer": "Software Developer",
}


def normalize_job_category(value: Optional[str]) -> Optional[str]:
    """Map a user-supplied category string to a canonical supported category name."""
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value.strip().lower())
    if cleaned in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[cleaned]
    for cat in AVAILABLE_JOB_CATEGORIES:
        if cleaned == cat.lower():
            return cat
    return None


def get_category_profile(category: str) -> JobCategoryProfile:
    """Return the JobCategoryProfile config for a canonical or aliased category name."""
    norm = normalize_job_category(category) or "Software Developer"
    return JOB_CATEGORY_PROFILES[norm]


def detect_job_category(
    job_title: str,
    description: str = "",
    skills_required: Optional[List[str]] = None,
    override_category: Optional[str] = None,
) -> str:
    """
    Deterministically detect the best target job category from title, skills, and JD.
    Explicit valid user override always wins.
    """
    override = normalize_job_category(override_category)
    if override:
        return override

    title_low = (job_title or "").lower()
    skills_text = " ".join(str(s) for s in (skills_required or [])).lower()
    body_low = f"{skills_text} {description or ''}".lower()

    best_cat = "Software Developer"
    best_score = 0

    for cat_name in ("Django Developer", "Full-Stack Developer", "Python Developer"):
        cfg = JOB_CATEGORY_PROFILES[cat_name]
        title_hits = sum(1 for kw in cfg.title_keywords if contains_term(title_low, kw))
        body_hits = sum(1 for kw in cfg.body_keywords if contains_term(body_low, kw))
        score = (title_hits * 6) + body_hits

        # Explicit Django mention in title or required skills should specialize over generic Python
        if cat_name == "Django Developer":
            if contains_term(title_low, "django") or contains_term(title_low, "drf"):
                score += 6
            elif contains_term(skills_text, "django") and not any(
                contains_term(title_low, fs_kw)
                for fs_kw in ("full-stack", "fullstack", "full stack", "frontend", "next.js", "react")
            ):
                score += 4

        # Strong Full-Stack title stays Full-Stack even if Python/Django appears as a bonus
        if cat_name == "Full-Stack Developer" and any(
            contains_term(title_low, fs_kw)
            for fs_kw in ("full-stack", "fullstack", "full stack")
        ):
            score += 5

        if score > best_score:
            best_score = score
            best_cat = cat_name

    return best_cat if best_score >= 2 else "Software Developer"


def order_skills_for_job(
    all_skills: List[str],
    matching_skills: List[str],
    category: str,
) -> Tuple[List[str], List[str]]:
    """
    Order verified skills so job-matched skills appear first (sorted by category relevance),
    followed by remaining verified skills without removing any genuine skill.
    """
    cfg = get_category_profile(category)
    cat_rank = {canonical_skill_key(s): idx for idx, s in enumerate(cfg.priority_skills)}
    matched_keys = {canonical_skill_key(s) for s in (matching_skills or []) if s}

    priority_skills: List[str] = []
    additional_skills: List[str] = []
    seen_keys: set[str] = set()

    for skill in all_skills or []:
        clean = str(skill).strip()
        if not clean:
            continue
        key = canonical_skill_key(clean)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        if key in matched_keys:
            priority_skills.append(clean)
        else:
            additional_skills.append(clean)

    # Sort within each bucket by category priority while preserving original relative order as tie-breaker
    priority_skills.sort(key=lambda s: cat_rank.get(canonical_skill_key(s), 999))
    additional_skills.sort(key=lambda s: cat_rank.get(canonical_skill_key(s), 999))

    if not priority_skills and matching_skills:
        profile_keys = {canonical_skill_key(s) for s in (all_skills or [])}
        priority_skills = [
            s for s in matching_skills if canonical_skill_key(s) in profile_keys
        ]

    return priority_skills, additional_skills


def rank_projects_with_category(
    projects: List[Dict[str, Any]],
    repos: List[Any],
    job_text: str,
    required_skills: Optional[List[str]],
    category: str,
) -> List[Dict[str, Any]]:
    """
    Rank ALL verified user projects using alias/version-aware matching and job-category weights.
    Never drops genuine projects; emphasizes matching technologies cleanly.
    """
    cfg = get_category_profile(category)
    core_keys = {canonical_skill_key(k) for k in cfg.core_project_skills}
    secondary_keys = {canonical_skill_key(k) for k in cfg.secondary_project_skills}
    req_keys = {canonical_skill_key(r) for r in (required_skills or []) if r}
    job_lower = (job_text or "").lower()
    repo_by_name = {
        (getattr(r, "repo_name", "") or "").lower(): r for r in (repos or [])
    }

    candidates: List[Tuple[int, int, Dict[str, Any]]] = []
    for orig_idx, proj in enumerate(projects or []):
        if not isinstance(proj, dict):
            continue
        name = str(proj.get("name") or "").strip()
        stack = [str(s).strip() for s in (proj.get("tech_stack") or []) if str(s).strip()]
        desc_raw = str(proj.get("description") or "").strip()
        desc_low = desc_raw.lower()
        highlights = [
            str(h).strip() for h in (proj.get("highlights") or []) if str(h).strip()
        ]

        matched_stack: List[str] = []
        matched_keys: set[str] = set()
        for tech in stack:
            t_key = canonical_skill_key(tech)
            if t_key in matched_keys:
                continue
            if t_key in req_keys or skill_matches_text(tech, job_lower):
                matched_keys.add(t_key)
                matched_stack.append(tech)

        stack_keys = {canonical_skill_key(t) for t in stack}
        score = len(matched_stack) * 3

        # Apply category-specific project weighting so e.g. Django projects outrank Panda3D games
        core_hits = len(stack_keys & core_keys)
        secondary_hits = len(stack_keys & secondary_keys)
        if category == "Django Developer":
            if "django" in stack_keys:
                score += 6
            if "django rest framework (drf)" in stack_keys:
                score += 5
            if "python" in stack_keys and "django" not in stack_keys:
                score += 1  # Keep pure Python projects below Django/DRF projects
            if "panda3d" in stack_keys and not contains_term(job_lower, "panda3d") and not contains_term(job_lower, "game"):
                score -= 2
        elif category == "Full-Stack Developer":
            score += core_hits * 3 + secondary_hits
        elif category == "Python Developer":
            score += core_hits * 3 + secondary_hits

        # Topic bonus when JD explicitly mentions AI / voice / chatbot
        if any(contains_term(job_lower, k) for k in ("ai", "chatbot", "voice", "llm", "openai")):
            if any(k in f"{name} {desc_low}".lower() for k in ("ai", "voice", "chatbot", "openai")):
                score += 3

        matched_repo = repo_by_name.get(name.lower()) or repo_by_name.get(
            name.lower().replace(" ", "-")
        )
        enriched = {
            "name": name,
            "role": str(proj.get("role") or "Developer"),
            "tech_stack": stack,
            "matched_stack": matched_stack,
            "description": desc_raw,
            "highlights": highlights,
            "github_url": (
                getattr(matched_repo, "html_url", "")
                if matched_repo
                else str(proj.get("url") or proj.get("github_url") or "")
            ),
            "live_url": str(
                proj.get("live_url")
                or (getattr(matched_repo, "homepage_url", "") if matched_repo else "")
            ),
            "relevance_score": max(score, 0),
        }
        candidates.append((score, -orig_idx, enriched))

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    ordered = [item[2] for item in candidates]
    for idx, item in enumerate(ordered):
        item["is_priority"] = (idx < 3 and item["relevance_score"] > 0) or (
            idx == 0 and len(ordered) > 0
        )
    return ordered


def build_role_tailored_summary(
    profile: Profile,
    job_title: str,
    category: str,
    priority_skills: List[str],
    top_projects: List[Dict[str, Any]],
) -> str:
    """Build a concise, strictly truthful summary framed for the selected job category."""
    cfg = get_category_profile(category)
    edu_phrase = ""
    if profile.education and isinstance(profile.education[0], dict) and profile.education[0].get("degree"):
        edu_phrase = f" with background in {profile.education[0]['degree']}"

    if has_verified_work_experience(profile):
        exp_phrase = "hands-on experience building"
    else:
        exp_phrase = "practical project experience building"

    skills_list = priority_skills[:6] or list(profile.skills or [])[:6]
    skills_phrase = (
        f" Verified skills include {', '.join(skills_list)}." if skills_list else ""
    )

    proj_names = [p.get("name", "") for p in top_projects[:3] if p.get("name")]
    proj_phrase = (
        f" Relevant projects include {', '.join(proj_names)}." if proj_names else ""
    )

    role_label = category if category != "Software Developer" else (
        getattr(profile, "profession", "") or profile.headline or "Software Developer"
    )
    return (
        f"{role_label}{edu_phrase} bringing {exp_phrase} {cfg.summary_focus} "
        f"aligned with the {job_title} role.{skills_phrase}{proj_phrase}"
    ).strip()


def filter_grounded_suggestions(
    suggestions: Any,
    missing_skills: List[str],
) -> List[str]:
    """
    Drop any LLM suggestion that encourages fabricating/adding unconfirmed skills to the CV.
    Allows honest learning/project-building advice.
    """
    if not isinstance(suggestions, list):
        return []
    missing_clean = [str(m).strip() for m in (missing_skills or []) if str(m).strip()]
    safe: List[str] = []
    forbidden_verbs = (
        "add ",
        "include ",
        "list ",
        "mention ",
        "claim ",
        "put ",
        "insert ",
    )
    honest_exemptions = ("do not add", "don't add", "never add", "build a project", "consider building", "learn ")

    for raw in suggestions:
        tip = str(raw or "").strip()
        if not tip:
            continue
        low = tip.lower()
        is_fabrication_tip = False
        if not any(ex in low for ex in honest_exemptions):
            for ms in missing_clean:
                if contains_term(low, ms) and any(verb in low for verb in forbidden_verbs):
                    is_fabrication_tip = True
                    break
        if not is_fabrication_tip:
            safe.append(tip)
    return safe
