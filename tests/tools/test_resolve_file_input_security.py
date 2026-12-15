"""resolve_file_input hardening: SSRF guard on file_url, base64 pre-cap.

file_url is caller-controlled input, so downloads must never reach
loopback/private/link-local (cloud-metadata) addresses, never embed
credentials, and never follow a redirect hop to a non-public host.
Oversized base64 must be rejected from its encoded length alone,
without decoding it first.
"""

from __future__ import annotations

import base64

import pytest

from sarvam_mcp.tools import _common
from sarvam_mcp.tools._common import resolve_file_input

PUBLIC_IP = "93.184.216.34"  # example.com's well-known address (documentation range use only in mocks)
PINNED = f"https://{PUBLIC_IP}"  # downloads connect to the validated IP, not the hostname


@pytest.fixture
def public_dns(monkeypatch):
    async def _resolve(host, port):
        return [PUBLIC_IP]

    monkeypatch.setattr(_common, "_resolve_host_ips", _resolve)
    return _resolve


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/a.wav",  # scheme
        "file:///etc/passwd",  # scheme
        "https://user:pass@example.com/a.wav",  # embedded credentials
        "https://localhost/a.wav",
        "https://printer.local/a.wav",
        "https://svc.internal/a.wav",
        "http://127.0.0.1/a.wav",
        "http://[::1]/a.wav",
        "http://10.0.0.5/a.wav",
        "http://192.168.1.10/a.wav",
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata
        "https://[::ffff:10.0.0.1]/a.wav",  # IPv4-mapped private
        "https://[::ffff:100.100.100.200]/a.wav",  # IPv4-mapped shared space (Alibaba metadata)
        "https://example.com:2379/a.wav",  # non-standard port
        "https://example.com:notaport/a.wav",
    ],
)
async def test_file_url_blocked(url, httpx_mock, public_dns):
    with pytest.raises(ValueError):
        async with resolve_file_input(file_url=url, filename="a.wav"):
            pass
    assert httpx_mock.get_requests() == []


async def test_hostname_resolving_to_private_ip_blocked(httpx_mock, monkeypatch):
    async def _resolve(host, port):
        return ["10.1.2.3"]

    monkeypatch.setattr(_common, "_resolve_host_ips", _resolve)
    with pytest.raises(ValueError, match="non-public"):
        async with resolve_file_input(file_url="https://rebind.example/a.wav", filename="a.wav"):
            pass
    assert httpx_mock.get_requests() == []


async def test_hostname_resolving_to_mixed_public_and_private_blocked(httpx_mock, monkeypatch):
    async def _resolve(host, port):
        return [PUBLIC_IP, "172.16.0.9"]

    monkeypatch.setattr(_common, "_resolve_host_ips", _resolve)
    with pytest.raises(ValueError, match="non-public"):
        async with resolve_file_input(file_url="https://mixed.example/a.wav", filename="a.wav"):
            pass
    assert httpx_mock.get_requests() == []


async def test_unresolvable_host_rejected(httpx_mock, monkeypatch):
    import socket

    async def _resolve(host, port):
        raise socket.gaierror("name or service not known")

    monkeypatch.setattr(_common, "_resolve_host_ips", _resolve)
    with pytest.raises(ValueError, match="Could not resolve"):
        async with resolve_file_input(file_url="https://nope.invalid/a.wav", filename="a.wav"):
            pass
    assert httpx_mock.get_requests() == []


async def test_public_url_downloads_and_enforces_cap(httpx_mock, public_dns):
    httpx_mock.add_response(url=f"{PINNED}/a.wav", content=b"hello audio")
    async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav") as p:
        assert p.read_bytes() == b"hello audio"
    # Connection pinned to the validated IP; original host kept in Host/SNI.
    request = httpx_mock.get_requests()[0]
    assert request.url.host == PUBLIC_IP
    assert request.headers["host"] == "example.com"
    assert request.extensions.get("sni_hostname") == "example.com"


async def test_redirect_to_private_blocked(httpx_mock, public_dns):
    httpx_mock.add_response(
        url=f"{PINNED}/a.wav",
        status_code=302,
        headers={"location": "http://169.254.169.254/latest/meta-data/"},
    )
    with pytest.raises(ValueError, match="non-public"):
        async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav"):
            pass
    assert len(httpx_mock.get_requests()) == 1  # second hop never requested


async def test_redirect_to_public_followed(httpx_mock, public_dns):
    httpx_mock.add_response(
        url=f"{PINNED}/a.wav",
        status_code=302,
        headers={"location": "https://cdn.example.com/final.wav"},
    )
    httpx_mock.add_response(url=f"{PINNED}/final.wav", content=b"final-bytes")
    async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav") as p:
        assert p.read_bytes() == b"final-bytes"


async def test_too_many_redirects_rejected(httpx_mock, public_dns):
    for _ in range(_common.MAX_DOWNLOAD_REDIRECTS + 1):
        httpx_mock.add_response(
            url=f"{PINNED}/a.wav",
            status_code=302,
            headers={"location": "https://example.com/a.wav"},
        )
    with pytest.raises(ValueError, match="redirected too many times"):
        async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav"):
            pass


async def test_oversized_base64_rejected_before_decode():
    # 1 MiB of decoded audio, cap 1 KiB: the encoded-length estimate alone
    # must reject it (no 1 MiB decode-then-discard allocation).
    payload = base64.b64encode(b"x" * (1024 * 1024)).decode()
    with pytest.raises(ValueError, match="too large"):
        async with resolve_file_input(
            file_base64=payload, filename="a.wav", max_bytes=1024
        ):
            pass


async def test_excess_padding_cannot_shrink_estimate_below_cap():
    # Regression (CodeRabbit review): "AAAAAAAA" + 12x "=" looks like 3
    # decoded bytes by padding arithmetic, but decodes to 6 on some
    # CPython versions. The encoded-length bound must reject it first.
    payload = "A" * 8 + "=" * 12
    with pytest.raises(ValueError, match="too large"):
        async with resolve_file_input(file_base64=payload, filename="a.wav", max_bytes=3):
            pass


async def test_fallback_to_second_validated_address(httpx_mock, monkeypatch):
    import httpx

    async def _resolve(host, port):
        return [PUBLIC_IP, "8.8.8.8"]

    monkeypatch.setattr(_common, "_resolve_host_ips", _resolve)
    httpx_mock.add_exception(httpx.ConnectError("refused"), url=f"{PINNED}/a.wav")
    httpx_mock.add_response(url="https://8.8.8.8/a.wav", content=b"second-address-bytes")
    async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav") as p:
        assert p.read_bytes() == b"second-address-bytes"
    hosts = [r.url.host for r in httpx_mock.get_requests()]
    assert hosts == [PUBLIC_IP, "8.8.8.8"]


async def test_connect_timeout_falls_back_to_next_address(httpx_mock, monkeypatch):
    import httpx

    async def _resolve(host, port):
        return [PUBLIC_IP, "8.8.8.8"]

    monkeypatch.setattr(_common, "_resolve_host_ips", _resolve)
    httpx_mock.add_exception(httpx.ConnectTimeout("timed out"), url=f"{PINNED}/a.wav")
    httpx_mock.add_response(url="https://8.8.8.8/a.wav", content=b"after-timeout")
    async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav") as p:
        assert p.read_bytes() == b"after-timeout"


async def test_cookies_do_not_cross_redirect_hosts(httpx_mock, public_dns):
    httpx_mock.add_response(
        url=f"{PINNED}/a.wav",
        status_code=302,
        headers={
            "location": "https://cdn.example.com/final.wav",
            "set-cookie": "session=secret; Path=/; Secure",
        },
    )
    httpx_mock.add_response(url=f"{PINNED}/final.wav", content=b"final-bytes")
    async with resolve_file_input(file_url="https://example.com/a.wav", filename="a.wav") as p:
        assert p.read_bytes() == b"final-bytes"
    second = httpx_mock.get_requests()[1]
    assert "cookie" not in second.headers


async def test_unicode_hostname_idna_encoded_in_host_header(httpx_mock, public_dns):
    httpx_mock.add_response(url=f"{PINNED}/a.wav", content=b"idna-bytes")
    async with resolve_file_input(file_url="https://müller.de/a.wav", filename="a.wav") as p:
        assert p.read_bytes() == b"idna-bytes"
    request = httpx_mock.get_requests()[0]
    assert request.headers["host"] == "xn--mller-kva.de"
    assert request.extensions.get("sni_hostname") == "xn--mller-kva.de"


async def test_semicolon_path_params_preserved(httpx_mock, public_dns):
    httpx_mock.add_response(url=f"{PINNED}/a.wav;version=2", content=b"v2-bytes")
    async with resolve_file_input(
        file_url="https://example.com/a.wav;version=2", filename="a.wav"
    ) as p:
        assert p.read_bytes() == b"v2-bytes"


async def test_base64_at_exact_cap_still_works():
    raw = b"y" * 1024
    payload = base64.b64encode(raw).decode()
    async with resolve_file_input(
        file_base64=payload, filename="a.wav", max_bytes=1024
    ) as p:
        assert p.read_bytes() == raw
