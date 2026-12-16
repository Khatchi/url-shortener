import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_load_from_environment(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/url_shortener",
    )
    monkeypatch.setenv("BASE_URL", "http://localhost:8000")

    settings = Settings(_env_file=None)

    assert (
        settings.database_url
        == "postgresql+asyncpg://postgres:postgres@localhost:5432/url_shortener"
    )
    assert settings.base_url == "http://localhost:8000"
    assert settings.allow_private_urls is False
    assert settings.dns_timeout_seconds == 2.0


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_base_url_defaults_to_localhost(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/url_shortener",
    )
    monkeypatch.delenv("BASE_URL", raising=False)

    settings = Settings(_env_file=None)

    assert settings.base_url == "http://localhost:8000"


def test_test_database_url_is_loaded(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://testuser:testpass@localhost:5432/url_shortener",
    )
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://testuser:testpass@localhost:5432/url_shortener_test",
    )

    settings = Settings(_env_file=None)

    assert (
        settings.test_database_url
        == "postgresql+asyncpg://testuser:testpass@localhost:5432/url_shortener_test"
    )


def test_allow_private_urls_can_be_enabled(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/url_shortener",
    )
    monkeypatch.setenv("ALLOW_PRIVATE_URLS", "true")

    settings = Settings(_env_file=None)

    assert settings.allow_private_urls is True


def test_invalid_base_url_raises_validation_error():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+asyncpg://postgres:postgres@localhost:5432/db",
            base_url="ftp://not-http.example.com",
        )


def test_docs_enabled_defaults_based_on_environment():
    dev = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://postgres:postgres@localhost:5432/db",
        environment="development",
    )
    prod = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://postgres:postgres@localhost:5432/db",
        environment="production",
    )
    prod_override = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://postgres:postgres@localhost:5432/db",
        environment="production",
        enable_docs=True,
    )

    assert dev.docs_enabled is True
    assert prod.docs_enabled is False
    assert prod_override.docs_enabled is True
