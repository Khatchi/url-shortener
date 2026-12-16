import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    InvalidExpirationError,
    InvalidURLError,
    ShortCodeGenerationError,
)
from app.core.url_validator import URLValidator
from app.models.url import URL
from app.services.url import URLService


@pytest.mark.asyncio
async def test_create_url_generates_short_code_and_persists_url():
    repository = Mock()
    repository.create = AsyncMock(
        side_effect=lambda url: url,
    )

    service = URLService(repository)

    result = await service.create_url("https://example.com/path")

    assert isinstance(result, URL)
    assert result.original_url == "https://example.com/path"
    assert len(result.short_code) == 6
    assert repository.create.await_count == 1

    persisted_url = repository.create.await_args.args[0]

    assert persisted_url.original_url == "https://example.com/path"
    assert len(persisted_url.short_code) == 6


@pytest.mark.asyncio
async def test_create_url_retries_when_short_code_collides(monkeypatch):
    repository = Mock()

    first_error = IntegrityError(
        statement="INSERT INTO urls",
        params={},
        orig=Mock(
            pgcode="23505",
            args=("duplicate key value violates unique constraint",),
        ),
    )

    existing_url = URL(
        original_url="https://example.com/first",
        short_code="abc123",
    )

    repository.create = AsyncMock(
        side_effect=[
            first_error,
            existing_url,
        ]
    )

    generated_codes = iter(["abc123", "xyz789"])
    monkeypatch.setattr(
        "app.services.url.generate_short_code",
        lambda: next(generated_codes),
    )

    service = URLService(repository)

    result = await service.create_url("https://example.com/second")

    assert result is existing_url
    assert repository.create.await_count == 2

    first_attempt = repository.create.await_args_list[0].args[0]
    second_attempt = repository.create.await_args_list[1].args[0]

    assert first_attempt.short_code == "abc123"
    assert second_attempt.short_code == "xyz789"


@pytest.mark.asyncio
async def test_create_url_fails_after_max_retries(monkeypatch):
    repository = Mock()

    duplicate_error = IntegrityError(
        statement="INSERT INTO urls",
        params={},
        orig=Mock(
            pgcode="23505",
            args=("duplicate key value violates unique constraint",),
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
    repository = Mock()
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
    repository = Mock()
    repository.create = AsyncMock()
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
    repository = Mock()
    repository.create = AsyncMock(side_effect=lambda url: url)

    expires_at = datetime(2027, 1, 1, tzinfo=UTC)

    service = URLService(repository)

    result = await service.create_url(
        "https://example.com/path",
        expires_at=expires_at,
    )

    assert result.expires_at == expires_at
    repository.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_url_rejects_past_expiration():
    repository = Mock()
    repository.create = AsyncMock()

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
    repository = Mock()
    repository.create = AsyncMock()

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
