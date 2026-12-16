from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_settings, get_url_service
from app.api.v1.urls import redirect_router, router
from app.core.config import Settings
from app.core.exceptions import (
    InvalidExpirationError,
    InvalidURLError,
    ShortCodeGenerationError,
)
from app.models.url import URL
from app.services.url import CreateURLResult


def create_test_app(service: Mock) -> FastAPI:
    app = FastAPI()

    app.include_router(router, prefix="/api/v1")
    app.include_router(redirect_router)

    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        base_url="https://short.example.com",
    )

    app.dependency_overrides[get_url_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: settings

    return app


def test_create_url_returns_201_when_created():
    service = Mock()

    created_url = URL(
        id=uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
    )

    service.create_url = AsyncMock(
        return_value=CreateURLResult(url=created_url, created=True)
    )

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/path"},
    )

    assert response.status_code == 201

    assert response.json() == {
        "original_url": "https://example.com/path",
        "short_code": "aB3xY9",
        "short_url": "https://short.example.com/aB3xY9",
        "expires_at": None,
    }

    service.create_url.assert_awaited_once_with(
        original_url="https://example.com/path",
        expires_at=None,
    )


def test_create_url_returns_200_when_existing_active_url_returned():
    service = Mock()
    expires_at = datetime(2027, 6, 1, 12, 0, tzinfo=UTC)
    existing_url = URL(
        id=uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
        expires_at=expires_at,
    )

    service.create_url = AsyncMock(
        return_value=CreateURLResult(url=existing_url, created=False)
    )

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/path"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "original_url": "https://example.com/path",
        "short_code": "aB3xY9",
        "short_url": "https://short.example.com/aB3xY9",
        "expires_at": "2027-06-01T12:00:00Z",
    }


def test_redirects_to_original_url_with_security_headers():
    service = Mock()

    url = URL(
        id=uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
    )

    service.get_url = AsyncMock(return_value=url)

    app = create_test_app(service)
    client = TestClient(app)

    response = client.get(
        "/aB3xY9",
        follow_redirects=False,
    )

    assert response.status_code == 307
    assert response.headers["location"] == "https://example.com/path"
    assert response.headers["cache-control"] == "private, max-age=300"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"

    service.get_url.assert_awaited_once_with("aB3xY9")


def test_redirect_sets_no_store_cache_control_for_expiring_url():
    service = Mock()
    url = URL(
        id=uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    service.get_url = AsyncMock(return_value=url)

    app = create_test_app(service)
    client = TestClient(app)

    response = client.get("/aB3xY9", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["cache-control"] == "no-store"


def test_redirect_returns_404_when_short_code_not_found():
    service = Mock()

    service.get_url = AsyncMock(return_value=None)

    app = create_test_app(service)
    client = TestClient(app)

    response = client.get(
        "/aB3xY9",
        follow_redirects=False,
    )

    assert response.status_code == 404

    service.get_url.assert_awaited_once_with("aB3xY9")


@pytest.mark.parametrize("invalid_code", ["favicon.ico", "missing", "abc", "ab-123"])
def test_redirect_rejects_invalid_short_code_without_querying_service(
    invalid_code: str,
):
    service = Mock()
    service.get_url = AsyncMock()

    app = create_test_app(service)
    client = TestClient(app)

    response = client.get(f"/{invalid_code}", follow_redirects=False)

    assert response.status_code == 404
    service.get_url.assert_not_awaited()


def test_create_url_rejects_invalid_url():
    service = Mock()

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={"original_url": "not-a-url"},
    )

    assert response.status_code == 422
    service.create_url.assert_not_called()


def test_create_url_rejects_missing_url():
    service = Mock()

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={},
    )

    assert response.status_code == 422
    service.create_url.assert_not_called()


def test_create_url_accepts_expiration_date():
    service = Mock()

    expires_at = datetime.now(UTC) + timedelta(days=7)

    created_url = URL(
        id=uuid4(),
        original_url="https://example.com/path",
        short_code="aB3xY9",
        expires_at=expires_at,
    )

    service.create_url = AsyncMock(
        return_value=CreateURLResult(url=created_url, created=True)
    )

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={
            "original_url": "https://example.com/path",
            "expires_at": expires_at.isoformat(),
        },
    )

    assert response.status_code == 201
    assert response.json()["expires_at"] is not None

    service.create_url.assert_awaited_once_with(
        original_url="https://example.com/path",
        expires_at=expires_at,
    )


def test_create_url_returns_422_when_expiration_is_in_the_past():
    service = Mock()

    service.create_url = AsyncMock(
        side_effect=InvalidExpirationError("Expiration date must be in the future")
    )

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={
            "original_url": "https://example.com/path",
            "expires_at": "2025-01-01T00:00:00+00:00",
        },
    )

    assert response.status_code == 422


def test_create_url_returns_422_when_url_fails_security_validation():
    service = Mock()
    service.create_url = AsyncMock(
        side_effect=InvalidURLError("Target URL resolves to a private IP address")
    )

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={"original_url": "http://127.0.0.1/admin"},
    )

    assert response.status_code == 422
    assert "private" in response.json()["detail"]


def test_create_url_returns_503_when_short_code_generation_exhausted():
    service = Mock()
    service.create_url = AsyncMock(
        side_effect=ShortCodeGenerationError("Failed to generate a unique short code")
    )

    app = create_test_app(service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/path"},
    )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
