import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.url import URL
from app.repositories.url import URLRepository

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_create_url_persists_url(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)

    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com",
        short_code="aB3xY9",
    )

    created = await repository.create(url)

    assert created.id == url.id
    assert created.original_url == "https://example.com"
    assert created.short_code == "aB3xY9"
    assert created.created_at is not None


@pytest.mark.asyncio
async def test_create_url_raises_unique_violation_on_duplicate_short_code(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)

    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/first",
            short_code="dup123",
        )
    )

    with pytest.raises(IntegrityError) as exc_info:
        await repository.create(
            URL(
                id=uuid.uuid4(),
                original_url="https://example.com/second",
                short_code="dup123",
            )
        )

    assert getattr(exc_info.value.orig, "pgcode", None) == "23505"


@pytest.mark.asyncio
async def test_get_by_short_code_returns_url(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)

    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/path",
        short_code="xY7kP2",
    )

    await repository.create(url)

    found = await repository.get_by_short_code("xY7kP2")

    assert found is not None
    assert found.id == url.id
    assert found.original_url == "https://example.com/path"


@pytest.mark.asyncio
async def test_get_by_short_code_returns_none_when_not_found(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)

    found = await repository.get_by_short_code("aB3xY9")

    assert found is None


@pytest.mark.asyncio
async def test_create_url_persists_expiration(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)
    expires_at = datetime(2027, 1, 1, tzinfo=UTC)

    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com",
        short_code="eXp123",
        expires_at=expires_at,
    )

    created = await repository.create(url)

    assert created.expires_at == expires_at


@pytest.mark.asyncio
async def test_get_by_short_code_returns_expiration(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)
    expires_at = datetime(2027, 1, 1, tzinfo=UTC)

    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/path",
        short_code="eXp456",
        expires_at=expires_at,
    )

    await repository.create(url)

    found = await repository.get_by_short_code("eXp456")

    assert found is not None
    assert found.expires_at == expires_at
