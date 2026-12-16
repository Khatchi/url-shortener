from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.url_validator import URLValidator
from app.repositories.url import URLRepository
from app.services.url import URLService


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_url_validator(
    settings: Settings = Depends(get_settings),
) -> URLValidator:
    return URLValidator(
        base_url=settings.base_url,
        allow_private_urls=settings.allow_private_urls,
        dns_timeout_seconds=settings.dns_timeout_seconds,
    )


def get_url_service(
    request: Request,
    url_validator: URLValidator = Depends(get_url_validator),
) -> URLService:
    session_factory: async_sessionmaker[AsyncSession] = (
        request.app.state.session_factory
    )

    repository = URLRepository(session_factory)

    return URLService(repository=repository, url_validator=url_validator)
