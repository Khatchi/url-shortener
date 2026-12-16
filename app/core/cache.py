import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger("app.cache")

_KEY_PREFIX = "url:"


@dataclass(frozen=True)
class CachedURL:
    original_url: str
    expires_at: datetime | None


class URLCache:
    """Redis-backed redirect cache with graceful fallback when Redis is unavailable."""

    def __init__(
        self,
        redis_client: Redis | None,
        default_ttl_seconds: int = 300,
    ) -> None:
        self._redis = redis_client
        self._default_ttl = default_ttl_seconds

    async def get(self, short_code: str) -> CachedURL | None:
        if self._redis is None:
            return None

        try:
            raw: Any = await self._redis.get(f"{_KEY_PREFIX}{short_code}")
        except (RedisError, OSError, TimeoutError) as exc:
            logger.warning(
                "redis_cache_get_failed",
                extra={"short_code": short_code, "error": str(exc)},
            )
            return None

        if raw is None:
            return None

        try:
            text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            data = json.loads(text)
            expires_raw = data.get("expires_at")
            expires_at = (
                datetime.fromisoformat(expires_raw) if expires_raw is not None else None
            )
            return CachedURL(
                original_url=str(data["original_url"]),
                expires_at=expires_at,
            )
        except (ValueError, KeyError, TypeError) as exc:
            logger.warning(
                "redis_cache_decode_failed",
                extra={"short_code": short_code, "error": str(exc)},
            )
            return None

    async def set(
        self,
        short_code: str,
        original_url: str,
        expires_at: datetime | None,
    ) -> None:
        if self._redis is None:
            return

        ttl = self._default_ttl
        if expires_at is not None:
            remaining = int((expires_at - datetime.now(UTC)).total_seconds())
            if remaining <= 0:
                return
            ttl = min(ttl, remaining)

        payload = json.dumps(
            {
                "original_url": original_url,
                "expires_at": expires_at.isoformat() if expires_at else None,
            }
        )

        try:
            await self._redis.set(f"{_KEY_PREFIX}{short_code}", payload, ex=ttl)
        except (RedisError, OSError, TimeoutError) as exc:
            logger.warning(
                "redis_cache_set_failed",
                extra={"short_code": short_code, "error": str(exc)},
            )

    async def ping(self) -> Literal["ok", "degraded", "disabled"]:
        if self._redis is None:
            return "disabled"

        try:
            ok: Any = await self._redis.ping()
            return "ok" if ok else "degraded"
        except (RedisError, OSError, TimeoutError) as exc:
            logger.warning("redis_ping_failed", extra={"error": str(exc)})
            return "degraded"
