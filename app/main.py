from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app.api.health import health_router
from app.api.middleware import RequestContextMiddleware
from app.api.v1.urls import redirect_router, router
from app.core.cache import URLCache
from app.core.config import Settings
from app.core.logging import configure_logging
from app.core.rate_limit import RateLimiter
from app.db.session import create_engine, create_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()  # type: ignore[call-arg]
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        session_factory = create_session_factory(engine)

        redis_client: Redis | None = None
        if settings.redis_url:
            redis_client = Redis.from_url(
                settings.redis_url,
                socket_connect_timeout=settings.redis_socket_timeout,
                socket_timeout=settings.redis_socket_timeout,
                decode_responses=False,
            )

        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.redis_client = redis_client
        app.state.url_cache = URLCache(
            redis_client=redis_client,
            default_ttl_seconds=settings.cache_ttl_seconds,
        )
        app.state.rate_limiter = RateLimiter(redis_client=redis_client)

        yield

        if redis_client is not None:
            await redis_client.aclose()
        await engine.dispose()

    docs_url = "/docs" if settings.docs_enabled else None
    redoc_url = "/redoc" if settings.docs_enabled else None
    openapi_url = "/openapi.json" if settings.docs_enabled else None

    app = FastAPI(
        title="URL Shortener API",
        version="0.1.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.url_cache = URLCache(
        redis_client=None,
        default_ttl_seconds=settings.cache_ttl_seconds,
    )
    app.state.rate_limiter = RateLimiter(redis_client=None)

    app.add_middleware(RequestContextMiddleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )

    app.include_router(health_router)
    app.include_router(router, prefix="/api/v1")
    app.include_router(redirect_router)

    return app
