from unittest.mock import AsyncMock

import pytest
from redis.exceptions import RedisError

from app.core.rate_limit import RateLimiter


@pytest.mark.asyncio
async def test_memory_rate_limiter_allows_then_blocks():
    limiter = RateLimiter(redis_client=None, window_seconds=60)

    first = await limiter.check("create:1.2.3.4", limit=2)
    second = await limiter.check("create:1.2.3.4", limit=2)
    third = await limiter.check("create:1.2.3.4", limit=2)

    assert first.allowed is True
    assert first.remaining == 1
    assert second.allowed is True
    assert second.remaining == 0
    assert third.allowed is False
    assert third.remaining == 0
    assert third.retry_after >= 1


@pytest.mark.asyncio
async def test_redis_rate_limiter_allows_and_sets_expiry():
    redis = AsyncMock()
    redis.incr.side_effect = [1, 2, 3]
    redis.ttl.return_value = 42

    limiter = RateLimiter(redis_client=redis, window_seconds=60)

    first = await limiter.check("create:1.2.3.4", limit=2)
    second = await limiter.check("create:1.2.3.4", limit=2)
    third = await limiter.check("create:1.2.3.4", limit=2)

    assert first.allowed is True
    redis.expire.assert_awaited_once_with("ratelimit:create:1.2.3.4", 60)
    assert second.allowed is True
    assert third.allowed is False
    assert third.retry_after == 42


@pytest.mark.asyncio
async def test_redis_rate_limiter_falls_back_to_memory_on_error():
    redis = AsyncMock()
    redis.incr.side_effect = RedisError("redis down")

    limiter = RateLimiter(redis_client=redis, window_seconds=60)

    first = await limiter.check("redirect:1.2.3.4", limit=1)
    second = await limiter.check("redirect:1.2.3.4", limit=1)

    assert first.allowed is True
    assert second.allowed is False
    assert second.retry_after >= 1
