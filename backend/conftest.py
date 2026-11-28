import pytest

from orange import hardening


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Every test starts with empty rate-limit counters, as a fresh server would."""
    for limit in hardening.ALL_LIMITS:
        limit.reset()
    yield
