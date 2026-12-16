from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.url import URL


class URLRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(self, url: URL) -> URL:
        async with self._session_factory() as session:
            session.add(url)
            await session.commit()
            return url

    async def get_by_short_code(self, short_code: str) -> URL | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(URL).where(URL.short_code == short_code)
            )
            return result.scalar_one_or_none()

    async def get_by_original_url(self, original_url: str) -> URL | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(URL).where(URL.original_url == original_url)
            )
            return result.scalar_one_or_none()

    async def delete_expired_by_original_url(
        self, original_url: str, now: datetime
    ) -> int:
        async with self._session_factory() as session:
            result = cast(
                CursorResult[Any],
                await session.execute(
                    delete(URL).where(
                        URL.original_url == original_url,
                        URL.expires_at.is_not(None),
                        URL.expires_at <= now,
                    )
                ),
            )
            await session.commit()
            return result.rowcount or 0

    async def count_expired(self, now: datetime) -> int:
        async with self._session_factory() as session:
            result = await session.execute(
                select(func.count())
                .select_from(URL)
                .where(
                    URL.expires_at.is_not(None),
                    URL.expires_at <= now,
                )
            )
            return int(result.scalar_one())

    async def delete_expired_batch(self, now: datetime, batch_size: int) -> int:
        async with self._session_factory() as session:
            batch_ids = (
                select(URL.id)
                .where(
                    URL.expires_at.is_not(None),
                    URL.expires_at <= now,
                )
                .limit(batch_size)
                .scalar_subquery()
            )
            result = cast(
                CursorResult[Any],
                await session.execute(delete(URL).where(URL.id.in_(batch_ids))),
            )
            await session.commit()
            return result.rowcount or 0

    async def delete_expired(self, now: datetime) -> int:
        async with self._session_factory() as session:
            result = cast(
                CursorResult[Any],
                await session.execute(
                    delete(URL).where(
                        URL.expires_at.is_not(None),
                        URL.expires_at <= now,
                    )
                ),
            )
            await session.commit()
            return result.rowcount or 0
