import time

from src.api.security.rate_limit import LocalRateLimiter


def test_local_rate_limiter_allows_then_blocks():
    rl = LocalRateLimiter()
    key_id = 1
    # allow first request
    assert rl.allow(key_id, rate_limit_per_sec=1)
    # immediate second should be blocked
    assert not rl.allow(key_id, rate_limit_per_sec=1)
    # after 1s, should allow again
    time.sleep(1.05)
    assert rl.allow(key_id, rate_limit_per_sec=1)
