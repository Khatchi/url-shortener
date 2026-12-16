from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import RedirectResponse
from pydantic import HttpUrl

from app.api.dependencies import (
    enforce_create_rate_limit,
    enforce_redirect_rate_limit,
    get_settings,
    get_url_service,
)
from app.core.config import Settings
from app.core.exceptions import (
    InvalidExpirationError,
    InvalidURLError,
    ShortCodeGenerationError,
)
from app.core.short_code import is_valid_short_code
from app.schemas.url import CreateURLRequest, CreateURLResponse
from app.services.url import URLService

router = APIRouter()
redirect_router = APIRouter()


@router.post(
    "/urls",
    response_model=CreateURLResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_create_rate_limit)],
    responses={
        200: {
            "model": CreateURLResponse,
            "description": "Existing active short URL returned (idempotent)",
        },
        201: {
            "model": CreateURLResponse,
            "description": "New short URL created",
        },
    },
)
async def create_url(
    request: CreateURLRequest,
    response: Response,
    service: URLService = Depends(get_url_service),
    settings: Settings = Depends(get_settings),
) -> CreateURLResponse:
    try:
        result = await service.create_url(
            original_url=str(request.original_url),
            expires_at=request.expires_at,
        )
    except (InvalidURLError, InvalidExpirationError) as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    except ShortCodeGenerationError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
            headers={"Retry-After": "1"},
        ) from exc

    response.status_code = (
        status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
    )
    url = result.url

    return CreateURLResponse(
        original_url=HttpUrl(url.original_url),
        short_code=url.short_code,
        short_url=f"{settings.base_url.rstrip('/')}/{url.short_code}",
        expires_at=url.expires_at,
    )


@redirect_router.get(
    "/{short_code}",
    dependencies=[Depends(enforce_redirect_rate_limit)],
)
async def redirect_to_url(
    short_code: str,
    service: URLService = Depends(get_url_service),
) -> RedirectResponse:
    if not is_valid_short_code(short_code):
        raise HTTPException(status_code=404, detail="URL not found")

    url = await service.get_url(short_code)
    if url is None:
        raise HTTPException(status_code=404, detail="URL not found")

    cache_control = "no-store" if url.expires_at is not None else "private, max-age=300"

    return RedirectResponse(
        url=url.original_url,
        status_code=307,
        headers={
            "Cache-Control": cache_control,
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )
