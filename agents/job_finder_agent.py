"""Job Finder Agent: discovers personalized remote and entry-level jobs per user."""

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from agents.cv_portfolio_agent import build_discovery_queries
from config.settings import get_settings
from database.models import AutomationRule
from integrations.job_scraper import JobScraper
from services.audit_service import log_activity
from services.job_service import upsert_discovered_job
from services.profile_service import get_active_profile


def discover_jobs(
    db: Session,
    sources: Optional[List[str]] = None,
    query: str = "Junior Full-Stack Developer",
    remote_only: Optional[bool] = None,
    limit_per_source: int = 10,
    custom_urls: Optional[List[str]] = None,
    workflow_run_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Discover jobs for a specific user from permitted sources and deduplicate per user."""
    settings = get_settings()
    scraper = JobScraper()
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id

    rule = (
        db.query(AutomationRule)
        .filter(
            AutomationRule.user_id == uid,
            AutomationRule.rule_name == "auto_job_discovery",
        )
        .first()
    )
    requested_sources = sources or settings.discovery_sources_list
    if rule and rule.allowed_sources and sources is None:
        requested_sources = list(rule.allowed_sources)

    if remote_only is None:
        work_pref = (getattr(profile, "work_preference", "") or "remote").lower()
        effective_remote_only = work_pref == "remote"
    else:
        effective_remote_only = remote_only

    kb_queries = build_discovery_queries(db, fallback_query=query, user_id=uid)
    primary_query = kb_queries[0] if kb_queries else query

    discovered_items: List[Dict[str, Any]] = []
    errors: List[str] = []

    for src in requested_sources:
        s = src.lower().strip()
        if s == "sample":
            discovered_items.extend(scraper.fetch_sample_jobs(limit=limit_per_source))
        elif s == "remotive":
            jobs = scraper.fetch_remotive_jobs(query=primary_query, limit=limit_per_source)
            if not jobs and len(kb_queries) > 1:
                jobs = scraper.fetch_remotive_jobs(query=kb_queries[1], limit=limit_per_source)
            discovered_items.extend(jobs)
        elif s == "arbeitnow":
            discovered_items.extend(
                scraper.fetch_arbeitnow_jobs(
                    query=primary_query,
                    remote_only=effective_remote_only,
                    limit=limit_per_source,
                )
            )
        else:
            errors.append(f"Unsupported or unpermitted discovery source '{src}'.")

    for url in custom_urls or []:
        scraped = scraper.scrape_job_url(url)
        if scraped.get("ok"):
            discovered_items.append(scraped["job"])
        else:
            errors.append(scraped.get("error", f"Failed scraping {url}"))

    new_count = 0
    job_ids: List[int] = []
    for item in discovered_items:
        job, created = upsert_discovered_job(db, item, user_id=uid)
        job_ids.append(job.id)
        if created:
            new_count += 1

    log_activity(
        db,
        agent_name="JobFinderAgent",
        action="discover_jobs",
        summary=(
            f"Discovered {len(discovered_items)} jobs across {requested_sources} "
            f"({new_count} new, queries={kb_queries[:2]})."
        ),
        workflow_run_id=workflow_run_id,
        details={
            "sources": requested_sources,
            "queries_used": kb_queries,
            "new_count": new_count,
            "errors": errors,
        },
        user_id=uid,
    )
    db.commit()

    return {
        "new_count": new_count,
        "total_processed": len(discovered_items),
        "job_ids": job_ids,
        "queries_used": kb_queries,
        "errors": errors,
    }
