import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.api.dependencies import get_url_validator
from app.core.config import Settings
from app.core.url_validator import URLValidator
from app.db.base import Base
from app.db.session import create_engine, create_session_factory
from app.main import create_app
from app.models.url import URL
from app.repositories.url import URLRepository

pytestmark = pytest.mark.integration


async def _public_resolver(_hostname: str) -> list[str]:
    return ["93.184.216.34"]


@asynccontextmanager
async def _real_app_client() -> AsyncIterator[tuple[httpx.AsyncClient, URLRepository]]:
    settings = Settings()  # type: ignore[call-arg]
    if settings.test_database_url is None:
        pytest.fail("TEST_DATABASE_URL is not configured")

    test_settings = Settings(
        _env_file=None,
        database_url=settings.test_database_url,
        base_url="http://localhost:8000",
        redis_url=None,
    )

    engine = create_engine(test_settings)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    repository = URLRepository(create_session_factory(engine))

    try:
        app = create_app(test_settings)
        app.dependency_overrides[get_url_validator] = lambda: URLValidator(
            base_url=test_settings.base_url,
            resolver=_public_resolver,
        )

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            yield client, repository
    finally:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest.mark.asyncio
async def test_create_url_with_real_application():
    async with _real_app_client() as (client, _repo):
        response = await client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/path"},
        )

    assert response.status_code == 201
    data = response.json()
    assert data["original_url"] == "https://example.com/path"
    assert len(data["short_code"]) == 6
    assert data["short_url"] == f"http://localhost:8000/{data['short_code']}"
    assert data["expires_at"] is None


@pytest.mark.asyncio
async def test_duplicate_url_is_idempotent_returning_201_then_200():
    async with _real_app_client() as (client, _repo):
        first = await client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/idempotent"},
        )
        second = await client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/idempotent"},
        )

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json() == first.json()


@pytest.mark.asyncio
async def test_concurrent_duplicate_url_requests_return_same_short_code():
    async with _real_app_client() as (client, _repo):
        responses = await asyncio.gather(
            client.post(
                "/api/v1/urls",
                json={"original_url": "https://example.com/concurrent"},
            ),
            client.post(
                "/api/v1/urls",
                json={"original_url": "https://example.com/concurrent"},
            ),
        )

    status_codes = sorted(r.status_code for r in responses)
    assert status_codes == [200, 201]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
async def test_expired_url_is_replaced_when_resubmitted():
    async with _real_app_client() as (client, repo):
        await repo.create(
            URL(
                original_url="https://example.com/renew",
                short_code="old999",
                expires_at=datetime.now(UTC) - timedelta(minutes=5),
            )
        )

        response = await client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/renew"},
        )

    assert response.status_code == 201
    data = response.json()
    assert data["short_code"] != "old999"
    assert data["original_url"] == "https://example.com/renew"


@pytest.mark.asyncio
async def test_redirect_with_real_application():
    async with _real_app_client() as (client, _repo):
        create_response = await client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/path"},
        )
        assert create_response.status_code == 201
        short_code = create_response.json()["short_code"]

        redirect_response = await client.get(
            f"/{short_code}",
            follow_redirects=False,
        )

    assert redirect_response.status_code == 307
    assert redirect_response.headers["location"] == "https://example.com/path"
    assert redirect_response.headers["referrer-policy"] == "no-referrer"
    assert redirect_response.headers["x-content-type-options"] == "nosniff"
    assert redirect_response.headers["cache-control"] == "private, max-age=300"


@pytest.mark.asyncio
async def test_expired_url_returns_404_with_real_application():
    async with _real_app_client() as (client, repo):
        await repo.create(
            URL(
                original_url="https://example.com/expired",
                short_code="eXp999",
                expires_at=datetime.now(UTC) - timedelta(minutes=5),
            )
        )

        response = await client.get("/eXp999", follow_redirects=False)

    assert response.status_code == 404
