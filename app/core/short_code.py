import re
import secrets
import string

_ALPHABET = string.ascii_letters + string.digits
_SHORT_CODE_LENGTH = 6
SHORT_CODE_PATTERN = re.compile(rf"^[A-Za-z0-9]{{{_SHORT_CODE_LENGTH}}}$")

# Lowercased 6-character system/common paths that should never be issued as short codes.
RESERVED_CODES: frozenset[str] = frozenset(
    {
        "health",
        "status",
        "signin",
        "signup",
        "logout",
        "admins",
        "static",
        "assets",
        "robots",
        "search",
    }
)


def is_valid_short_code(short_code: str) -> bool:
    return bool(SHORT_CODE_PATTERN.fullmatch(short_code))


def generate_short_code() -> str:
    while True:
        code = "".join(secrets.choice(_ALPHABET) for _ in range(_SHORT_CODE_LENGTH))
        if code.lower() not in RESERVED_CODES:
            return code
