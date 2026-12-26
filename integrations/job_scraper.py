"""Job discovery and BeautifulSoup4 HTML extraction from permitted sources."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from bs4 import BeautifulSoup
import httpx

from config.settings import get_settings
from integrations.browser_automation import (
    PermittedBrowserAutomation,
    contains_anti_bot_gate,
    is_url_permitted_by_robots,
)

logger = logging.getLogger("careerpilot.integrations.scraper")

KNOWN_TECH_KEYWORDS = [
    "JavaScript",
    "TypeScript",
    "React",
    "Next.js",
    "Python",
    "FastAPI",
    "Django",
    "Tailwind CSS",
    "Supabase",
    "PostgreSQL",
    "REST APIs",
    "REST API",
    "SQL",
    "Git",
    "Docker",
    "HTML",
    "CSS",
    "Node.js",
    "SQLAlchemy",
]


DEFAULT_TARGET_ROLES: tuple[str, ...] = (
    "Junior Full-Stack Developer",
    "Full-Stack Developer",
    "Frontend Developer",
    "Python Developer",
    "Django Developer",
    "Software Engineer Intern",
    "AI Application Developer",
)

_EXPIRED_SIGNATURES = (
    "no longer accepting applications",
    "position has been filled",
    "this job has expired",
    "job closed",
    "listing expired",
    "application closed",
)

_WORLDWIDE_KEYWORDS = (
    "worldwide",
    "anywhere",
    "global",
    "all countries",
    "remote worldwide",
    "work from anywhere",
    "international",
)


def sanitize_untrusted_text(text: str, max_chars: int = 8000) -> str:
    """Strip unsafe markup/control characters from untrusted job descriptions or emails."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_chars]


def clean_html_text(html_fragment: str) -> str:
    """Extract clean readable text from HTML using BeautifulSoup4."""
    if not html_fragment:
        return ""
    soup = BeautifulSoup(html_fragment, "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "object", "embed"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    return sanitize_untrusted_text(text, max_chars=20000)


def is_worldwide_remote(location: str, description: str = "") -> bool:
    """Return True if posting explicitly accepts worldwide/anywhere remote candidates."""
    blob = f"{location or ''} {(description or '')[:400]}".lower()
    if any(k in blob for k in _WORLDWIDE_KEYWORDS):
        return True
    loc_clean = (location or "").strip().lower()
    return loc_clean in ("remote", "remote only", "fully remote", "anywhere")


def is_expired_listing(item: Dict[str, Any], max_age_days: int = 45) -> bool:
    """Detect closed or expired job postings before inserting into the database."""
    text = f"{item.get('title', '')} {item.get('description', '')}".lower()
    if any(sig in text for sig in _EXPIRED_SIGNATURES):
        return True

    now = datetime.now(timezone.utc)
    deadline_raw = item.get("deadline_at")
    if isinstance(deadline_raw, str) and deadline_raw.strip():
        try:
            dl = datetime.fromisoformat(deadline_raw.replace("Z", "+00:00"))
            if dl.tzinfo is None:
                dl = dl.replace(tzinfo=timezone.utc)
            if dl < now:
                return True
        except ValueError:
            pass

    posted_raw = item.get("posted_at") or item.get("publication_date")
    if isinstance(posted_raw, str) and posted_raw.strip():
        try:
            dt = datetime.fromisoformat(posted_raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if (now - dt).days > max_age_days:
                return True
        except ValueError:
            pass
    return False


def extract_skills_from_text(text: str) -> List[str]:
    """Identify matching technical stack keywords from job text."""
    lowered = (text or "").lower()
    found: List[str] = []
    for kw in KNOWN_TECH_KEYWORDS:
        pattern = rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])"
        if re.search(pattern, lowered):
            normalized = "REST APIs" if kw == "REST API" else kw
            if normalized not in found:
                found.append(normalized)
    return found


def infer_experience_level(title: str, description: str) -> str:
    """Infer role seniority cleanly from title and description."""
    combined = f"{title} {description}".lower()
    if any(k in combined for k in ("senior", "staff", "principal", "lead architect", "8+ years", "5+ years")):
        return "senior"
    if any(k in combined for k in ("intern", "internship")):
        return "intern"
    if any(k in combined for k in ("associate",)):
        return "associate"
    if any(k in combined for k in ("junior", "entry-level", "entry level", "graduate", "new grad")):
        return "junior"
    return "mid-or-unspecified"


def extract_job_from_html(html: str, url: str = "") -> Dict[str, Any]:
    """Extract structured job fields from an HTML job posting page using BeautifulSoup4."""
    soup = BeautifulSoup(html, "html.parser")

    # Prefer schema.org JobPosting JSON-LD when available
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            payload = json.loads(script.string or "{}")
            items = payload if isinstance(payload, list) else [payload]
            for item in items:
                if isinstance(item, dict) and item.get("@type") == "JobPosting":
                    desc = clean_html_text(item.get("description", ""))
                    title = item.get("title", "Software Developer")
                    org = item.get("hiringOrganization", {})
                    company = org.get("name", "Unknown Company") if isinstance(org, dict) else "Unknown Company"
                    loc_type = item.get("jobLocationType", "")
                    remote_type = "remote" if "telecommute" in str(loc_type).lower() or "remote" in desc.lower() else "unknown"
                    return {
                        "external_id": item.get("identifier", {}).get("value") if isinstance(item.get("identifier"), dict) else None,
                        "source": "custom_url",
                        "source_url": url,
                        "title": title,
                        "company": company,
                        "location": "Remote" if remote_type == "remote" else "See posting",
                        "remote_type": remote_type,
                        "experience_level": infer_experience_level(title, desc),
                        "description": desc,
                        "skills_required": extract_skills_from_text(f"{title} {desc}"),
                        "requirements": [],
                    }
        except Exception:
            continue

    h1 = soup.find("h1")
    page_title = soup.title.get_text(strip=True) if soup.title else ""
    title = h1.get_text(" ", strip=True) if h1 else (page_title or "Software Developer")

    company_meta = soup.find("meta", attrs={"property": "og:site_name"})
    company = company_meta.get("content", "").strip() if company_meta else ""
    if not company:
        company = "External Company"

    main_el = soup.find("main") or soup.find("article") or soup.body
    desc = clean_html_text(str(main_el)) if main_el else clean_html_text(html)
    remote_type = "remote" if "remote" in f"{title} {desc}".lower() else "unknown"

    return {
        "source": "custom_url",
        "source_url": url,
        "title": title[:200],
        "company": company[:150],
        "location": "Remote" if remote_type == "remote" else "Unspecified",
        "remote_type": remote_type,
        "experience_level": infer_experience_level(title, desc),
        "description": desc[:8000],
        "skills_required": extract_skills_from_text(f"{title} {desc}"),
        "requirements": [],
    }


class JobScraper:
    """Discovers jobs from permitted public APIs, sample dataset, and permitted URLs."""

    def __init__(self):
        self.settings = get_settings()
        self.headers = {"User-Agent": self.settings.job_scraper_user_agent}

    def _http_get_with_retry(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: float = 15.0,
        max_attempts: int = 2,
        backoff_seconds: float = 0.4,
    ) -> httpx.Response:
        """Perform an HTTP GET with bounded retry/backoff on transient errors (429/5xx/network)."""
        last_exc: Optional[Exception] = None
        for attempt in range(max_attempts):
            try:
                with httpx.Client(timeout=timeout, headers=self.headers) as client:
                    resp = client.get(url, params=params)
                status_code = getattr(resp, "status_code", 200)
                if status_code in (429, 500, 502, 503, 504) and attempt < max_attempts - 1:
                    time.sleep(backoff_seconds * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < max_attempts - 1:
                    time.sleep(backoff_seconds * (attempt + 1))
                    continue
                raise
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                raise
        assert last_exc is not None
        raise last_exc

    def fetch_sample_jobs(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Load local sample jobs for reliable testing and demo mode."""
        path = Path(self.settings.sample_jobs_path)
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data[:limit]

    def fetch_remotive_jobs(
        self, query: str = "developer", limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Fetch public remote jobs from Remotive API."""
        url = f"https://remotive.com/api/remote-jobs?search={quote_plus(query)}&limit={limit}"
        try:
            resp = self._http_get_with_retry(url, timeout=15.0)
            payload = resp.json()
        except Exception as exc:
            logger.warning("Remotive API request failed: %s", exc)
            return []

        results: List[Dict[str, Any]] = []
        for item in payload.get("jobs", [])[:limit]:
            desc = clean_html_text(item.get("description", ""))
            title = item.get("title", "Developer")
            tags = item.get("tags") or []
            extracted = extract_skills_from_text(f"{title} {desc} {' '.join(tags)}")
            results.append(
                {
                    "external_id": str(item.get("id", "")),
                    "source": "remotive",
                    "source_url": item.get("url", ""),
                    "title": title,
                    "company": item.get("company_name", "Unknown"),
                    "location": item.get("candidate_required_location", "Remote"),
                    "remote_type": "remote",
                    "experience_level": infer_experience_level(title, desc),
                    "employment_type": item.get("job_type", "Full-time"),
                    "salary_range": item.get("salary") or None,
                    "description": sanitize_untrusted_text(desc, max_chars=8000),
                    "skills_required": extracted or tags[:10],
                    "requirements": [],
                    "posted_at": item.get("publication_date") or None,
                    "raw_data": {
                        "category": item.get("category"),
                        "tags": tags,
                        "worldwide_remote": is_worldwide_remote(
                            item.get("candidate_required_location", "Remote"), desc
                        ),
                    },
                }
            )
        return results

    def fetch_arbeitnow_jobs(
        self, query: str = "developer", remote_only: bool = True, limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Fetch public jobs from Arbeitnow API and filter by query/remote."""
        url = "https://www.arbeitnow.com/api/job-board-api"
        try:
            resp = self._http_get_with_retry(url, timeout=15.0)
            payload = resp.json()
        except Exception as exc:
            logger.warning("Arbeitnow API request failed: %s", exc)
            return []

        query_terms = [t.lower() for t in query.split() if len(t) > 2]
        results: List[Dict[str, Any]] = []
        for item in payload.get("data", []):
            is_remote = bool(item.get("remote", False))
            if remote_only and not is_remote:
                continue
            title = item.get("title", "")
            desc = clean_html_text(item.get("description", ""))
            tags = item.get("tags") or []
            haystack = f"{title} {desc} {' '.join(tags)}".lower()
            if query_terms and not any(term in haystack for term in query_terms):
                continue

            results.append(
                {
                    "external_id": str(item.get("slug", "")),
                    "source": "arbeitnow",
                    "source_url": item.get("url", ""),
                    "title": title,
                    "company": item.get("company_name", "Unknown"),
                    "location": item.get("location", "Remote"),
                    "remote_type": "remote" if is_remote else "onsite",
                    "experience_level": infer_experience_level(title, desc),
                    "employment_type": ", ".join(item.get("job_types") or ["Full-time"]),
                    "description": sanitize_untrusted_text(desc, max_chars=8000),
                    "skills_required": extract_skills_from_text(haystack) or tags[:10],
                    "requirements": [],
                    "raw_data": {
                        "tags": tags,
                        "worldwide_remote": is_worldwide_remote(
                            item.get("location", "Remote"), desc
                        ),
                    },
                }
            )
            if len(results) >= limit:
                break
        return results

    def fetch_jobicy_jobs(
        self, query: str = "developer", limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Fetch public worldwide remote jobs from Jobicy API v2 (no key required)."""
        url = "https://jobicy.com/api/v2/remote-jobs"
        params = {"count": max(1, min(limit, 50)), "tag": query.split()[0] if query.strip() else "developer"}
        try:
            resp = self._http_get_with_retry(url, params=params, timeout=15.0)
            payload = resp.json()
        except Exception as exc:
            logger.warning("Jobicy API request failed: %s", exc)
            return []

        results: List[Dict[str, Any]] = []
        for item in (payload.get("jobs") or [])[:limit]:
            title = str(item.get("jobTitle") or "Developer").strip()
            desc = clean_html_text(item.get("jobDescription") or item.get("jobExcerpt") or "")
            loc = str(item.get("jobGeo") or "Worldwide Remote").strip()
            results.append(
                {
                    "external_id": str(item.get("id") or ""),
                    "source": "jobicy",
                    "source_url": str(item.get("url") or "").strip(),
                    "title": title,
                    "company": str(item.get("companyName") or "Unknown").strip(),
                    "location": loc,
                    "remote_type": "remote",
                    "experience_level": infer_experience_level(
                        f"{title} {item.get('jobLevel', '')}", desc
                    ),
                    "employment_type": ", ".join(item.get("jobType") or ["Full-time"]),
                    "salary_range": (
                        f"{item.get('annualSalaryMin')}-{item.get('annualSalaryMax')} {item.get('salaryCurrency', '')}".strip()
                        if item.get("annualSalaryMin")
                        else None
                    ),
                    "description": sanitize_untrusted_text(desc, max_chars=8000),
                    "skills_required": extract_skills_from_text(f"{title} {desc}"),
                    "requirements": [],
                    "posted_at": item.get("pubDate") or None,
                    "raw_data": {
                        "industry": item.get("jobIndustry"),
                        "worldwide_remote": is_worldwide_remote(loc, desc),
                    },
                }
            )
        return results

    def check_listing_active(self, url: str) -> Dict[str, Any]:
        """Lightweight HEAD/GET check to verify whether a saved job listing URL is still open."""
        if not url or not url.startswith(("http://", "https://")):
            return {"active": True, "reason": "no_http_url"}
        if not is_url_permitted_by_robots(url, self.settings.job_scraper_user_agent):
            return {"active": True, "reason": "robots_skip"}
        try:
            with httpx.Client(timeout=10.0, headers=self.headers, follow_redirects=True) as client:
                resp = client.get(url)
            if resp.status_code in (404, 410):
                return {"active": False, "reason": f"HTTP {resp.status_code}"}
            body = clean_html_text(resp.text[:8000]).lower()
            if any(sig in body for sig in _EXPIRED_SIGNATURES):
                return {"active": False, "reason": "expired_text_detected"}
            return {"active": True, "reason": f"HTTP {resp.status_code}"}
        except Exception as exc:
            return {"active": True, "reason": f"network_unchecked: {exc}"}

    def scrape_job_url(self, url: str) -> Dict[str, Any]:
        """Scrape a permitted single job URL with BeautifulSoup4 and Playwright fallback."""
        if not is_url_permitted_by_robots(url, self.settings.job_scraper_user_agent):
            return {"ok": False, "error": f"Blocked by robots.txt: {url}"}

        html = ""
        try:
            with httpx.Client(timeout=15.0, headers=self.headers, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
                html = resp.text
        except Exception as exc:
            logger.info("Static HTTP fetch failed for %s (%s); trying Playwright.", url, exc)

        if html and contains_anti_bot_gate(html):
            return {"ok": False, "error": "Anti-bot/CAPTCHA gate detected; aborted."}

        parsed = extract_job_from_html(html, url=url) if html else {}
        if not parsed.get("description") or len(parsed.get("description", "")) < 120:
            pw = PermittedBrowserAutomation()
            pw_res = pw.fetch_rendered_html(url)
            if not pw_res.get("ok"):
                return {"ok": False, "error": pw_res.get("reason", "Failed to fetch URL")}
            parsed = extract_job_from_html(pw_res["html"], url=url)

        return {"ok": True, "job": parsed}
