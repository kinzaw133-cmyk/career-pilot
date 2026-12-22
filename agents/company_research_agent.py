"""Company Research Agent: retrieves strictly verified public company details without fabricating claims."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup
import httpx
from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import Job
from integrations.browser_automation import is_url_permitted_by_robots
from integrations.job_scraper import sanitize_untrusted_text
from services.audit_service import log_activity
from services.profile_service import get_active_profile


def _infer_industry(text: str) -> str:
    low = (text or "").lower()
    mapping = [
        ("AI / Machine Learning", ("artificial intelligence", "machine learning", "llm", "genai", "ai platform")),
        ("FinTech / Payments", ("fintech", "payments", "banking", "billing", "invoice")),
        ("EdTech", ("edtech", "education", "learning platform", "students", "courses")),
        ("E-Commerce / Marketplace", ("ecommerce", "e-commerce", "marketplace", "shopify", "retail")),
        ("HealthTech", ("healthcare", "healthtech", "clinic", "medical", "patient")),
        ("SaaS / Developer Tools", ("saas", "developer tool", "api platform", "cloud platform", "devtools")),
    ]
    for label, terms in mapping:
        if any(t in low for t in terms):
            return label
    return "Not publicly verified"


def research_company(
    db: Session,
    company_name: str,
    website_url: Optional[str] = None,
    job_id: Optional[int] = None,
    user_id: Optional[int] = None,
    fetch_live: bool = True,
) -> Dict[str, Any]:
    """
    Gather strictly verified public facts from a company's official page & job posting.
    Never invents revenue, funding, employee counts, news, or reputation scores.
    """
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    job = db.query(Job).filter(Job.id == job_id, Job.user_id == uid).first() if job_id else None

    target_name = (company_name or (job.company if job else "") or "").strip()
    if not target_name:
        return {"ok": False, "error": "Company name is required."}

    resolved_url = (website_url or "").strip()
    if not resolved_url and job and job.source_url:
        parsed = urlparse(job.source_url)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            resolved_url = f"{parsed.scheme}://{parsed.netloc}"

    overview = ""
    page_title = ""
    verified_source = "job_posting_only"

    if fetch_live and resolved_url and resolved_url.startswith(("http://", "https://")):
        settings = get_settings()
        if is_url_permitted_by_robots(resolved_url, settings.job_scraper_user_agent):
            try:
                with httpx.Client(
                    timeout=10.0,
                    headers={"User-Agent": settings.job_scraper_user_agent},
                    follow_redirects=True,
                ) as client:
                    resp = client.get(resolved_url)
                if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", "").lower():
                    soup = BeautifulSoup(resp.text[:80000], "html.parser")
                    page_title = sanitize_untrusted_text(
                        soup.title.get_text(" ", strip=True) if soup.title else "", max_chars=200
                    )
                    meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find(
                        "meta", attrs={"property": "og:description"}
                    )
                    if meta_desc and meta_desc.get("content"):
                        overview = sanitize_untrusted_text(str(meta_desc.get("content")), max_chars=600)
                        verified_source = resolved_url
            except Exception:
                verified_source = "job_posting_only"

    jd_excerpt = sanitize_untrusted_text(job.description if job else "", max_chars=700)
    combined_for_industry = f"{page_title} {overview} {jd_excerpt}"
    industry = _infer_industry(combined_for_industry)

    brief = {
        "ok": True,
        "company": target_name,
        "official_website": resolved_url or "Not specified",
        "overview": overview or jd_excerpt[:350] or "No public company overview retrieved yet.",
        "industry": industry,
        "products_and_services": (
            overview[:260]
            if overview
            else "Review the official website and job description for verified product details."
        ),
        "job_requirements": list(job.skills_required or []) if job else [],
        "reputation_summary": "Not publicly verified via API — review Glassdoor/LinkedIn manually before applying.",
        "recent_news": "Not fetched (no external paid news API configured).",
        "verified_source": verified_source,
        "researched_at": datetime.now(timezone.utc).isoformat(),
    }

    prefs = dict(profile.preferences or {})
    cache = dict(prefs.get("company_research_cache") or {})
    cache[target_name.lower()] = brief
    if len(cache) > 20:
        oldest_key = next(iter(cache))
        cache.pop(oldest_key, None)
    prefs["company_research_cache"] = cache
    profile.preferences = prefs
    db.add(profile)

    log_activity(
        db,
        agent_name="CompanyResearchAgent",
        action="research_company",
        summary=f"Compiled public research brief for '{target_name}' (source: {verified_source}).",
        entity_type="job" if job else None,
        entity_id=job.id if job else None,
        user_id=uid,
    )
    db.commit()
    return brief
