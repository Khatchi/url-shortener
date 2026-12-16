from types import SimpleNamespace

from fastapi import Request

from app.api.dependencies import get_settings, get_url_service, get_url_validator
from app.core.cache import URLCache
from app.core.config import Settings
from app.core.url_validator import URLValidator
from app.repositories.url import URLRepository
from app.services.url import URLService


def test_get_settings_returns_app_state_settings():
    expected_settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        base_url="https://sho.rt",
    )
    app = SimpleNamespace(state=SimpleNamespace(settings=expected_settings))
    request = Request({"type": "http", "app": app})

    assert get_settings(request) is expected_settings


def test_get_url_validator_uses_settings():
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test",
        base_url="https://sho.rt",
        allow_private_urls=True,
        dns_timeout_seconds=1.5,
    )

    validator = get_url_validator(settings)

    assert isinstance(validator, URLValidator)
    assert validator._allow_private_urls is True
    assert validator._dns_timeout_seconds == 1.5


def test_get_url_service_builds_service_from_session_factory():
    session_factory = object()
    validator = URLValidator(base_url="https://sho.rt")
    cache = URLCache(redis_client=None)

    app = SimpleNamespace(
        state=SimpleNamespace(
            session_factory=session_factory,
        )
    )

    request = Request(
        {
            "type": "http",
            "app": app,
        }
    )

    service = get_url_service(request, url_validator=validator, url_cache=cache)

    assert isinstance(service, URLService)
    assert isinstance(service._repository, URLRepository)
    assert service._repository._session_factory is session_factory
    assert service._url_validator is validator
    assert service._cache is cache
