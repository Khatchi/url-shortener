class URLShortenerError(Exception):
    """Base exception for URL shortener domain errors."""


class InvalidURLError(URLShortenerError):
    """Raised when a target URL violates security or format rules."""


class InvalidExpirationError(URLShortenerError):
    """Raised when an expiration timestamp is invalid or not in the future."""


class ShortCodeGenerationError(URLShortenerError):
    """Raised when a unique short code cannot be generated after max retries."""
