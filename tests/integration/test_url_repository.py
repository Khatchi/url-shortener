import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cli.cleanup import cleanup_expired_urls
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
async def test_create_url_raises_unique_violation_on_duplicate_original_url(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)

    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/duplicate",
            short_code="code01",
        )
    )

    with pytest.raises(IntegrityError) as exc_info:
        await repository.create(
            URL(
                id=uuid.uuid4(),
                original_url="https://example.com/duplicate",
                short_code="code02",
            )
        )

    assert getattr(exc_info.value.orig, "pgcode", None) == "23505"
    assert "uq_urls_original_url" in str(exc_info.value.orig)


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
async def test_get_by_original_url_returns_url(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)

    url = URL(
        id=uuid.uuid4(),
        original_url="https://example.com/lookup",
        short_code="lKp123",
    )

    await repository.create(url)

    found = await repository.get_by_original_url("https://example.com/lookup")

    assert found is not None
    assert found.short_code == "lKp123"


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


@pytest.mark.asyncio
async def test_delete_expired_by_original_url_only_deletes_expired(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)
    now = datetime.now(UTC)

    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/expired",
            short_code="exp001",
            expires_at=now - timedelta(minutes=1),
        )
    )
    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/active",
            short_code="act001",
            expires_at=now + timedelta(hours=1),
        )
    )

    deleted_expired = await repository.delete_expired_by_original_url(
        "https://example.com/expired", now
    )
    deleted_active = await repository.delete_expired_by_original_url(
        "https://example.com/active", now
    )

    assert deleted_expired == 1
    assert deleted_active == 0
    assert await repository.get_by_short_code("exp001") is None
    assert await repository.get_by_short_code("act001") is not None


@pytest.mark.asyncio
async def test_delete_expired_removes_all_expired_rows(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)
    now = datetime.now(UTC)

    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/old-1",
            short_code="old001",
            expires_at=now - timedelta(hours=2),
        )
    )
    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/keep",
            short_code="kep001",
            expires_at=None,
        )
    )

    deleted = await repository.delete_expired(now)

    assert deleted == 1
    assert await repository.get_by_short_code("old001") is None
    assert await repository.get_by_short_code("kep001") is not None


@pytest.mark.asyncio
async def test_cleanup_cli_dry_run_and_batched_deletion_preserves_active_links(
    session_factory: async_sessionmaker[AsyncSession],
):
    repository = URLRepository(session_factory)
    now = datetime.now(UTC)

    for idx in range(5):
        await repository.create(
            URL(
                id=uuid.uuid4(),
                original_url=f"https://example.com/expired-{idx}",
                short_code=f"exp00{idx}",
                expires_at=now - timedelta(minutes=idx + 1),
            )
        )

    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/future",
            short_code="fut001",
            expires_at=now + timedelta(hours=1),
        )
    )
    await repository.create(
        URL(
            id=uuid.uuid4(),
            original_url="https://example.com/permanent",
            short_code="prm001",
            expires_at=None,
        )
    )

    # Dry run counts 5 expired rows without deleting any.
    would_delete = await cleanup_expired_urls(
        repository, dry_run=True, batch_size=2, now=now
    )
    assert would_delete == 5
    assert await repository.count_expired(now) == 5

    # Batched deletion removes all 5 expired rows in batches of 2.
    deleted = await cleanup_expired_urls(
        repository, dry_run=False, batch_size=2, now=now
    )
    assert deleted == 5
    assert await repository.count_expired(now) == 0

    # Active and non-expiring links are untouched.
    assert await repository.get_by_short_code("fut001") is not None
    assert await repository.get_by_short_code("prm001") is not None

    # Safe to run repeatedly (idempotent).
    second_run = await cleanup_expired_urls(
        repository, dry_run=False, batch_size=2, now=now
    )
    assert second_run == 0
