from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import get_url_service
from app.core.config import Settings
from app.main import create_app
from app.models.url import URL
from app.services.url import CreateURLResult


def test_create_app_starts_successfully():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        base_url="http://localhost:8000",
        redis_url=None,
    )

    app = create_app(settings)

    assert app.state.settings is settings

    with TestClient(app):
        assert app.state.session_factory is not None


def test_create_app_uses_injected_settings_base_url():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        base_url="https://custom.short.test/",
        redis_url=None,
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
        response = client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/path"},
        )

    assert response.status_code == 201
    assert response.json()["short_url"] == "https://custom.short.test/aB3xY9"
