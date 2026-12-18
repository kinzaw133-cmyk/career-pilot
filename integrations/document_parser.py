"""PDF (PyMuPDF) and DOCX (python-docx) CV extraction, link discovery, and structured parsing."""

import hashlib
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

from integrations.ollama_client import OllamaClient

logger = logging.getLogger("careerpilot.integrations.documents")

KNOWN_CV_SKILLS = [
    "JavaScript",
    "TypeScript",
    "HTML5",
    "CSS3",
    "React.js",
    "React",
    "Next.js",
    "Astro",
    "Tailwind CSS",
    "Node.js",
    "Express.js",
    "Supabase",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "SQLite",
    "SQL",
    "Redis",
    "Python",
    "Django",
    "Django REST Framework",
    "DRF",
    "FastAPI",
    "Flask",
    "REST APIs",
    "GraphQL",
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
    "Git",
    "GitHub",
    "VS Code",
    "Vercel",
    "Figma",
]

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
        "internships",
        "leadership",
        "academic leadership",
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


def _split_top_sections(lines: List[str]) -> Dict[str, List[str]]:
    sections: Dict[str, List[str]] = {k: [] for k in _SECTION_HEADERS}
    sections["header"] = []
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
            continue
        sections.setdefault(current, []).append(line)
    return sections


def extract_skills_from_cv_text(text: str) -> List[str]:
    """Identify verified skills mentioned inside the CV text without inventing anything."""
    lowered = (text or "").lower()
    found: List[str] = []

    def _add_skill(sk: str) -> None:
        clean = sk.strip(" •-*|.")
        if not clean or len(clean) > 48:
            return
        if clean.lower() == "react":
            clean = "React.js"
        elif clean.upper() == "DRF":
            clean = "Django REST Framework (DRF)"
        if clean.lower() not in {x.lower() for x in found}:
            found.append(clean)

    # First check explicit Skills lines (e.g., "Programming Languages: JavaScript, TypeScript")
    lines = _normalize_cv_lines(text)
    sections = _split_top_sections(lines)
    for skill_line in sections.get("skills", []):
        body = skill_line.split(":", 1)[1] if ":" in skill_line else skill_line
        # Only split on commas/pipes when it looks like a skill list
        for token in re.split(r"[,|]", body):
            token_clean = token.lstrip("•-* ").strip()
            # Filter out obvious URLs or multi-sentence prose
            if (
                token_clean
                and "http" not in token_clean.lower()
                and len(token_clean.split()) <= 5
            ):
                _add_skill(token_clean)

    # Supplement with canonical tech patterns found across summary/projects/skills
    for skill in KNOWN_CV_SKILLS:
        pattern = rf"(?<![a-z0-9]){re.escape(skill.lower())}(?![a-z0-9])"
        if re.search(pattern, lowered):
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
        r"(?:https?://)?(?:www\.)?(?:github\.com|linkedin\.com|[a-z0-9-]+\.vercel\.app|[a-z0-9-]+\.netlify\.app|[a-z0-9-]+\.dev)/?[^\s|,)\]]*",
        full_text,
        flags=re.IGNORECASE,
    ):
        normalized = url if url.startswith(("http://", "https://")) else f"https://{url}"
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

    for line in header_lines:
        clean = line.strip()
        if not clean:
            continue
        if "|" in clean:
            parts = [p.strip() for p in clean.split("|") if p.strip()]
            for part in parts:
                p_low = part.lower()
                if "@" in part or re.search(r"\+?\d{7,}", part):
                    continue
                if p_low in ("linkedin", "github", "portfolio") or part.startswith("http"):
                    continue
                if not location:
                    location = part
            continue
        if "@" in clean or clean.lower() in ("linkedin", "github", "portfolio"):
            continue
        if not full_name and len(clean.split()) <= 5:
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


def _parse_experience_entries(lines: List[str]) -> List[Dict[str, Any]]:
    """Parse work/internship/leadership experience entries without mixing with projects."""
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
            current = {
                "title": title,
                "organization": org,
                "period": period,
                "type": "Work Experience",
                "highlights": [],
            }
        elif current:
            current["highlights"].append(line.lstrip("•-* ").strip())
        else:
            entries.append(
                {
                    "title": line.lstrip("•-* ").strip(),
                    "organization": "",
                    "period": "",
                    "type": "Experience",
                    "highlights": [],
                }
            )
    if current:
        entries.append(current)
    return entries


def _parse_project_entries(
    lines: List[str], embedded_urls: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """Parse projects cleanly, merging wrapped lines and extracting repo/live URLs."""
    # Rejoin line-wrapped URLs or continuation fragments where needed
    merged_lines: List[str] = []
    for line in lines:
        if (
            merged_lines
            and merged_lines[-1].startswith(("•", "-", "*"))
            and not line.startswith(("•", "-", "*"))
            and (
                line.startswith(("http", "github.com", "www."))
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
        if not is_bullet and (
            "–" in line or "—" in line or "·" in line or " - " in line or len(line.split()) <= 9
        ):
            if current_proj:
                projects.append(current_proj)
            parts = re.split(r"\s*[–—\-·]\s*", line, maxsplit=1)
            name = parts[0].strip()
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
            # Check explicit Technologies / Repository / Live demo metadata lines
            low = bullet_text.lower()
            repo_match = re.search(
                r"(?:https?://)?github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
                bullet_text,
                flags=re.IGNORECASE,
            )
            if repo_match:
                u = repo_match.group(0)
                current_proj["url"] = u if u.startswith("http") else f"https://{u}"
            live_match = re.search(
                r"live demo:\s*([^\s|]+)", bullet_text, flags=re.IGNORECASE
            )
            if live_match:
                lu = live_match.group(1).strip()
                current_proj["live_url"] = lu if lu.startswith("http") else f"https://{lu}"

            for sk in extract_skills_from_cv_text(bullet_text):
                if sk not in current_proj["tech_stack"]:
                    current_proj["tech_stack"].append(sk)

            if not (low.startswith("repository:") or low.startswith("technologies:")):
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
        slug = re.sub(r"[^a-z0-9]", "", proj["name"].lower())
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


def _heuristic_parse_sections(
    text: str,
    role_focus: str = "",
    embedded_urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Parse CV sections & contact details deterministically when Ollama is offline."""
    lines = _normalize_cv_lines(text)
    sections = _split_top_sections(lines)
    contact_info = _extract_contact_info(
        sections.get("header", []),
        text,
        embedded_urls=embedded_urls,
        role_focus=role_focus,
    )
    skills = extract_skills_from_cv_text(text)
    education = _parse_education_entries(sections.get("education", []))
    certifications = _parse_certification_entries(sections.get("certifications", []))
    experience = _parse_experience_entries(sections.get("experience", []))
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


def parse_cv_structured(
    text: str,
    role_focus: str = "",
    embedded_urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Extract verified contact details, skills, education, certifications, work experience,
    and projects strictly from CV text using Ollama (when available) + deterministic parser.
    Never infers or fabricates unmentioned facts.
    """
    heuristic = _heuristic_parse_sections(
        text, role_focus=role_focus, embedded_urls=embedded_urls
    )
    fallback = lambda: heuristic
    llm = OllamaClient()
    if not llm.is_configured or not text.strip():
        return heuristic

    system_prompt = (
        "You are a strictly factual CV parser. Extract ONLY facts explicitly written in the CV text. "
        "NEVER fabricate skills, degrees, certificates, employers, or work experience. "
        "Distinguish project work from work experience: if there is no Employment/Work Experience section, "
        "keep experience as an empty list []. Return JSON with keys: "
        "full_name, headline, email, phone, location, summary, skills (list of strings), "
        "education (list of {degree, institution, graduation_year}), "
        "certifications (list of {name, issuer, date}), "
        "experience (list of {title, organization, period, highlights}), "
        "projects (list of {name, role, tech_stack, description, url, live_url})."
    )
    user_prompt = f"Role focus: {role_focus}\nEmbedded URLs: {embedded_urls or []}\n\nCV TEXT:\n{text[:10000]}"
    parsed = llm.chat_json(system_prompt, user_prompt, fallback)

    contact = dict(heuristic["contact_info"])
    for field in ("full_name", "headline", "email", "phone", "location"):
        val = parsed.get(field)
        if isinstance(val, str) and val.strip():
            cleaned_val = val.strip()
            if field in ("full_name", "headline") and cleaned_val.isupper():
                cleaned_val = cleaned_val.title()
            contact[field] = cleaned_val
    if contact.get("headline") and not contact.get("profession"):
        contact["profession"] = contact["headline"]

    # Normalize list shapes cleanly in case an LLM returned strings instead of dicts
    edu_raw = parsed.get("education") or heuristic["education"]
    education = [
        item if isinstance(item, dict) else {"degree": str(item), "institution": "", "graduation_year": ""}
        for item in edu_raw
    ]
    cert_raw = parsed.get("certifications") or heuristic["certifications"]
    certifications = [
        item if isinstance(item, dict) else {"name": str(item), "issuer": "", "date": ""}
        for item in cert_raw
    ]
    exp_raw = parsed.get("experience") if isinstance(parsed.get("experience"), list) else heuristic["experience"]
    experience = [
        item if isinstance(item, dict) else {"title": str(item), "organization": "", "period": "", "highlights": []}
        for item in exp_raw
    ]
    proj_raw = parsed.get("projects") or heuristic["projects"]
    projects = [
        item if isinstance(item, dict) else {"name": str(item), "description": str(item), "tech_stack": []}
        for item in proj_raw
    ]

    # Merge heuristic + LLM skills without duplicates (keeping only skills grounded in text)
    text_lower = text.lower()
    raw_skills = list(parsed.get("skills") or []) + list(heuristic["skills"])
    merged_skills: List[str] = []
    seen_sk = set()
    for s in raw_skills:
        s_clean = str(s).strip()
        if not s_clean:
            continue
        if s_clean.lower() in seen_sk:
            continue
        # Only keep LLM-extracted skills if actually mentioned in CV text
        if s_clean.lower() in text_lower or s_clean in heuristic["skills"]:
            seen_sk.add(s_clean.lower())
            merged_skills.append(s_clean)

    return {
        "contact_info": contact,
        "summary": parsed.get("summary") or heuristic["summary"],
        "skills": merged_skills or heuristic["skills"],
        "education": education,
        "certifications": certifications,
        "experience": experience,
        "projects": projects,
    }
