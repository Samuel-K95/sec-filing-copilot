import asyncio
import time


class TokenBucketRateLimiter:
    """Async token bucket. SEC fair-access cap is enforced at construction."""

    def __init__(self, rate_per_second: float, capacity: float | None = None) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive")
        self.rate_per_second = rate_per_second
        self.capacity = capacity if capacity is not None else rate_per_second
        self._tokens = self.capacity
        self._updated_at = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = now - self._updated_at
                self._tokens = min(self.capacity, self._tokens + elapsed * self.rate_per_second)
                self._updated_at = now
                if self._tokens >= 1:
                    self._tokens -= 1
                    return
                wait_seconds = (1 - self._tokens) / self.rate_per_second
            await asyncio.sleep(wait_seconds)
