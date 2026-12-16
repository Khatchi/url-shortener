import string

import pytest

from app.core.short_code import (
    RESERVED_CODES,
    generate_short_code,
    is_valid_short_code,
)


def test_generate_short_code_has_expected_length():
    short_code = generate_short_code()

    assert len(short_code) == 6


def test_generate_short_code_uses_base62_characters():
    short_code = generate_short_code()
    base62_characters = string.ascii_letters + string.digits

    assert all(character in base62_characters for character in short_code)


def test_generate_short_code_generates_different_values():
    first = generate_short_code()
    second = generate_short_code()

    assert first != second


def test_generate_short_code_skips_reserved_codes(monkeypatch):
    # Force secrets.choice to spell "health" first, then "aB3xY9"
    sequence = iter("healthaB3xY9")
    monkeypatch.setattr(
        "app.core.short_code.secrets.choice",
        lambda _alphabet: next(sequence),
    )

    short_code = generate_short_code()

    assert short_code == "aB3xY9"
    assert short_code.lower() not in RESERVED_CODES


@pytest.mark.parametrize("code", ["aB3xY9", "000000", "ZZZZZZ", "a1B2c3"])
def test_is_valid_short_code_accepts_valid_codes(code: str):
    assert is_valid_short_code(code) is True


@pytest.mark.parametrize(
    "code",
    [
        "",
        "abc12",
        "abc1234",
        "favicon.ico",
        "ab-123",
        "ab_123",
        "ab 123",
    ],
)
def test_is_valid_short_code_rejects_invalid_codes(code: str):
    assert is_valid_short_code(code) is False
