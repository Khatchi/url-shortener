from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    InvalidExpirationError,
    ShortCodeGenerationError,
)
from app.core.short_code import generate_short_code
from app.core.url_validator import URLValidator
from app.models.url import URL
from app.repositories.url import URLRepository

_MAX_CREATE_ATTEMPTS = 5


class URLService:
    def __init__(
        self,
        repository: URLRepository,
        url_validator: URLValidator | None = None,
    ) -> None:
        self._repository = repository
        self._url_validator = url_validator

    async def create_url(
        self, original_url: str, expires_at: datetime | None = None
    ) -> URL:
        if expires_at is not None:
            if expires_at.tzinfo is None:
                raise InvalidExpirationError("Expiration date must be timezone-aware")
            if expires_at <= datetime.now(UTC):
                raise InvalidExpirationError("Expiration date must be in the future")

        if self._url_validator is not None:
            await self._url_validator.validate(original_url)

        for _ in range(_MAX_CREATE_ATTEMPTS):
            url = URL(
                original_url=original_url,
                short_code=generate_short_code(),
                expires_at=expires_at,
            )

            try:
                return await self._repository.create(url)
            except IntegrityError as exc:
                if getattr(exc.orig, "pgcode", None) != "23505":
                    raise

        raise ShortCodeGenerationError("Failed to generate a unique short code")

    async def get_url(self, short_code: str) -> URL | None:
        url = await self._repository.get_by_short_code(short_code)

        if url is None:
            return None

        if url.expires_at is not None and url.expires_at <= datetime.now(UTC):
            return None

        return url
