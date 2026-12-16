from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import HttpUrl

from app.api.dependencies import get_settings, get_url_service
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


@router.post("/urls", response_model=CreateURLResponse, status_code=201)
async def create_url(
    request: CreateURLRequest,
    service: URLService = Depends(get_url_service),
    settings: Settings = Depends(get_settings),
) -> CreateURLResponse:
    try:
        url = await service.create_url(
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

    return CreateURLResponse(
        original_url=HttpUrl(url.original_url),
        short_code=url.short_code,
        short_url=f"{settings.base_url.rstrip('/')}/{url.short_code}",
    )


@redirect_router.get("/{short_code}")
async def redirect_to_url(
    short_code: str,
    service: URLService = Depends(get_url_service),
) -> RedirectResponse:
    if not is_valid_short_code(short_code):
        raise HTTPException(status_code=404, detail="URL not found")

    url = await service.get_url(short_code)
    if url is None:
        raise HTTPException(status_code=404, detail="URL not found")

    return RedirectResponse(
        url=url.original_url,
        status_code=307,
    )
