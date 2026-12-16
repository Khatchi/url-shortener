import logging
import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger("app.rate_limit")

_KEY_PREFIX = "ratelimit:"
_MAX_MEMORY_KEYS = 10_000


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int


class RateLimiter:
    """Redis fixed-window rate limiter with bounded in-memory fallback."""

    def __init__(
        self,
        redis_client: Redis | None,
        window_seconds: int = 60,
    ) -> None:
        self._redis = redis_client
        self._window_seconds = window_seconds
        self._memory: dict[str, deque[float]] = {}

    async def check(self, key: str, limit: int) -> RateLimitResult:
        if self._redis is not None:
            redis_result = await self._check_redis(key, limit)
            if redis_result is not None:
                return redis_result

        return self._check_memory(key, limit)

    async def _check_redis(self, key: str, limit: int) -> RateLimitResult | None:
        if self._redis is None:
            return None
        redis_key = f"{_KEY_PREFIX}{key}"

        try:
            count_raw: Any = await self._redis.incr(redis_key)
            count = int(count_raw)
            if count == 1:
                await self._redis.expire(redis_key, self._window_seconds)
                ttl = self._window_seconds
            else:
                ttl_raw: Any = await self._redis.ttl(redis_key)
                ttl = max(1, int(ttl_raw)) if int(ttl_raw) > 0 else self._window_seconds
        except (RedisError, OSError, TimeoutError) as exc:
            logger.warning(
                "redis_rate_limit_failed",
                extra={"key": key, "error": str(exc)},
            )
            return None

        allowed = count <= limit
        remaining = max(0, limit - count)
        retry_after = 0 if allowed else ttl
        return RateLimitResult(
            allowed=allowed,
            limit=limit,
            remaining=remaining,
            retry_after=retry_after,
        )

    def _check_memory(self, key: str, limit: int) -> RateLimitResult:
        now = time.monotonic()
        cutoff = now - self._window_seconds

        if key not in self._memory and len(self._memory) >= _MAX_MEMORY_KEYS:
            # Evict oldest inserted key to keep memory bounded.
            oldest_key = next(iter(self._memory))
            del self._memory[oldest_key]

        timestamps = self._memory.setdefault(key, deque())
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) >= limit:
            retry_after = max(1, math.ceil(timestamps[0] + self._window_seconds - now))
            return RateLimitResult(
                allowed=False,
                limit=limit,
                remaining=0,
                retry_after=retry_after,
            )

        timestamps.append(now)
        remaining = max(0, limit - len(timestamps))
        return RateLimitResult(
            allowed=True,
            limit=limit,
            remaining=remaining,
            retry_after=0,
        )
