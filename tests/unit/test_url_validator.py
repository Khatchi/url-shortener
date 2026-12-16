import pytest

from app.core.exceptions import InvalidURLError
from app.core.url_validator import URLValidator


async def _public_resolver(_hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.asyncio
async def test_validator_accepts_public_https_url():
    validator = URLValidator(
        base_url="https://sho.rt",
        resolver=_public_resolver,
    )

    await validator.validate("https://example.com/path?a=1")


@pytest.mark.asyncio
async def test_validator_accepts_public_ipv6_url():
    validator = URLValidator(
        base_url="https://sho.rt",
        resolver=_public_resolver,
    )

    await validator.validate("https://[2606:2800:220:1:248:1893:25c8:1946]/")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "javascript:alert(1)",
        "file:///etc/passwd",
    ],
)
async def test_validator_rejects_non_http_schemes(url: str):
    validator = URLValidator(base_url="https://sho.rt", resolver=_public_resolver)

    with pytest.raises(InvalidURLError, match="Only HTTP and HTTPS"):
        await validator.validate(url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "https://user:pass@example.com/path",
        "https://trusted.com@evil.com/",
    ],
)
async def test_validator_rejects_embedded_credentials(url: str):
    validator = URLValidator(base_url="https://sho.rt", resolver=_public_resolver)

    with pytest.raises(InvalidURLError, match="embedded credentials"):
        await validator.validate(url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "https://sho.rt/abc123",
        "http://SHO.RT/xyz789",
        "https://sho.rt./abc123",
    ],
)
async def test_validator_rejects_self_redirect(url: str):
    validator = URLValidator(
        base_url="https://sho.rt",
        allow_private_urls=True,
        resolver=_public_resolver,
    )

    with pytest.raises(InvalidURLError, match="pointing to this service"):
        await validator.validate(url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[fc00::1]/",
        "http://[fe80::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/",
    ],
)
async def test_validator_rejects_private_and_reserved_ip_literals(url: str):
    validator = URLValidator(base_url="https://sho.rt", resolver=_public_resolver)

    with pytest.raises(InvalidURLError, match="private, loopback, link-local"):
        await validator.validate(url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "resolved_ips",
    [
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["93.184.216.34", "10.0.0.5"],
        ["::1"],
        ["::ffff:192.168.1.1"],
    ],
)
async def test_validator_rejects_dns_resolving_to_private_ip(
    resolved_ips: list[str],
):
    async def resolver(_hostname: str) -> list[str]:
        return resolved_ips

    validator = URLValidator(base_url="https://sho.rt", resolver=resolver)

    with pytest.raises(InvalidURLError, match="private, loopback, link-local"):
        await validator.validate("https://internal.example.com/")


@pytest.mark.asyncio
async def test_validator_fails_closed_on_dns_error():
    async def failing_resolver(_hostname: str) -> list[str]:
        raise OSError("NXDOMAIN")

    validator = URLValidator(base_url="https://sho.rt", resolver=failing_resolver)

    with pytest.raises(InvalidURLError, match="could not be resolved"):
        await validator.validate("https://does-not-exist.invalid/")


@pytest.mark.asyncio
async def test_validator_fails_closed_on_dns_timeout():
    async def timeout_resolver(_hostname: str) -> list[str]:
        raise TimeoutError()

    validator = URLValidator(base_url="https://sho.rt", resolver=timeout_resolver)

    with pytest.raises(InvalidURLError, match="could not be resolved"):
        await validator.validate("https://slow.example.com/")


@pytest.mark.asyncio
async def test_validator_fails_closed_on_empty_dns_result():
    async def empty_resolver(_hostname: str) -> list[str]:
        return []

    validator = URLValidator(base_url="https://sho.rt", resolver=empty_resolver)

    with pytest.raises(InvalidURLError, match="could not be resolved"):
        await validator.validate("https://empty.example.com/")


@pytest.mark.asyncio
async def test_validator_allows_private_urls_when_configured():
    validator = URLValidator(
        base_url="https://sho.rt",
        allow_private_urls=True,
    )

    await validator.validate("http://127.0.0.1:9000/callback")
    await validator.validate("http://localhost:3000/")


def test_validate_ip_helper_blocks_private_and_invalid_ips():
    URLValidator.validate_ip("93.184.216.34")

    with pytest.raises(InvalidURLError):
        URLValidator.validate_ip("127.0.0.1")

    with pytest.raises(InvalidURLError, match="invalid IP address"):
        URLValidator.validate_ip("not-an-ip")
