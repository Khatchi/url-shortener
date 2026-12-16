import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from app.core.cache import URLCache
from app.core.exceptions import (
    InvalidExpirationError,
    ShortCodeGenerationError,
)
from app.core.short_code import generate_short_code
from app.core.url_validator import URLValidator
from app.models.url import URL
from app.repositories.url import URLRepository

logger = logging.getLogger("app.services.url")

_MAX_CREATE_ATTEMPTS = 5
_ORIGINAL_URL_CONSTRAINT = "uq_urls_original_url"


@dataclass(frozen=True)
class CreateURLResult:
    url: URL
    created: bool


def _is_active(url: URL, now: datetime) -> bool:
    return url.expires_at is None or url.expires_at > now


def _is_original_url_conflict(exc: IntegrityError) -> bool:
    orig = exc.orig
    if orig is None:
        return False
    cause = getattr(orig, "__cause__", None)
    constraint = getattr(orig, "constraint_name", None) or getattr(
        cause, "constraint_name", None
    )
    if constraint == _ORIGINAL_URL_CONSTRAINT:
        return True
    return _ORIGINAL_URL_CONSTRAINT in str(orig)


class URLService:
    def __init__(
        self,
        repository: URLRepository,
        url_validator: URLValidator | None = None,
        cache: URLCache | None = None,
    ) -> None:
        self._repository = repository
        self._url_validator = url_validator
        self._cache = cache

    async def create_url(
        self, original_url: str, expires_at: datetime | None = None
    ) -> CreateURLResult:
        now = datetime.now(UTC)
        if expires_at is not None:
            if expires_at.tzinfo is None:
                raise InvalidExpirationError("Expiration date must be timezone-aware")
            if expires_at <= now:
                raise InvalidExpirationError("Expiration date must be in the future")

        if self._url_validator is not None:
            await self._url_validator.validate(original_url)

        existing = await self._repository.get_by_original_url(original_url)
        if existing is not None:
            if _is_active(existing, now):
                return CreateURLResult(url=existing, created=False)
            await self._repository.delete_expired_by_original_url(original_url, now)

        for attempt in range(1, _MAX_CREATE_ATTEMPTS + 1):
            url = URL(
                original_url=original_url,
                short_code=generate_short_code(),
                expires_at=expires_at,
            )

            try:
                created_url = await self._repository.create(url)
                if self._cache is not None:
                    await self._cache.set(
                        created_url.short_code,
                        created_url.original_url,
                        created_url.expires_at,
                    )
                return CreateURLResult(url=created_url, created=True)
            except IntegrityError as exc:
                if getattr(exc.orig, "pgcode", None) != "23505":
                    raise

                if _is_original_url_conflict(exc):
                    current_now = datetime.now(UTC)
                    concurrent = await self._repository.get_by_original_url(
                        original_url
                    )
                    if concurrent is not None:
                        if _is_active(concurrent, current_now):
                            return CreateURLResult(url=concurrent, created=False)
                        await self._repository.delete_expired_by_original_url(
                            original_url, current_now
                        )
                else:
                    logger.warning(
                        "short_code_collision",
                        extra={"attempt": attempt, "short_code": url.short_code},
                    )

        logger.error(
            "short_code_generation_exhausted",
            extra={"max_attempts": _MAX_CREATE_ATTEMPTS},
        )
        raise ShortCodeGenerationError("Failed to generate a unique short code")

    async def get_url(self, short_code: str) -> URL | None:
        now = datetime.now(UTC)

        if self._cache is not None:
            cached = await self._cache.get(short_code)
            if cached is not None:
                if cached.expires_at is None or cached.expires_at > now:
                    return URL(
                        original_url=cached.original_url,
                        short_code=short_code,
                        expires_at=cached.expires_at,
                    )
                return None

        url = await self._repository.get_by_short_code(short_code)

        if url is None:
            return None

        if not _is_active(url, now):
            return None

        if self._cache is not None:
            await self._cache.set(url.short_code, url.original_url, url.expires_at)

        return url
