"""Shared test isolation (V2.2.1): the in-process waiver context cache never leaks between tests."""

import pytest

from app.features.waivers import context_cache


@pytest.fixture
def owner():
    """V2.3.3.5A: the shared owner-authorization helpers (settings fields, cookie and Origin)."""
    import owner_support
    return owner_support


@pytest.fixture(autouse=True)
def _clear_waiver_context_cache():
    context_cache.CACHE.clear()
    yield
    context_cache.CACHE.clear()
