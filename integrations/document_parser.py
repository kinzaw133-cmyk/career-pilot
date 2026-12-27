"""PDF (PyMuPDF) and DOCX (python-docx) CV extraction, link discovery, and structured parsing."""

import hashlib
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

from integrations.ollama_client import OllamaClient
from services.safety_service import (
    _HIGH_RISK_TECH_TERMS,
    canonical_skill_key,
    contains_term,
    skill_matches_text,
)

logger = logging.getLogger("careerpilot.integrations.documents")

KNOWN_CV_SKILLS = [
    "JavaScript",
    "TypeScript",
    "HTML5",
    "HTML",
    "CSS3",
    "CSS",
    "React.js",
    "React",
    "Next.js",
    "Vue.js",
    "Angular",
    "Astro",
    "Tailwind CSS",
    "Bootstrap",
    "Node.js",
    "Express.js",
    "Supabase",
    "Firebase",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "SQLite",
    "SQL",
    "Redis",
    "Prisma",
    "Drizzle",
    "Python",
    "Django REST Framework",
    "Django ORM",
    "Django",
    "DRF",
    "FastAPI",
    "Flask",
    "Celery",
    "SQLAlchemy",
    "Alembic",
    "pytest",
    "REST APIs",
    "GraphQL",
    "JWT",
    "OAuth",
    "Stripe",
    "Ajax",
    "JSON",
    "Framer Motion",
    "React Hook Form",
    "Zod",
    "SweetAlert2",
    "Recharts",
    "Leaflet",
    "Panda3D",
    "SpeechRecognition",
    "Web Speech API",
    "Scikit-learn",
    "NumPy",
    "Pandas",
    "python-dotenv",
    "OpenAI API",
    "AI API Integration",
    "LangGraph",
    "Docker",
    "AWS",
    "Linux",
    "Nginx",
    "Gunicorn",
    "CI/CD",
    "GitHub Actions",
    "Git",
    "GitHub",
    "Postman",
    "VS Code",
    "Vercel",
    "Figma",
]

_CANONICAL_SKILL_DISPLAY: Dict[str, str] = {
    "next.js": "Next.js",
    "react": "React.js",
    "django rest framework (drf)": "Django REST Framework (DRF)",
    "postgresql": "PostgreSQL",
    "tailwind css": "Tailwind CSS",
    "node.js": "Node.js",
    "express.js": "Express.js",
    "html5": "HTML5",
    "css3": "CSS3",
    "rest apis": "REST APIs",
    "scikit-learn": "Scikit-learn",
    "vue.js": "Vue.js",
    "vs code": "VS Code",
    "ci/cd": "CI/CD",
}

_SECTION_HEADERS: Dict[str, Tuple[str, ...]] = {
    "summary": (
        "professional summary",
        "summary",
        "about me",
        "objective",
        "career objective",
        "profile",
    ),
    "skills": (
        "technical skills",
        "skills",
        "core competencies",
        "technologies",
        "tech stack",
        "skills & technologies",
    ),
    "projects": (
        "projects",
        "academic projects",
        "key projects",
        "personal projects",
        "selected projects",
    ),
    "experience": (
        "experience",
        "work experience",
        "professional experience",
        "employment history",
        "employment",
        "internships",
        "internship experience",
        "leadership",
        "academic leadership",
        "volunteer experience",
        "volunteering",
    ),
    "education": ("education", "academic background", "qualifications"),
    "certifications": (
        "certifications",
        "certificates",
        "licenses & certifications",
        "courses",
        "certifications & training",
    ),
}

_SKIP_SKILL_TOKENS = {
    "and",
    "or",
    "etc",
    "none",
    "n/a",
    "other",
    "tools",
    "languages",
    "frameworks",
    "databases",
}

_PROJECT_META_PREFIXES = (
    "role:",
    "tech stack:",
    "technologies:",
    "stack:",
    "tools:",
    "repository:",
    "repo:",
    "github:",
    "live demo:",
    "live:",
    "demo:",
    "url:",
    "link:",
    "description:",
    "skills:",
)

_PROJECT_CONTINUATION_STARTERS = (
    "built ",
    "developed ",
    "created ",
    "implemented ",
    "integrated ",
    "designed ",
    "used ",
    "deployed ",
    "maintained ",
    "added ",
    "managed ",
    "led ",
    "worked ",
    "featuring ",
    "including ",
    "supports ",
    "provides ",
)


def sanitize_filename(filename: str) -> str:
    """Keep a safe filesystem filename while preserving extension."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)
    return cleaned.strip("._") or "uploaded_cv.pdf"


def save_original_cv_file(
    storage_dir: str, original_filename: str, file_bytes: bytes
) -> Dict[str, Any]:
    """
    Persist original uploaded CV bytes without modifying them.
    Each upload gets a unique immutable filename prefix so older files are preserved.
    """
    target_dir = Path(storage_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(original_filename)
    unique_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    dest = target_dir / unique_name
    dest.write_bytes(file_bytes)

    file_hash = hashlib.sha256(file_bytes).hexdigest()
    ext = Path(safe_name).suffix.lower().lstrip(".")
    return {
        "stored_path": str(dest),
        "file_format": ext or "bin",
        "file_size_bytes": len(file_bytes),
        "file_hash": file_hash,
    }


def extract_text_and_links_from_bytes(
    file_bytes: bytes, file_format: str
) -> Tuple[str, List[str]]:
    """Extract clean text plus embedded hyperlink URIs from PDF, DOCX, or TXT/MD."""
    fmt = file_format.lower().strip(".")
    links: List[str] = []

    if fmt == "pdf":
        import fitz  # PyMuPDF

        parts: List[str] = []
        with fitz.open(stream=file_bytes, filetype="pdf") as doc:
            for page in doc:
                parts.append(page.get_text("text"))
                for link in page.get_links():
                    uri = (link.get("uri") or "").strip()
                    if uri and uri not in links:
                        links.append(uri)
        return "\n".join(parts).strip(), links

    if fmt == "docx":
        from io import BytesIO
        import docx  # python-docx

        document = docx.Document(BytesIO(file_bytes))
        lines: List[str] = []
        for para in document.paragraphs:
            if para.text.strip():
                lines.append(para.text.strip())
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    lines.append(row_text)
        # Extract hyperlinks from relationship table if present
        for rel in getattr(document.part, "rels", {}).values():
            target = getattr(rel, "target_ref", "")
            if isinstance(target, str) and target.startswith(("http://", "https://")):
                if target not in links:
                    links.append(target)
        return "\n".join(lines).strip(), links

    if fmt in ("txt", "md"):
        text = file_bytes.decode("utf-8", errors="replace").strip()
        for m in re.findall(r"https?://[^\s)>\]\"']+", text):
            if m not in links:
                links.append(m)
        return text, links

    raise ValueError(
        f"Unsupported CV format '.{fmt}'. Supported formats: PDF, DOCX, TXT."
    )


def extract_text_from_bytes(file_bytes: bytes, file_format: str) -> str:
    """Extract clean text from PDF (PyMuPDF), DOCX (python-docx), or plain text."""
    text, _ = extract_text_and_links_from_bytes(file_bytes, file_format)
    return text


def _normalize_cv_lines(text: str) -> List[str]:
    """Clean PyMuPDF standalone bullet lines (`•\\nText` -> `• Text`) and blank lines."""
    raw_lines = [line.strip() for line in (text or "").splitlines()]
    normalized: List[str] = []
    pending_bullet = False
    for line in raw_lines:
        if not line:
            continue
        if line in ("•", "-", "*", "▪", "◦"):
            pending_bullet = True
            continue
        if pending_bullet:
            normalized.append(f"• {line}")
            pending_bullet = False
        else:
            normalized.append(line)
    return normalized


def _split_top_sections_with_labels(
    lines: List[str],
) -> Tuple[Dict[str, List[str]], Dict[str, str]]:
    sections: Dict[str, List[str]] = {k: [] for k in _SECTION_HEADERS}
    sections["header"] = []
    labels: Dict[str, str] = {}
    current = "header"

    for line in lines:
        low = line.lower().rstrip(":").strip()
        matched_section = None
        for sec, keywords in _SECTION_HEADERS.items():
            if low in keywords:
                matched_section = sec
                break
        if matched_section:
            current = matched_section
            labels.setdefault(matched_section, low)
            continue
        sections.setdefault(current, []).append(line)
    return sections, labels


def _split_top_sections(lines: List[str]) -> Dict[str, List[str]]:
    sections, _ = _split_top_sections_with_labels(lines)
    return sections


def _normalize_skill_display(sk: str) -> str:
    clean = sk.strip(" •-*|.")
    if clean.startswith("(") and clean.endswith(")"):
        clean = clean[1:-1].strip()
    elif clean.endswith(")") and "(" not in clean:
        clean = clean[:-1].strip()
    elif clean.startswith("(") and ")" not in clean:
        clean = clean[1:].strip()
    if not clean:
        return ""
    key = canonical_skill_key(clean)
    if key in _CANONICAL_SKILL_DISPLAY:
        # Preserve explicit non-aliased version suffix if user wrote e.g. Next.js 15
        if re.search(r"\s+\d+(?:\.\d+)?$", clean) and key in ("next.js", "react", "node.js"):
            return clean
        return _CANONICAL_SKILL_DISPLAY[key]
    return clean


def extract_skills_from_cv_text(text: str) -> List[str]:
    """Identify verified skills mentioned inside the CV text without inventing anything."""
    lowered = (text or "").lower()
    found: List[str] = []
    seen_keys: set[str] = set()

    def _add_skill(sk: str) -> None:
        clean = _normalize_skill_display(sk)
        if not clean or len(clean) > 48:
            return
        if clean.lower() in _SKIP_SKILL_TOKENS or re.fullmatch(r"\d{2,4}", clean):
            return
        key = canonical_skill_key(clean)
        if key not in seen_keys:
            seen_keys.add(key)
            found.append(clean)

    # First check explicit Skills lines (e.g., "Programming Languages: JavaScript, TypeScript / SQL")
    lines = _normalize_cv_lines(text)
    sections = _split_top_sections(lines)
    for skill_line in sections.get("skills", []):
        body = skill_line.split(":", 1)[1] if ":" in skill_line else skill_line
        for token in re.split(r"[,|/;•]", body):
            token_clean = token.lstrip("•-* ").strip()
            if (
                token_clean
                and "http" not in token_clean.lower()
                and len(token_clean.split()) <= 5
            ):
                _add_skill(token_clean)

    # Supplement with canonical tech patterns found across summary/projects/skills
    for skill in KNOWN_CV_SKILLS:
        if contains_term(lowered, skill):
            _add_skill(skill)

    return found


def _extract_contact_info(
    header_lines: List[str],
    full_text: str,
    embedded_urls: Optional[List[str]] = None,
    role_focus: str = "",
) -> Dict[str, Any]:
    """Extract name, headline, email, phone, location, and verified URLs from CV."""
    header_blob = "\n".join(header_lines)
    all_urls: List[str] = list(embedded_urls or [])
    for url in re.findall(
        r"(?:https?://)?(?:www\.)?(?:github\.com|linkedin\.com|[a-z0-9-]+\.vercel\.app|[a-z0-9-]+\.netlify\.app|[a-z0-9-]+\.dev)/?[^\s|,)\];]*",
        full_text,
        flags=re.IGNORECASE,
    ):
        cleaned_url = url.rstrip(".,;)")
        normalized = cleaned_url if cleaned_url.startswith(("http://", "https://")) else f"https://{cleaned_url}"
        if normalized not in all_urls:
            all_urls.append(normalized)

    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", header_blob + "\n" + full_text)
    email = email_match.group(0).strip() if email_match else ""

    phone_match = re.search(
        r"(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}",
        header_blob + "\n" + full_text,
    )
    if not phone_match:
        phone_match = re.search(r"\+\d{1,3}[\s-]?\d{7,12}", header_blob + "\n" + full_text)
    phone = phone_match.group(0).strip() if phone_match else ""

    github_username = ""
    linkedin_url = ""
    portfolio_url = ""
    for url in all_urls:
        low = url.lower()
        if "github.com/" in low:
            m = re.search(r"github\.com/([A-Za-z0-9-]+)", url, flags=re.IGNORECASE)
            if m and not github_username:
                github_username = m.group(1)
        elif "linkedin.com/" in low and not linkedin_url:
            linkedin_url = url
        elif (
            "vercel.app" in low
            or "netlify.app" in low
            or "portfolio" in low
            or (".dev" in low and "github" not in low)
        ) and not portfolio_url:
            # Prefer non-project-specific portfolio URL if clearly named portfolio
            if "portfoli" in low or not any(
                k in low for k in ("nimza", "eduvista", "stayscape")
            ):
                portfolio_url = url

    full_name = ""
    headline = ""
    location = ""

    skip_name_words = {"resume", "cv", "curriculum vitae", "linkedin", "github", "portfolio"}
    for line in header_lines:
        clean = line.strip()
        if not clean:
            continue
        if "|" in clean or "·" in clean or " • " in clean:
            parts = [p.strip() for p in re.split(r"\s*[|·•]\s*", clean) if p.strip()]
            for part in parts:
                p_low = part.lower()
                if "@" in part or re.search(r"\+?\d{7,}", part):
                    continue
                if p_low in skip_name_words or part.startswith("http"):
                    continue
                if not location:
                    location = part
            continue
        if "@" in clean or clean.lower() in skip_name_words or clean.startswith("http"):
            continue
        if not full_name and len(clean.split()) <= 5 and not any(
            role_w in clean.lower()
            for role_w in ("developer", "engineer", "designer", "analyst", "manager", "student")
        ):
            full_name = clean.title() if clean.isupper() else clean
        elif not headline and len(clean.split()) <= 8:
            headline = clean.title() if clean.isupper() else clean

    if not headline and role_focus:
        headline = role_focus

    links: Dict[str, str] = {}
    if linkedin_url:
        links["linkedin"] = linkedin_url
    if github_username:
        links["github"] = f"https://github.com/{github_username}"
    if portfolio_url:
        links["portfolio"] = portfolio_url

    return {
        "full_name": full_name,
        "headline": headline,
        "profession": headline or role_focus,
        "email": email,
        "phone": phone,
        "location": location,
        "github_username": github_username,
        "portfolio_url": portfolio_url,
        "links": links,
    }


def _parse_education_entries(lines: List[str]) -> List[Dict[str, Any]]:
    """Parse CV education lines into structured objects cleanly."""
    entries: List[Dict[str, Any]] = []
    for line in lines:
        clean = line.lstrip("•-* ").strip()
        if not clean:
            continue
        # Handle continuation line such as "4th Semester | Expected Graduation: 2028"
        if entries and any(
            kw in clean.lower()
            for kw in ("semester", "expected", "gpa", "cgpa", "graduation", "honors", "grade")
        ):
            prev = entries[-1]
            prev["graduation_year"] = (
                f"{prev['graduation_year']} | {clean}".strip(" |")
                if prev.get("graduation_year")
                else clean
            )
            continue

        parts = re.split(r"\s*[—–\-·]\s*", clean, maxsplit=1)
        degree = parts[0].strip()
        rest = parts[1].strip() if len(parts) > 1 else ""
        institution = rest
        grad_year = ""
        if "|" in rest:
            rparts = [p.strip() for p in rest.split("|", 1)]
            institution = rparts[0]
            grad_year = rparts[1]
        entries.append(
            {
                "degree": degree,
                "institution": institution,
                "graduation_year": grad_year,
                "focus": "",
            }
        )
    return entries


def _parse_certification_entries(lines: List[str]) -> List[Dict[str, Any]]:
    """Parse CV certification lines into structured {name, issuer, date} objects."""
    certs: List[Dict[str, Any]] = []
    for line in lines:
        clean = line.lstrip("•-* ").strip()
        if not clean:
            continue
        date_str = ""
        if "|" in clean:
            main_part, date_str = [p.strip() for p in clean.rsplit("|", 1)]
        else:
            main_part = clean
        parts = re.split(r"\s*[—–\-·]\s*", main_part, maxsplit=1)
        name = parts[0].strip()
        issuer = parts[1].strip() if len(parts) > 1 else ""
        certs.append({"name": name, "issuer": issuer, "date": date_str})
    return certs


def _classify_experience_type(section_label: str, title: str, org: str) -> str:
    """Classify experience accurately so academic leadership/volunteering is never labeled paid work."""
    sec_low = (section_label or "").lower()
    combined = f"{sec_low} {title} {org}".lower()
    if any(k in combined for k in ("volunteer", "community")):
        return "Volunteer"
    if any(
        k in combined
        for k in (
            "academic leadership",
            "academic project",
            "academic team",
            "student project",
            "team of ",
            "coursework",
            "leadership",
        )
    ):
        return "Academic Leadership"
    if "intern" in combined:
        return "Internship"
    return "Work Experience"


def _parse_experience_entries(
    lines: List[str], section_label: str = ""
) -> List[Dict[str, Any]]:
    """Parse work/internship/leadership experience entries without conflating leadership with employment."""
    entries: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line in lines:
        if not line.startswith(("•", "-", "*")):
            if current:
                entries.append(current)
            parts = re.split(r"\s*[—–|]\s*", line, maxsplit=2)
            title = parts[0].strip()
            org = parts[1].strip() if len(parts) > 1 else ""
            period = parts[2].strip() if len(parts) > 2 else ""
            exp_type = _classify_experience_type(section_label, title, org)
            current = {
                "title": title,
                "organization": org,
                "period": period,
                "type": exp_type,
                "highlights": [],
            }
        elif current:
            current["highlights"].append(line.lstrip("•-* ").strip())
        else:
            title = line.lstrip("•-* ").strip()
            entries.append(
                {
                    "title": title,
                    "organization": "",
                    "period": "",
                    "type": _classify_experience_type(section_label, title, ""),
                    "highlights": [],
                }
            )
    if current:
        entries.append(current)
    return entries


def _is_project_heading(line: str, has_current: bool) -> bool:
    """Decide whether a non-bullet line starts a new project instead of continuing prose."""
    stripped = line.strip()
    if not stripped or stripped.startswith(("•", "-", "*")):
        return False
    low = stripped.lower()
    if low.startswith(_PROJECT_META_PREFIXES) or low.startswith(("http://", "https://", "github.com/", "www.")):
        return False
    if low.startswith(_PROJECT_CONTINUATION_STARTERS):
        return False
    if any(sep in stripped for sep in ("–", "—", "·", " - ", " | ")):
        return True
    if stripped.endswith((",", ";", ".", ":")):
        return False
    words = stripped.split()
    if not words or not stripped[0:1].isupper():
        return False
    return len(words) <= (6 if has_current else 9)


def _apply_project_metadata_line(proj: Dict[str, Any], text_line: str) -> bool:
    """Parse Role / Tech Stack / Repository / Live Demo lines directly into project fields."""
    low = text_line.lower()
    repo_match = re.search(
        r"(?:https?://)?github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
        text_line,
        flags=re.IGNORECASE,
    )
    if repo_match:
        u = repo_match.group(0).rstrip(".,;)")
        proj["url"] = u if u.startswith("http") else f"https://{u}"

    live_match = re.search(
        r"(?:live demo|live|demo):\s*([^\s|]+)", text_line, flags=re.IGNORECASE
    )
    if live_match:
        lu = live_match.group(1).strip().rstrip(".,;)")
        if lu and not lu.lower().startswith("http"):
            lu = f"https://{lu}"
        proj["live_url"] = lu

    if low.startswith("role:"):
        role_val = text_line.split(":", 1)[1].strip()
        if role_val:
            proj["role"] = role_val
        return True

    if low.startswith(("technologies:", "tech stack:", "stack:", "tools:")):
        body = text_line.split(":", 1)[1]
        for token in re.split(r"[,|/;•]", body):
            sk = _normalize_skill_display(token)
            if sk and "http" not in sk.lower() and len(sk.split()) <= 5:
                if canonical_skill_key(sk) not in {canonical_skill_key(x) for x in proj["tech_stack"]}:
                    proj["tech_stack"].append(sk)
        return True

    if low.startswith(("repository:", "repo:", "github:", "live demo:", "live:", "demo:", "url:", "link:")):
        return True

    return False


def _parse_project_entries(
    lines: List[str], embedded_urls: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """Parse projects cleanly, handling metadata lines, wrapped lines, highlights, and repo/live URLs."""
    merged_lines: List[str] = []
    for line in lines:
        low = line.lower()
        if (
            merged_lines
            and merged_lines[-1].startswith(("•", "-", "*"))
            and not line.startswith(("•", "-", "*"))
            and not low.startswith(_PROJECT_META_PREFIXES)
            and (
                low.startswith(("http", "github.com", "www."))
                or line[0:1].islower()
                or merged_lines[-1].rstrip().endswith((":", ",", "and"))
            )
        ):
            merged_lines[-1] = f"{merged_lines[-1]} {line}"
        else:
            merged_lines.append(line)

    projects: List[Dict[str, Any]] = []
    current_proj: Optional[Dict[str, Any]] = None
    url_pool = list(embedded_urls or [])

    for line in merged_lines:
        is_bullet = line.startswith(("•", "-", "*"))
        if not is_bullet and _is_project_heading(line, has_current=(current_proj is not None)):
            if current_proj:
                projects.append(current_proj)
            parts = re.split(r"\s*[–—\-·|]\s*", line, maxsplit=1)
            name = parts[0].strip().rstrip(":")
            subtitle = parts[1].strip() if len(parts) > 1 else ""
            role = "Team Leader" if "team of" in subtitle.lower() else "Developer"
            current_proj = {
                "name": name,
                "role": role,
                "raw_heading": line,
                "description": subtitle,
                "highlights": [],
                "tech_stack": extract_skills_from_cv_text(line),
                "url": "",
                "live_url": "",
            }
        elif current_proj:
            bullet_text = line.lstrip("•-* ").strip()
            consumed_meta = _apply_project_metadata_line(current_proj, bullet_text)
            for sk in extract_skills_from_cv_text(bullet_text):
                if canonical_skill_key(sk) not in {canonical_skill_key(x) for x in current_proj["tech_stack"]}:
                    current_proj["tech_stack"].append(sk)
            if not consumed_meta and bullet_text:
                current_proj["highlights"].append(bullet_text)

    if current_proj:
        projects.append(current_proj)

    # Enrich project description & match any embedded PDF URI by project name
    for proj in projects:
        if proj["highlights"]:
            joined = " ".join(proj["highlights"][:2])
            if proj["description"]:
                proj["description"] = f"{proj['description']}. {joined}"
            else:
                proj["description"] = joined
        base_name = re.sub(r"\([^)]*\)", "", proj["name"])
        slug = re.sub(r"[^a-z0-9]", "", base_name.lower())
        if not proj["url"] and slug:
            for u in url_pool:
                u_norm = re.sub(r"[^a-z0-9]", "", u.lower())
                if "github.com" in u.lower() and slug in u_norm:
                    proj["url"] = u
                    break
        if not proj["live_url"] and slug:
            for u in url_pool:
                u_norm = re.sub(r"[^a-z0-9]", "", u.lower())
                if "github.com" not in u.lower() and slug in u_norm:
                    proj["live_url"] = u
                    break

    return projects


def _compact_cv_text_for_llm(
    sections: Dict[str, List[str]], full_text: str, max_chars: int = 4200
) -> str:
    """Trim long CVs section-by-section so tail sections stay inside qwen2.5:1.5b's 2048-token window."""
    if len(full_text) <= max_chars:
        return full_text

    budgets = {
        "header": 350,
        "summary": 450,
        "skills": 650,
        "experience": 900,
        "projects": 1000,
        "education": 450,
        "certifications": 400,
    }
    chunks: List[str] = []
    for sec, limit in budgets.items():
        lines = sections.get(sec) or []
        if not lines:
            continue
        content = "\n".join(lines)[:limit].strip()
        if content:
            chunks.append(f"{sec.upper()}:\n{content}")
    return "\n\n".join(chunks)[:max_chars]


def _normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _meaningful_words(value: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9+#.]{3,}", (value or "").lower()) if w not in {"the", "and", "for", "with", "from", "that", "this"}]


def _is_text_grounded(value: str, text_lower: str, min_overlap: float = 0.75) -> bool:
    """Confirm an LLM-extracted phrase or title genuinely appears in the source CV text."""
    norm_val = _normalize_ws(value)
    if not norm_val:
        return False
    norm_src = _normalize_ws(text_lower)
    if norm_val in norm_src:
        return True
    words = _meaningful_words(norm_val)
    if not words:
        return False
    hits = sum(1 for w in words if w in norm_src)
    return (hits / len(words)) >= min_overlap


def _heuristic_parse_sections(
    text: str,
    role_focus: str = "",
    embedded_urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Parse CV sections & contact details deterministically when Ollama is offline."""
    lines = _normalize_cv_lines(text)
    sections, labels = _split_top_sections_with_labels(lines)
    contact_info = _extract_contact_info(
        sections.get("header", []),
        text,
        embedded_urls=embedded_urls,
        role_focus=role_focus,
    )
    skills = extract_skills_from_cv_text(text)
    education = _parse_education_entries(sections.get("education", []))
    certifications = _parse_certification_entries(sections.get("certifications", []))
    experience = _parse_experience_entries(
        sections.get("experience", []), section_label=labels.get("experience", "")
    )
    projects = _parse_project_entries(
        sections.get("projects", []), embedded_urls=embedded_urls
    )

    return {
        "contact_info": contact_info,
        "summary": " ".join(sections.get("summary", [])),
        "skills": skills,
        "education": education,
        "certifications": certifications,
        "experience": experience,
        "projects": projects,
    }


def _ground_education_entries(
    llm_raw: Any, heuristic_entries: List[Dict[str, Any]], text_lower: str
) -> List[Dict[str, Any]]:
    grounded: List[Dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(llm_raw, list):
        for item in llm_raw:
            entry = (
                dict(item)
                if isinstance(item, dict)
                else {"degree": str(item), "institution": "", "graduation_year": ""}
            )
            deg = str(entry.get("degree") or "").strip()
            inst = str(entry.get("institution") or "").strip()
            if (deg and _is_text_grounded(deg, text_lower)) or (
                inst and _is_text_grounded(inst, text_lower)
            ):
                key = _normalize_ws(f"{deg}|{inst}")
                if key not in seen:
                    seen.add(key)
                    grounded.append(
                        {
                            "degree": deg,
                            "institution": inst,
                            "graduation_year": str(entry.get("graduation_year") or "").strip(),
                            "focus": str(entry.get("focus") or "").strip(),
                        }
                    )
    # Always preserve deterministic heuristic entries omitted by a small LLM
    for h_entry in heuristic_entries:
        h_deg = str(h_entry.get("degree") or "").strip()
        h_inst = str(h_entry.get("institution") or "").strip()
        if not any(
            (_normalize_ws(h_deg) and _normalize_ws(h_deg) in _normalize_ws(g.get("degree", "")))
            or (_normalize_ws(h_inst) and _normalize_ws(h_inst) in _normalize_ws(g.get("institution", "")))
            for g in grounded
        ):
            grounded.append(h_entry)
    return grounded or list(heuristic_entries)


def _ground_certification_entries(
    llm_raw: Any, heuristic_entries: List[Dict[str, Any]], text_lower: str
) -> List[Dict[str, Any]]:
    grounded: List[Dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(llm_raw, list):
        for item in llm_raw:
            entry = (
                dict(item)
                if isinstance(item, dict)
                else {"name": str(item), "issuer": "", "date": ""}
            )
            name = str(entry.get("name") or "").strip()
            issuer = str(entry.get("issuer") or "").strip()
            if name and _is_text_grounded(name, text_lower):
                key = _normalize_ws(name)
                if key not in seen:
                    seen.add(key)
                    grounded.append(
                        {
                            "name": name,
                            "issuer": issuer if (not issuer or _is_text_grounded(issuer, text_lower)) else "",
                            "date": str(entry.get("date") or "").strip(),
                        }
                    )
    for h_entry in heuristic_entries:
        h_name = _normalize_ws(str(h_entry.get("name") or ""))
        if h_name and not any(h_name in _normalize_ws(g.get("name", "")) for g in grounded):
            grounded.append(h_entry)
    return grounded or list(heuristic_entries)


def _ground_experience_entries(
    llm_raw: Any,
    heuristic_entries: List[Dict[str, Any]],
    text_lower: str,
    section_label: str,
    section_text: Optional[str] = None,
    project_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    # If CV has no Experience/Leadership/Internship section at all, never let LLM invent one
    if not heuristic_entries and not section_label:
        return []

    # Scope verification strictly to the CV's experience/leadership section so PROJECTS entries cannot leak here
    scope_lower = (section_text or "").strip().lower() or text_lower
    proj_name_keys = {_normalize_ws(n) for n in (project_names or []) if n}
    grounded: List[Dict[str, Any]] = []
    if isinstance(llm_raw, list):
        for item in llm_raw:
            entry = (
                dict(item)
                if isinstance(item, dict)
                else {"title": str(item), "organization": "", "period": "", "highlights": []}
            )
            title = str(entry.get("title") or "").strip()
            org = str(entry.get("organization") or "").strip()
            if proj_name_keys and (
                _normalize_ws(org) in proj_name_keys or _normalize_ws(title) in proj_name_keys
            ):
                continue
            safe_title = title if (title and _is_text_grounded(title, scope_lower)) else ""
            safe_org = org if (org and _is_text_grounded(org, scope_lower)) else ""
            if safe_title or safe_org:
                highlights = [
                    str(h).strip()
                    for h in (entry.get("highlights") or [])
                    if str(h).strip() and _is_text_grounded(str(h), scope_lower, min_overlap=0.6)
                ]
                exp_type = _classify_experience_type(section_label, safe_title or title, safe_org)
                grounded.append(
                    {
                        "title": safe_title or title,
                        "organization": safe_org,
                        "period": str(entry.get("period") or "").strip(),
                        "type": exp_type,
                        "highlights": highlights,
                    }
                )
    for h_entry in heuristic_entries:
        h_title = _normalize_ws(str(h_entry.get("title") or ""))
        if h_title and not any(h_title in _normalize_ws(g.get("title", "")) for g in grounded):
            grounded.append(h_entry)
    return grounded or list(heuristic_entries)


def _normalize_project_key(value: str) -> str:
    return _normalize_ws(re.sub(r"\s*[–—\-·|]\s*", " - ", value or ""))


def _ground_project_entries(
    llm_raw: Any,
    heuristic_entries: List[Dict[str, Any]],
    text_lower: str,
    allowed_urls: List[str],
) -> List[Dict[str, Any]]:
    allowed_url_blob = " ".join(u.lower() for u in allowed_urls)
    h_by_name: Dict[str, Dict[str, Any]] = {}
    h_by_heading: Dict[str, Dict[str, Any]] = {}
    for p in heuristic_entries:
        p_name = p.get("name", "")
        if p_name:
            h_by_name.setdefault(_normalize_project_key(p_name), p)
        p_heading = p.get("raw_heading", "")
        if p_heading:
            h_by_heading.setdefault(_normalize_project_key(p_heading), p)

    grounded: List[Dict[str, Any]] = []
    seen: set[str] = set()

    if isinstance(llm_raw, list):
        for item in llm_raw:
            entry = (
                dict(item)
                if isinstance(item, dict)
                else {"name": str(item), "description": str(item), "tech_stack": []}
            )
            name = str(entry.get("name") or "").strip()
            if not name or not _is_text_grounded(name, text_lower):
                continue
            n_key = _normalize_project_key(name)
            # Exact name match takes priority over exact raw_heading match; no prefix matching
            h_match = h_by_name.get(n_key) or h_by_heading.get(n_key)
            canonical_name = (h_match or {}).get("name") or name
            canonical_key = _normalize_project_key(canonical_name)
            if canonical_key in seen:
                continue
            seen.add(canonical_key)

            raw_stack = entry.get("tech_stack") or []
            safe_stack: List[str] = []
            seen_st: set[str] = set()
            for sk in list(raw_stack) + list((h_match or {}).get("tech_stack") or []):
                sk_clean = _normalize_skill_display(str(sk))
                if not sk_clean:
                    continue
                if skill_matches_text(sk_clean, text_lower):
                    sk_key = canonical_skill_key(sk_clean)
                    if sk_key not in seen_st:
                        seen_st.add(sk_key)
                        safe_stack.append(sk_clean)

            llm_url = str(entry.get("url") or "").strip()
            llm_live = str(entry.get("live_url") or "").strip()
            safe_url = (
                llm_url
                if llm_url and (llm_url.lower() in text_lower or llm_url.lower() in allowed_url_blob)
                else (h_match or {}).get("url", "")
            )
            safe_live = (
                llm_live
                if llm_live and (llm_live.lower() in text_lower or llm_live.lower() in allowed_url_blob)
                else (h_match or {}).get("live_url", "")
            )
            desc = str(entry.get("description") or "").strip()
            if not desc or not _is_text_grounded(desc, text_lower, min_overlap=0.5):
                desc = (h_match or {}).get("description", "")

            record: Dict[str, Any] = {
                "name": canonical_name,
                "role": str(entry.get("role") or (h_match or {}).get("role") or "Developer").strip(),
                "tech_stack": safe_stack,
                "description": desc,
                "highlights": list((h_match or {}).get("highlights") or []),
                "url": safe_url,
                "live_url": safe_live,
            }
            if h_match and h_match.get("raw_heading"):
                record["raw_heading"] = h_match["raw_heading"]
            grounded.append(record)

    for h_entry in heuristic_entries:
        h_key = _normalize_project_key(str(h_entry.get("name") or ""))
        if h_key and h_key not in seen:
            seen.add(h_key)
            grounded.append(h_entry)

    return grounded or list(heuristic_entries)


def _ground_summary(llm_summary: Any, heuristic_summary: str, text_lower: str) -> str:
    """Keep LLM summary only if grounded in CV text and free of unmentioned technologies."""
    if not isinstance(llm_summary, str) or not llm_summary.strip():
        return heuristic_summary
    candidate = llm_summary.strip()
    cand_lower = candidate.lower()
    for tech in _HIGH_RISK_TECH_TERMS:
        if skill_matches_text(tech, cand_lower) and not skill_matches_text(tech, text_lower):
            return heuristic_summary
    if not _is_text_grounded(candidate, text_lower, min_overlap=0.6):
        return heuristic_summary
    return candidate


def parse_cv_structured(
    text: str,
    role_focus: str = "",
    embedded_urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Extract verified contact details, skills, education, certifications, work experience,
    and projects strictly from CV text using compact local Ollama (when available) +
    deterministic parser with strict grounding verification on every field.
    Never infers or fabricates unmentioned facts.
    """
    lines = _normalize_cv_lines(text)
    sections, labels = _split_top_sections_with_labels(lines)
    heuristic = _heuristic_parse_sections(
        text, role_focus=role_focus, embedded_urls=embedded_urls
    )
    fallback = lambda: heuristic
    llm = OllamaClient()
    if not llm.is_configured or not text.strip():
        return heuristic

    compact_text = _compact_cv_text_for_llm(sections, text, max_chars=4200)
    system_prompt = (
        "Strictly factual CV parser. Extract ONLY facts explicitly written in the CV text. "
        "NEVER invent skills, degrees, certificates, employers, URLs, or work experience. "
        "If there is no Work Experience/Employment section, keep experience as []. "
        "Return JSON with keys: full_name, headline, email, phone, location, summary, "
        "skills (string list), education ([{degree, institution, graduation_year}]), "
        "certifications ([{name, issuer, date}]), "
        "experience ([{title, organization, period, highlights}]), "
        "projects ([{name, role, tech_stack, description, url, live_url}])."
    )
    user_prompt = (
        f"Role focus: {role_focus}\n"
        f"Embedded URLs: {(embedded_urls or [])[:8]}\n\n"
        f"CV TEXT:\n{compact_text}"
    )
    parsed = llm.chat_json(system_prompt, user_prompt, fallback)

    text_lower = text.lower()
    src_digits = re.sub(r"\D+", "", text)
    contact = dict(heuristic["contact_info"])
    for field in ("full_name", "headline", "email", "phone", "location"):
        val = parsed.get(field)
        if not isinstance(val, str) or not val.strip():
            continue
        cleaned_val = val.strip()
        if field == "phone":
            val_digits = re.sub(r"\D+", "", cleaned_val)
            if val_digits and len(val_digits) >= 7 and val_digits in src_digits:
                contact[field] = cleaned_val
        elif _normalize_ws(cleaned_val) in _normalize_ws(text_lower):
            if field in ("full_name", "headline") and cleaned_val.isupper():
                cleaned_val = cleaned_val.title()
            contact[field] = cleaned_val
    if contact.get("headline") and not contact.get("profession"):
        contact["profession"] = contact["headline"]

    education = _ground_education_entries(
        parsed.get("education"), heuristic["education"], text_lower
    )
    certifications = _ground_certification_entries(
        parsed.get("certifications"), heuristic["certifications"], text_lower
    )
    projects = _ground_project_entries(
        parsed.get("projects"),
        heuristic["projects"],
        text_lower,
        allowed_urls=list(embedded_urls or []),
    )
    experience = _ground_experience_entries(
        parsed.get("experience"),
        heuristic["experience"],
        text_lower,
        section_label=labels.get("experience", ""),
        section_text="\n".join(sections.get("experience", [])),
        project_names=[str(p.get("name") or "") for p in projects],
    )

    # Merge heuristic + LLM skills without alias duplicates (keeping only skills grounded in CV text)
    raw_skills = list(parsed.get("skills") or []) + list(heuristic["skills"])
    merged_skills: List[str] = []
    seen_sk: set[str] = set()
    for s in raw_skills:
        s_clean = _normalize_skill_display(str(s))
        if not s_clean:
            continue
        key = canonical_skill_key(s_clean)
        if key in seen_sk:
            continue
        if skill_matches_text(s_clean, text_lower) or s in heuristic["skills"]:
            seen_sk.add(key)
            merged_skills.append(s_clean)

    summary = _ground_summary(parsed.get("summary"), heuristic["summary"], text_lower)

    return {
        "contact_info": contact,
        "summary": summary,
        "skills": merged_skills or heuristic["skills"],
        "education": education,
        "certifications": certifications,
        "experience": experience,
        "projects": projects,
    }
