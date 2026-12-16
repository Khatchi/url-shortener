from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import get_url_service
from app.core.cache import URLCache
from app.core.config import Settings
from app.main import create_app
from app.models.url import URL
from app.services.url import CreateURLResult


def _mock_engine(*, healthy: bool = True) -> Mock:
    connection = AsyncMock()
    if healthy:
        connection.execute = AsyncMock(return_value=1)
    else:
        connection.execute = AsyncMock(side_effect=RuntimeError("db down"))

    @asynccontextmanager
    async def connect():
        yield connection

    engine = Mock()
    engine.connect = connect
    return engine


def test_health_endpoint_returns_ok_and_request_id():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        base_url="http://localhost:8000",
        redis_url=None,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/health", headers={"X-Request-ID": "trace-42"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"] == "trace-42"


def test_ready_returns_200_when_db_ok_and_redis_disabled():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        redis_url=None,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        app.state.engine = _mock_engine(healthy=True)
        app.state.url_cache = URLCache(redis_client=None)
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {"database": "ok", "redis": "disabled"},
    }


def test_ready_returns_200_degraded_when_redis_down():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        redis_url=None,
    )
    app = create_app(settings)
    redis = AsyncMock()
    redis.ping.side_effect = OSError("redis unreachable")

    with TestClient(app) as client:
        app.state.engine = _mock_engine(healthy=True)
        app.state.url_cache = URLCache(redis_client=redis)
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded",
        "checks": {"database": "ok", "redis": "degraded"},
    }


def test_ready_returns_503_when_database_down():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        redis_url=None,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        app.state.engine = _mock_engine(healthy=False)
        app.state.url_cache = URLCache(redis_client=None)
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"database": "error", "redis": "disabled"},
    }


def test_rate_limit_enforced_on_create_endpoint():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        redis_url=None,
        rate_limit_enabled=True,
        rate_limit_create_per_minute=2,
    )
    app = create_app(settings)
    service = Mock()
    service.create_url = AsyncMock(
        return_value=CreateURLResult(
            url=URL(
                id=uuid4(),
                original_url="https://example.com/path",
                short_code="aB3xY9",
            ),
            created=True,
        )
    )
    app.dependency_overrides[get_url_service] = lambda: service

    with TestClient(app) as client:
        r1 = client.post(
            "/api/v1/urls", json={"original_url": "https://example.com/path"}
        )
        r2 = client.post(
            "/api/v1/urls", json={"original_url": "https://example.com/path"}
        )
        r3 = client.post(
            "/api/v1/urls", json={"original_url": "https://example.com/path"}
        )

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 429
    assert int(r3.headers["retry-after"]) >= 1
    assert r3.headers["x-ratelimit-limit"] == "2"


def test_rate_limit_enforced_on_redirect_endpoint():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        redis_url=None,
        rate_limit_enabled=True,
        rate_limit_redirect_per_minute=1,
    )
    app = create_app(settings)
    service = Mock()
    service.get_url = AsyncMock(
        return_value=URL(
            id=uuid4(),
            original_url="https://example.com/path",
            short_code="aB3xY9",
        )
    )
    app.dependency_overrides[get_url_service] = lambda: service

    with TestClient(app) as client:
        r1 = client.get("/aB3xY9", follow_redirects=False)
        r2 = client.get("/aB3xY9", follow_redirects=False)

    assert r1.status_code == 307
    assert r2.status_code == 429


def test_docs_disabled_by_default_in_production():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        redis_url=None,
        environment="production",
    )
    app = create_app(settings)

    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None
