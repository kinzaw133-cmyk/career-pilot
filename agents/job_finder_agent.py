"""Job Finder Agent: discovers worldwide remote, junior/entry/intern jobs across permitted boards."""

from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from agents.cv_portfolio_agent import build_discovery_queries
from config.settings import get_settings
from database.models import AutomationRule
from integrations.job_scraper import (
    DEFAULT_TARGET_ROLES,
    JobScraper,
    is_expired_listing,
    is_worldwide_remote,
)
from services.audit_service import log_activity
from services.job_service import upsert_discovered_job
from services.profile_service import get_active_profile


def _normalize_url_key(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url.strip())
    return f"{parsed.netloc.lower()}{parsed.path.rstrip('/').lower()}"


def _priority_rank(item: Dict[str, Any], preferred_roles: List[str]) -> tuple:
    """Rank worldwide remote + junior/entry/intern/associate + preferred target roles first."""
    worldwide = is_worldwide_remote(
        str(item.get("location") or ""), str(item.get("description") or "")
    )
    level = str(item.get("experience_level") or "").lower()
    is_entry = level in ("junior", "entry", "intern", "associate")
    title_low = str(item.get("title") or "").lower()
    role_match = any(
        all(tok in title_low for tok in role.lower().split()[:2])
        for role in preferred_roles
        if role.strip()
    )
    has_url = bool(str(item.get("source_url") or "").strip())
    return (
        1 if worldwide else 0,
        1 if is_entry else 0,
        1 if role_match else 0,
        1 if has_url else 0,
    )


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
    """
    Discover jobs for a specific user from permitted sources:
    - Prioritizes worldwide remote & junior/entry/intern/associate roles
    - Filters expired/closed listings and deduplicates by URL + company/title
    - Honors user's preferred roles and remote_only rule config
    """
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
    rule_cfg = dict(rule.config or {}) if rule else {}
    requested_sources = sources or settings.discovery_sources_list
    if rule and rule.allowed_sources and sources is None:
        requested_sources = list(rule.allowed_sources)

    if remote_only is None:
        if "remote_only" in rule_cfg:
            effective_remote_only = bool(rule_cfg["remote_only"])
        else:
            work_pref = (getattr(profile, "work_preference", "") or "remote").lower()
            effective_remote_only = work_pref == "remote"
    else:
        effective_remote_only = remote_only

    preferred_roles = [
        str(r).strip()
        for r in (
            rule_cfg.get("preferred_roles")
            or getattr(profile, "desired_roles", None)
            or list(DEFAULT_TARGET_ROLES)
        )
        if str(r).strip()
    ]
    filter_entry_levels = bool(rule_cfg.get("filter_entry_levels", False))

    kb_queries = build_discovery_queries(db, fallback_query=query, user_id=uid)
    primary_query = kb_queries[0] if kb_queries else (preferred_roles[0] if preferred_roles else query)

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
        elif s == "jobicy":
            discovered_items.extend(
                scraper.fetch_jobicy_jobs(query=primary_query, limit=limit_per_source)
            )
        else:
            errors.append(f"Unsupported or unpermitted discovery source '{src}'.")

    for url in custom_urls or []:
        scraped = scraper.scrape_job_url(url)
        if scraped.get("ok"):
            discovered_items.append(scraped["job"])
        else:
            errors.append(scraped.get("error", f"Failed scraping {url}"))

    # Filter expired, optional remote-only / entry-level, and deduplicate by URL & title+company
    filtered: List[Dict[str, Any]] = []
    seen_urls: set[str] = set()
    seen_keys: set[str] = set()
    skipped_expired = 0
    skipped_duplicate = 0

    for item in discovered_items:
        is_sample = str(item.get("source") or "").lower() == "sample"
        if is_expired_listing(item) and not is_sample:
            skipped_expired += 1
            continue
        if (
            effective_remote_only
            and not is_sample
            and str(item.get("remote_type") or "").lower() not in ("remote", "unknown")
        ):
            continue
        if (
            filter_entry_levels
            and not is_sample
            and str(item.get("experience_level") or "").lower() == "senior"
        ):
            continue

        url_key = _normalize_url_key(str(item.get("source_url") or ""))
        title_key = f"{str(item.get('company') or '').strip().lower()}::{str(item.get('title') or '').strip().lower()}"
        if (url_key and url_key in seen_urls) or title_key in seen_keys:
            skipped_duplicate += 1
            continue
        if url_key:
            seen_urls.add(url_key)
        seen_keys.add(title_key)
        filtered.append(item)

    filtered.sort(key=lambda it: _priority_rank(it, preferred_roles), reverse=True)

    new_count = 0
    job_ids: List[int] = []
    for item in filtered:
        job, created = upsert_discovered_job(db, item, user_id=uid)
        job_ids.append(job.id)
        if created:
            new_count += 1

    log_activity(
        db,
        agent_name="JobFinderAgent",
        action="discover_jobs",
        summary=(
            f"Discovered {len(filtered)} active jobs across {requested_sources} "
            f"({new_count} new, {skipped_expired} expired skipped, {skipped_duplicate} duplicates removed)."
        ),
        workflow_run_id=workflow_run_id,
        details={
            "sources": requested_sources,
            "queries_used": kb_queries,
            "preferred_roles": preferred_roles,
            "new_count": new_count,
            "skipped_expired": skipped_expired,
            "skipped_duplicate": skipped_duplicate,
            "errors": errors,
        },
        user_id=uid,
    )
    db.commit()

    return {
        "new_count": new_count,
        "total_processed": len(filtered),
        "skipped_expired": skipped_expired,
        "skipped_duplicate": skipped_duplicate,
        "job_ids": job_ids,
        "queries_used": kb_queries,
        "errors": errors,
    }
