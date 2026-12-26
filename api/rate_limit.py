"""Lightweight thread-safe sliding-window rate limiter (zero external dependencies).

Protects authentication and expensive AI/discovery endpoints on single-instance deployments.
For multi-instance horizontal scaling, swap the backing store with Redis (REDIS_URL).
"""

from collections import deque
import math
import threading
import time
from typing import Deque, Dict, Optional, Tuple

from fastapi import HTTPException, Request, status

from config.settings import get_settings

_lock = threading.Lock()
_buckets: Dict[str, Deque[float]] = {}


def reset_rate_limits() -> None:
    """Clear all in-memory rate-limit counters (used in automated tests)."""
    with _lock:
        _buckets.clear()


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def check_rate_limit(
    key: str,
    limit: int,
    window_seconds: int = 60,
    now: Optional[float] = None,
) -> Tuple[bool, int]:
    """Record a hit for `key`. Returns (allowed, retry_after_seconds)."""
    if limit <= 0:
        return True, 0
    ts = time.monotonic() if now is None else now
    cutoff = ts - window_seconds
    with _lock:
        q = _buckets.setdefault(key, deque())
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= limit:
            retry_after = max(1, math.ceil((q[0] + window_seconds) - ts))
            return False, retry_after
        q.append(ts)
        # Opportunistic cleanup so idle IP keys cannot grow unbounded
        if len(_buckets) > 2000:
            stale_keys = [k for k, vals in _buckets.items() if not vals or vals[-1] <= cutoff]
            for sk in stale_keys[:500]:
                _buckets.pop(sk, None)
    return True, 0


def rate_limit_dependency(bucket: str, limit_attr: str, window_seconds: int = 60):
    """Build a FastAPI dependency enforcing a per-IP sliding-window limit."""

    def _dependency(request: Request) -> None:
        settings = get_settings()
        if not settings.rate_limit_enabled:
            return
        limit = int(getattr(settings, limit_attr, 60))
        key = f"{bucket}:{_client_key(request)}"
        allowed, retry_after = check_rate_limit(key, limit=limit, window_seconds=window_seconds)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {bucket}. Retry in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

    return _dependency
