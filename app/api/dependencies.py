from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import URLCache
from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.url_validator import URLValidator
from app.repositories.url import URLRepository
from app.services.url import URLService


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_url_cache(request: Request) -> URLCache | None:
    cache: URLCache | None = getattr(request.app.state, "url_cache", None)
    return cache


def get_rate_limiter(request: Request) -> RateLimiter | None:
    limiter: RateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    return limiter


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
    url_cache: URLCache | None = Depends(get_url_cache),
) -> URLService:
    session_factory: async_sessionmaker[AsyncSession] = (
        request.app.state.session_factory
    )

    repository = URLRepository(session_factory)

    return URLService(
        repository=repository,
        url_validator=url_validator,
        cache=url_cache,
    )


def _client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        first_ip = forwarded_for.split(",")[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def enforce_create_rate_limit(
    request: Request,
    settings: Settings = Depends(get_settings),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
) -> None:
    if not settings.rate_limit_enabled or rate_limiter is None:
        return

    result = await rate_limiter.check(
        key=f"create:{_client_ip(request)}",
        limit=settings.rate_limit_create_per_minute,
    )
    if not result.allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={
                "Retry-After": str(result.retry_after),
                "X-RateLimit-Limit": str(result.limit),
                "X-RateLimit-Remaining": "0",
            },
        )


async def enforce_redirect_rate_limit(
    request: Request,
    settings: Settings = Depends(get_settings),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
) -> None:
    if not settings.rate_limit_enabled or rate_limiter is None:
        return

    result = await rate_limiter.check(
        key=f"redirect:{_client_ip(request)}",
        limit=settings.rate_limit_redirect_per_minute,
    )
    if not result.allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={
                "Retry-After": str(result.retry_after),
                "X-RateLimit-Limit": str(result.limit),
                "X-RateLimit-Remaining": "0",
            },
        )
