"""In-memory sliding-window rate limiter with expired bucket cleanup."""

import math
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Per-key sliding-window rate limiter with periodic stale-bucket eviction."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._last_cleanup = time.monotonic()

    @property
    def active_bucket_count(self) -> int:
        """Return the number of currently tracked rate-limit keys."""
        return len(self._hits)

    def cleanup_expired(self, now: float | None = None) -> int:
        """Evict expired timestamps and remove empty/unused buckets; return removed count."""
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        removed = 0
        for bucket_key in list(self._hits.keys()):
            bucket = self._hits[bucket_key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                del self._hits[bucket_key]
                removed += 1
        self._last_cleanup = current
        return removed

    def check(self, key: str) -> None:
        """Record a request for key or raise 429 with Retry-After if limit exceeded."""
        now = time.monotonic()
        if now - self._last_cleanup >= self.window_seconds or len(self._hits) > 1000:
            self.cleanup_expired(now)

        cutoff = now - self.window_seconds
        bucket = self._hits[key]

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            retry_after = max(1, math.ceil(bucket[0] + self.window_seconds - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)


def get_client_ip(request: Request) -> str:
    """Extract client IP address safely without trusting unvalidated proxy chains."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
