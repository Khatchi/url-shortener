import uuid
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.cache import CachedURL, URLCache
from app.core.exceptions import (
    InvalidExpirationError,
    InvalidURLError,
    ShortCodeGenerationError,
)
from app.core.url_validator import URLValidator
from app.models.url import URL
from app.services.url import CreateURLResult, URLService


def _make_repository() -> Mock:
    repository = Mock()
    repository.get_by_original_url = AsyncMock(return_value=None)
    repository.delete_expired_by_original_url = AsyncMock(return_value=0)
    repository.create = AsyncMock(side_effect=lambda url: url)
    return repository


@pytest.mark.asyncio
async def test_create_url_generates_short_code_and_persists_url():
    repository = _make_repository()
    service = URLService(repository)

    result = await service.create_url("https://example.com/path")

    assert isinstance(result, CreateURLResult)
    assert result.created is True
    assert isinstance(result.url, URL)
    assert result.url.original_url == "https://example.com/path"
    assert len(result.url.short_code) == 6
    assert repository.create.await_count == 1

    persisted_url = repository.create.await_args.args[0]
    assert persisted_url.original_url == "https://example.com/path"
    assert len(persisted_url.short_code) == 6


@pytest.mark.asyncio
async def test_create_url_returns_existing_active_url_idempotently():
    existing = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    repository = _make_repository()
    repository.get_by_original_url = AsyncMock(return_value=existing)

    service = URLService(repository)

    result = await service.create_url("https://example.com/path")

    assert result.created is False
    assert result.url is existing
    repository.create.assert_not_awaited()
    repository.delete_expired_by_original_url.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_url_replaces_existing_expired_url():
    expired = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/path",
        short_code="old123",
        expires_at=datetime.now(UTC) - timedelta(hours=1),
    )
    repository = _make_repository()
    repository.get_by_original_url = AsyncMock(return_value=expired)
    repository.delete_expired_by_original_url = AsyncMock(return_value=1)

    service = URLService(repository)

    result = await service.create_url("https://example.com/path")

    assert result.created is True
    repository.delete_expired_by_original_url.assert_awaited_once()
    repository.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_url_handles_concurrent_original_url_conflict():
    winner = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/race",
        short_code="win123",
    )
    conflict_error = IntegrityError(
        statement="INSERT INTO urls",
        params={},
        orig=Mock(
            pgcode="23505",
            constraint_name="uq_urls_original_url",
            args=(
                "duplicate key value violates unique constraint uq_urls_original_url",
            ),
        ),
    )

    repository = _make_repository()
    repository.get_by_original_url = AsyncMock(side_effect=[None, winner])
    repository.create = AsyncMock(side_effect=conflict_error)

    service = URLService(repository)

    result = await service.create_url("https://example.com/race")

    assert result.created is False
    assert result.url is winner
    assert repository.create.await_count == 1


@pytest.mark.asyncio
async def test_create_url_retries_when_short_code_collides(monkeypatch):
    repository = _make_repository()

    first_error = IntegrityError(
        statement="INSERT INTO urls",
        params={},
        orig=Mock(
            pgcode="23505",
            constraint_name="urls_short_code_key",
            args=(
                "duplicate key value violates unique constraint urls_short_code_key",
            ),
        ),
    )

    persisted_url = URL(
        original_url="https://example.com/second",
        short_code="xyz789",
    )

    repository.create = AsyncMock(side_effect=[first_error, persisted_url])

    generated_codes = iter(["abc123", "xyz789"])
    monkeypatch.setattr(
        "app.services.url.generate_short_code",
        lambda: next(generated_codes),
    )

    service = URLService(repository)

    result = await service.create_url("https://example.com/second")

    assert result.created is True
    assert result.url is persisted_url
    assert repository.create.await_count == 2

    first_attempt = repository.create.await_args_list[0].args[0]
    second_attempt = repository.create.await_args_list[1].args[0]

    assert first_attempt.short_code == "abc123"
    assert second_attempt.short_code == "xyz789"


@pytest.mark.asyncio
async def test_create_url_fails_after_max_retries(monkeypatch):
    repository = _make_repository()

    duplicate_error = IntegrityError(
        statement="INSERT INTO urls",
        params={},
        orig=Mock(
            pgcode="23505",
            constraint_name="urls_short_code_key",
            args=(
                "duplicate key value violates unique constraint urls_short_code_key",
            ),
        ),
    )

    repository.create = AsyncMock(side_effect=duplicate_error)

    monkeypatch.setattr(
        "app.services.url.generate_short_code",
        lambda: "abc123",
    )

    service = URLService(repository)

    with pytest.raises(
        ShortCodeGenerationError, match="Failed to generate a unique short code"
    ):
        await service.create_url("https://example.com")

    assert repository.create.await_count == 5


@pytest.mark.asyncio
async def test_create_url_reraises_non_unique_integrity_error():
    repository = _make_repository()
    not_null_error = IntegrityError(
        statement="INSERT INTO urls",
        params={},
        orig=Mock(pgcode="23502", args=("null value violates not-null constraint",)),
    )
    repository.create = AsyncMock(side_effect=not_null_error)

    service = URLService(repository)

    with pytest.raises(IntegrityError):
        await service.create_url("https://example.com")

    assert repository.create.await_count == 1


@pytest.mark.asyncio
async def test_create_url_rejects_disallowed_url_via_validator():
    repository = _make_repository()
    validator = URLValidator(base_url="https://sho.rt")

    service = URLService(repository, url_validator=validator)

    with pytest.raises(InvalidURLError):
        await service.create_url("http://127.0.0.1/admin")

    repository.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_url_returns_url():
    repository = Mock()

    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
    )

    repository.get_by_short_code = AsyncMock(return_value=url)

    service = URLService(repository)

    result = await service.get_url("aB3xY9")

    assert result is url
    repository.get_by_short_code.assert_awaited_once_with("aB3xY9")


@pytest.mark.asyncio
async def test_get_url_returns_none_when_missing():
    repository = Mock()
    repository.get_by_short_code = AsyncMock(return_value=None)

    service = URLService(repository)

    result = await service.get_url("aB3xY9")

    assert result is None


@pytest.mark.asyncio
async def test_get_url_returns_url_when_not_expired():
    repository = Mock()

    url = URL(
        original_url="https://example.com/path",
        short_code="aB3xY9",
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
    )

    repository.get_by_short_code = AsyncMock(return_value=url)

    service = URLService(repository)

    result = await service.get_url("aB3xY9")

    assert result is url


@pytest.mark.asyncio
async def test_get_url_returns_none_when_expired():
    repository = Mock()

    url = URL(
        original_url="https://example.com/path",
        short_code="aB3xY9",
        expires_at=datetime(2025, 1, 1, tzinfo=UTC),
    )

    repository.get_by_short_code = AsyncMock(return_value=url)

    service = URLService(repository)

    result = await service.get_url("aB3xY9")

    assert result is None


@pytest.mark.asyncio
async def test_create_url_persists_expiration():
    repository = _make_repository()
    expires_at = datetime(2027, 1, 1, tzinfo=UTC)

    service = URLService(repository)

    result = await service.create_url(
        "https://example.com/path",
        expires_at=expires_at,
    )

    assert result.created is True
    assert result.url.expires_at == expires_at
    repository.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_url_accepts_non_utc_timezone_offset():
    repository = _make_repository()
    tz_plus_2 = timezone(timedelta(hours=2))
    expires_at = datetime.now(tz_plus_2) + timedelta(hours=3)

    service = URLService(repository)

    result = await service.create_url(
        "https://example.com/tz",
        expires_at=expires_at,
    )

    assert result.created is True
    assert result.url.expires_at == expires_at


@pytest.mark.asyncio
async def test_create_url_rejects_past_expiration():
    repository = _make_repository()
    expires_at = datetime(2025, 1, 1, tzinfo=UTC)

    service = URLService(repository)

    with pytest.raises(
        InvalidExpirationError, match="Expiration date must be in the future"
    ):
        await service.create_url(
            "https://example.com/path",
            expires_at=expires_at,
        )

    repository.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_url_rejects_naive_expiration():
    repository = _make_repository()
    expires_at = datetime(2027, 1, 1)  # noqa: DTZ001

    service = URLService(repository)

    with pytest.raises(
        InvalidExpirationError, match="Expiration date must be timezone-aware"
    ):
        await service.create_url(
            "https://example.com/path",
            expires_at=expires_at,
        )

    repository.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_url_returns_from_cache_without_hitting_repository():
    repository = _make_repository()
    repository.get_by_short_code = AsyncMock()
    cache = Mock(spec=URLCache)
    cache.get = AsyncMock(
        return_value=CachedURL(
            original_url="https://example.com/cached",
            expires_at=None,
        )
    )

    service = URLService(repository, cache=cache)

    result = await service.get_url("aB3xY9")

    assert result is not None
    assert result.original_url == "https://example.com/cached"
    repository.get_by_short_code.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_url_populates_cache_on_miss():
    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/db",
        short_code="aB3xY9",
    )
    repository = _make_repository()
    repository.get_by_short_code = AsyncMock(return_value=url)
    cache = Mock(spec=URLCache)
    cache.get = AsyncMock(return_value=None)
    cache.set = AsyncMock()

    service = URLService(repository, cache=cache)

    result = await service.get_url("aB3xY9")

    assert result is url
    cache.set.assert_awaited_once_with("aB3xY9", "https://example.com/db", None)


@pytest.mark.asyncio
async def test_create_url_warms_cache():
    repository = _make_repository()
    cache = Mock(spec=URLCache)
    cache.set = AsyncMock()

    service = URLService(repository, cache=cache)

    result = await service.create_url("https://example.com/warm")

    assert result.created is True
    cache.set.assert_awaited_once_with(
        result.url.short_code, "https://example.com/warm", None
    )
