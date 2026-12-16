import argparse
import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.logging import configure_logging
from app.db.session import create_engine, create_session_factory
from app.repositories.url import URLRepository

logger = logging.getLogger("app.cli.cleanup")

DEFAULT_BATCH_SIZE = 1000


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("batch-size must be a positive integer")
    return parsed


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.cleanup",
        description="Delete expired short URLs in batches.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print how many expired URLs would be deleted without deleting them.",
    )
    parser.add_argument(
        "--batch-size",
        type=_positive_int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Maximum rows to delete per transaction (default: {DEFAULT_BATCH_SIZE}).",
    )
    return parser.parse_args(argv)


async def cleanup_expired_urls(
    repository: URLRepository,
    *,
    dry_run: bool = False,
    batch_size: int = DEFAULT_BATCH_SIZE,
    now: datetime | None = None,
) -> int:
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    cutoff = now or datetime.now(UTC)

    if dry_run:
        count = await repository.count_expired(cutoff)
        logger.info("cleanup_dry_run", extra={"expired_count": count})
        print(f"Dry run: {count} expired URL(s) would be deleted.")
        return count

    total_deleted = 0
    batches = 0
    while True:
        deleted = await repository.delete_expired_batch(cutoff, batch_size)
        if deleted == 0:
            break
        total_deleted += deleted
        batches += 1
        if deleted < batch_size:
            break

    logger.info(
        "cleanup_completed",
        extra={
            "deleted_count": total_deleted,
            "batches": batches,
            "batch_size": batch_size,
        },
    )
    print(f"Deleted {total_deleted} expired URL(s).")
    return total_deleted


async def run_cleanup(
    *,
    dry_run: bool = False,
    batch_size: int = DEFAULT_BATCH_SIZE,
    settings: Settings | None = None,
) -> int:
    resolved_settings = settings or Settings()  # type: ignore[call-arg]
    configure_logging(resolved_settings.log_level)

    engine = create_engine(resolved_settings)
    session_factory = create_session_factory(engine)
    repository = URLRepository(session_factory)

    try:
        return await cleanup_expired_urls(
            repository,
            dry_run=dry_run,
            batch_size=batch_size,
        )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    asyncio.run(
        run_cleanup(
            dry_run=args.dry_run,
            batch_size=args.batch_size,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
