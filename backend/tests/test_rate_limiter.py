import time

import pytest
from app.edgar.rate_limiter import TokenBucketRateLimiter


@pytest.mark.asyncio
async def test_rate_limiter_enforces_average_rate() -> None:
    limiter = TokenBucketRateLimiter(rate_per_second=10, capacity=1)
    start = time.monotonic()
    for _ in range(5):
        await limiter.acquire()
    elapsed = time.monotonic() - start
    assert elapsed >= 0.35


def test_rate_limiter_rejects_non_positive_rate() -> None:
    with pytest.raises(ValueError):
        TokenBucketRateLimiter(rate_per_second=0)
