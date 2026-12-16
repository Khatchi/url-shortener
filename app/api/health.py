import logging
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.cache import URLCache

logger = logging.getLogger("app.health")

health_router = APIRouter(tags=["health"])


@health_router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@health_router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    engine: AsyncEngine = request.app.state.engine
    cache: URLCache | None = getattr(request.app.state, "url_cache", None)

    db_status = "ok"
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("database_readiness_failed", extra={"error": str(exc)})
        db_status = "error"

    redis_status = await cache.ping() if cache is not None else "disabled"

    checks: dict[str, Any] = {
        "database": db_status,
        "redis": redis_status,
    }

    if db_status != "ok":
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "checks": checks},
        )

    overall = "degraded" if redis_status == "degraded" else "ok"
    return JSONResponse(
        status_code=200,
        content={"status": overall, "checks": checks},
    )
