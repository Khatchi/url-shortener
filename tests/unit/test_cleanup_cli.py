from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest

from app.cli.cleanup import cleanup_expired_urls, main, parse_args


def test_parse_args_defaults_and_flags():
    default_args = parse_args([])
    assert default_args.dry_run is False
    assert default_args.batch_size == 1000

    custom_args = parse_args(["--dry-run", "--batch-size", "250"])
    assert custom_args.dry_run is True
    assert custom_args.batch_size == 250


def test_parse_args_rejects_non_positive_batch_size():
    with pytest.raises(SystemExit):
        parse_args(["--batch-size", "0"])


@pytest.mark.asyncio
async def test_cleanup_dry_run_counts_without_deleting(capsys):
    repository = Mock()
    repository.count_expired = AsyncMock(return_value=7)
    repository.delete_expired_batch = AsyncMock()
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    result = await cleanup_expired_urls(repository, dry_run=True, now=now)

    assert result == 7
    repository.count_expired.assert_awaited_once_with(now)
    repository.delete_expired_batch.assert_not_awaited()
    assert "Dry run: 7 expired URL(s) would be deleted." in capsys.readouterr().out


@pytest.mark.asyncio
async def test_cleanup_deletes_in_batches_until_done(capsys):
    repository = Mock()
    repository.delete_expired_batch = AsyncMock(side_effect=[2, 2, 1])
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    result = await cleanup_expired_urls(
        repository,
        dry_run=False,
        batch_size=2,
        now=now,
    )

    assert result == 5
    assert repository.delete_expired_batch.await_count == 3
    assert "Deleted 5 expired URL(s)." in capsys.readouterr().out


@pytest.mark.asyncio
async def test_cleanup_handles_zero_expired_rows_idempotently(capsys):
    repository = Mock()
    repository.delete_expired_batch = AsyncMock(return_value=0)

    result = await cleanup_expired_urls(repository, batch_size=100)

    assert result == 0
    assert repository.delete_expired_batch.await_count == 1
    assert "Deleted 0 expired URL(s)." in capsys.readouterr().out


@pytest.mark.asyncio
async def test_cleanup_rejects_invalid_batch_size():
    repository = Mock()

    with pytest.raises(ValueError, match="batch_size must be at least 1"):
        await cleanup_expired_urls(repository, batch_size=0)


def test_main_invokes_run_cleanup(monkeypatch):
    mock_run = AsyncMock(return_value=3)
    monkeypatch.setattr("app.cli.cleanup.run_cleanup", mock_run)

    exit_code = main(["--dry-run", "--batch-size", "50"])

    assert exit_code == 0
    mock_run.assert_awaited_once_with(dry_run=True, batch_size=50)
