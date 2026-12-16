import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Sequence
from urllib.parse import urlparse

from app.core.exceptions import InvalidURLError

DNSResolver = Callable[[str], Awaitable[Sequence[str]]]

_ALLOWED_SCHEMES = frozenset({"http", "https"})


def _is_disallowed_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


def _normalize_host(hostname: str) -> str:
    return hostname.strip().rstrip(".").lower()


async def _default_resolve_host(hostname: str, timeout: float) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await asyncio.wait_for(
        loop.getaddrinfo(hostname, None, type=socket.SOCK_STREAM),
        timeout=timeout,
    )
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and isinstance(sockaddr[0], str):
            addresses.append(sockaddr[0])
    return addresses


class URLValidator:
    """Validates target URLs against redirect loops, credential phishing, and SSRF/private IPs.

    Note on DNS rebinding:
        If this service ever performs server-side HTTP fetches (e.g., link previews),
        callers must re-validate the resolved IP with ``validate_ip`` at connection time
        rather than relying solely on creation-time validation.
    """

    def __init__(
        self,
        base_url: str,
        allow_private_urls: bool = False,
        dns_timeout_seconds: float = 2.0,
        resolver: DNSResolver | None = None,
    ) -> None:
        parsed_base = urlparse(base_url)
        self._base_host = (
            _normalize_host(parsed_base.hostname) if parsed_base.hostname else None
        )
        self._allow_private_urls = allow_private_urls
        self._dns_timeout_seconds = dns_timeout_seconds
        self._resolver = resolver

    @staticmethod
    def validate_ip(ip_str: str) -> None:
        """Raise InvalidURLError if ``ip_str`` is a non-global (private/loopback/reserved) IP."""
        try:
            if _is_disallowed_ip(ip_str):
                raise InvalidURLError(
                    "Target URL resolves to a private, loopback, link-local, or reserved IP address"
                )
        except ValueError as exc:
            raise InvalidURLError("Target URL contains an invalid IP address") from exc

    async def _resolve(self, hostname: str) -> Sequence[str]:
        if self._resolver is not None:
            return await self._resolver(hostname)
        return await _default_resolve_host(hostname, self._dns_timeout_seconds)

    async def validate(self, url: str) -> None:
        parsed = urlparse(url)

        if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
            raise InvalidURLError("Only HTTP and HTTPS URLs are allowed")

        if parsed.username is not None or parsed.password is not None:
            raise InvalidURLError("URLs with embedded credentials are not allowed")

        if not parsed.hostname:
            raise InvalidURLError("URL must include a valid hostname")

        host = _normalize_host(parsed.hostname)

        if self._base_host and host == self._base_host:
            raise InvalidURLError("Cannot shorten URLs pointing to this service")

        if self._allow_private_urls:
            return

        # Check IP literal directly (covers IPv4, IPv6, and IPv4-mapped IPv6).
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            self.validate_ip(host)
            return

        # Resolve DNS hostname and verify every returned IP is globally routable.
        try:
            resolved_ips = await self._resolve(host)
        except (TimeoutError, OSError) as exc:
            raise InvalidURLError("Target URL hostname could not be resolved") from exc

        if not resolved_ips:
            raise InvalidURLError("Target URL hostname could not be resolved")

        for ip_str in resolved_ips:
            self.validate_ip(ip_str)
