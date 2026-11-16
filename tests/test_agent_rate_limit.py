import pytest

from brain.agent_rate_limit import AgentRateLimiter, RateLimitExceeded


def test_sliding_window_limits_one_owner_and_separates_operations():
    limiter = AgentRateLimiter()
    limiter.check("owner", "plan", limit=2, window_seconds=10, now=100)
    limiter.check("owner", "plan", limit=2, window_seconds=10, now=101)
    with pytest.raises(RateLimitExceeded) as error:
        limiter.check("owner", "plan", limit=2, window_seconds=10, now=102)
    assert error.value.retry_after == 8
    limiter.check("owner", "execute", limit=1, window_seconds=10, now=102)
    limiter.check("other", "plan", limit=2, window_seconds=10, now=102)


def test_sliding_window_allows_requests_after_expiration():
    limiter = AgentRateLimiter()
    limiter.check("owner", "execute", limit=1, window_seconds=5, now=10)
    limiter.check("owner", "execute", limit=1, window_seconds=5, now=15)
