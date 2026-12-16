from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_url_validator
from app.core.config import Settings
from app.core.url_validator import URLValidator
from app.db.base import Base
from app.db.session import create_engine, create_session_factory
from app.main import create_app
from app.models.url import URL
from app.repositories.url import URLRepository


async def _public_resolver(_hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_create_url_with_real_application():
    settings = Settings()

    if settings.test_database_url is None:
        pytest.fail("TEST_DATABASE_URL is not configured")

    test_settings = Settings(
        _env_file=None,
        database_url=settings.test_database_url,
        base_url="http://localhost:8000",
    )

    engine = create_engine(test_settings)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    try:
        app = create_app(test_settings)
        app.dependency_overrides[get_url_validator] = lambda: URLValidator(
            base_url=test_settings.base_url,
            resolver=_public_resolver,
        )

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/urls",
                json={"original_url": "https://example.com/path"},
            )

        assert response.status_code == 201

        data = response.json()

        assert data["original_url"] == "https://example.com/path"
        assert len(data["short_code"]) == 6
        assert data["short_url"] == (f"http://localhost:8000/{data['short_code']}")
    finally:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)

        await engine.dispose()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redirect_with_real_application():
    settings = Settings()

    if settings.test_database_url is None:
        pytest.fail("TEST_DATABASE_URL is not configured")

    test_settings = Settings(
        _env_file=None,
        database_url=settings.test_database_url,
        base_url="http://localhost:8000",
    )

    engine = create_engine(test_settings)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    try:
        app = create_app(test_settings)
        app.dependency_overrides[get_url_validator] = lambda: URLValidator(
            base_url=test_settings.base_url,
            resolver=_public_resolver,
        )

        with TestClient(app) as client:
            create_response = client.post(
                "/api/v1/urls",
                json={"original_url": "https://example.com/path"},
            )

            assert create_response.status_code == 201

            short_code = create_response.json()["short_code"]

            redirect_response = client.get(
                f"/{short_code}",
                follow_redirects=False,
            )

        assert redirect_response.status_code == 307
        assert redirect_response.headers["location"] == ("https://example.com/path")
    finally:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)

        await engine.dispose()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_expired_url_returns_404_with_real_application():
    settings = Settings()

    if settings.test_database_url is None:
        pytest.fail("TEST_DATABASE_URL is not configured")

    test_settings = Settings(
        _env_file=None,
        database_url=settings.test_database_url,
        base_url="http://localhost:8000",
    )

    engine = create_engine(test_settings)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    try:
        session_factory = create_session_factory(engine)
        repository = URLRepository(session_factory)
        await repository.create(
            URL(
                original_url="https://example.com/expired",
                short_code="eXp999",
                expires_at=datetime.now(UTC) - timedelta(minutes=5),
            )
        )

        app = create_app(test_settings)
        with TestClient(app) as client:
            response = client.get("/eXp999", follow_redirects=False)

        assert response.status_code == 404
    finally:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)

        await engine.dispose()
