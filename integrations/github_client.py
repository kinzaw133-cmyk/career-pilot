"""GitHub API client for retrieving public profile repositories and project intelligence."""

from datetime import datetime
import logging
from typing import Any, Dict, List, Optional

import httpx

from config.settings import get_settings

logger = logging.getLogger("careerpilot.integrations.github")


def normalize_github_username(raw: Optional[str]) -> str:
    """Extract clean GitHub username from a handle, @handle, or profile URL."""
    val = (raw or "").strip()
    if not val:
        return ""
    val = val.split("?", 1)[0].split("#", 1)[0].strip().rstrip("/")
    low = val.lower()
    if "github.com/" in low:
        idx = low.index("github.com/") + len("github.com/")
        val = val[idx:].strip("/")
    if "/" in val:
        val = val.split("/", 1)[0].strip()
    return val.lstrip("@").strip()


class GitHubClient:
    """Client for GitHub REST API v3 public repository retrieval."""

    def __init__(self, username: Optional[str] = None, token: Optional[str] = None):
        settings = get_settings()
        self.username = normalize_github_username(username or settings.github_username)
        self.token = (token if token is not None else settings.github_token or "").strip()

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "CareerPilotAI/1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def fetch_public_repositories(
        self, username: Optional[str] = None, per_page: int = 50
    ) -> Dict[str, Any]:
        """Fetch public repositories for the configured GitHub user."""
        target_user = normalize_github_username(username or self.username)
        if not target_user:
            return {
                "ok": False,
                "mode": "unconfigured",
                "repositories": [],
                "error": "No GitHub username configured.",
            }

        url = f"https://api.github.com/users/{target_user}/repos"
        params = {"sort": "updated", "per_page": per_page, "type": "owner"}

        try:
            with httpx.Client(timeout=15.0, headers=self._headers()) as client:
                resp = client.get(url, params=params)
                resp.raise_for_status()
                raw_repos = resp.json()
        except Exception as exc:
            logger.warning("GitHub API lookup failed for '%s': %s", target_user, exc)
            return {
                "ok": False,
                "mode": "offline_or_error",
                "repositories": [],
                "error": str(exc),
            }

        repos: List[Dict[str, Any]] = []
        for item in raw_repos:
            if not isinstance(item, dict):
                continue
            pushed_raw = item.get("pushed_at")
            pushed_at = None
            if pushed_raw:
                try:
                    pushed_at = datetime.fromisoformat(pushed_raw.replace("Z", "+00:00"))
                except ValueError:
                    pushed_at = None

            primary_lang = item.get("language") or ""
            topics = item.get("topics") or []
            repos.append(
                {
                    "github_username": target_user,
                    "repo_name": item.get("name", ""),
                    "full_name": item.get("full_name", f"{target_user}/{item.get('name', '')}"),
                    "html_url": item.get("html_url", ""),
                    "homepage_url": item.get("homepage") or "",
                    "description": item.get("description") or "",
                    "primary_language": primary_lang,
                    "languages": [primary_lang] if primary_lang else [],
                    "topics": topics,
                    "stars_count": int(item.get("stargazers_count", 0)),
                    "forks_count": int(item.get("forks_count", 0)),
                    "is_fork": bool(item.get("fork", False)),
                    "pushed_at": pushed_at,
                }
            )

        return {
            "ok": True,
            "mode": "github_api",
            "username": target_user,
            "repositories": repos,
        }
