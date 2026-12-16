from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import RedisError

from app.core.cache import CachedURL, URLCache


@pytest.mark.asyncio
async def test_cache_disabled_returns_none_and_ping_disabled():
    cache = URLCache(redis_client=None)

    assert await cache.get("aB3xY9") is None
    await cache.set("aB3xY9", "https://example.com", None)
    assert await cache.ping() == "disabled"


@pytest.mark.asyncio
async def test_cache_get_hit_and_miss():
    redis = AsyncMock()
    redis.get.side_effect = [
        b'{"original_url": "https://example.com/a", "expires_at": null}',
        None,
    ]
    cache = URLCache(redis_client=redis)

    hit = await cache.get("aB3xY9")
    miss = await cache.get("xY7kP2")

    assert hit == CachedURL(original_url="https://example.com/a", expires_at=None)
    assert miss is None


@pytest.mark.asyncio
async def test_cache_set_caps_ttl_to_remaining_expiration():
    redis = AsyncMock()
    cache = URLCache(redis_client=redis, default_ttl_seconds=300)
    expires_at = datetime.now(UTC) + timedelta(seconds=45)

    await cache.set("aB3xY9", "https://example.com", expires_at)

    redis.set.assert_awaited_once()
    kwargs = redis.set.await_args.kwargs
    assert 40 <= kwargs["ex"] <= 45


@pytest.mark.asyncio
async def test_cache_set_skips_already_expired_url():
    redis = AsyncMock()
    cache = URLCache(redis_client=redis, default_ttl_seconds=300)
    expired = datetime.now(UTC) - timedelta(seconds=10)

    await cache.set("aB3xY9", "https://example.com", expired)

    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_cache_gracefully_falls_back_on_redis_errors():
    redis = AsyncMock()
    redis.get.side_effect = RedisError("connection refused")
    redis.set.side_effect = RedisError("connection refused")
    redis.ping.side_effect = RedisError("connection refused")

    cache = URLCache(redis_client=redis)

    assert await cache.get("aB3xY9") is None
    await cache.set("aB3xY9", "https://example.com", None)
    assert await cache.ping() == "degraded"


@pytest.mark.asyncio
async def test_cache_handles_corrupt_json_gracefully():
    redis = AsyncMock()
    redis.get.return_value = b"not-valid-json"

    cache = URLCache(redis_client=redis)

    assert await cache.get("aB3xY9") is None


@pytest.mark.asyncio
async def test_cache_ping_ok():
    redis = AsyncMock()
    redis.ping.return_value = True

    cache = URLCache(redis_client=redis)

    assert await cache.ping() == "ok"
