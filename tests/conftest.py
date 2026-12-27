"""Shared pytest fixtures ensuring isolated in-memory rate-limit state per test."""

import pytest

from api.rate_limit import reset_rate_limits


@pytest.fixture(autouse=True)
def isolate_rate_limits():
    """Clear sliding-window rate-limit buckets before and after each test."""
    reset_rate_limits()
    yield
    reset_rate_limits()
