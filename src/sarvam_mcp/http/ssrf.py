"""SSRF guard for fetching caller-supplied URLs in remote mode.

Two layers: ``check_url`` rejects bad schemes and literal internal addresses
up front, and ``guarded_client`` resolves every host at connect time and
connects only to the vetted IP, so DNS rebinding and redirects to internal
hosts are refused too. TLS still verifies against the original hostname.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

import anyio
import httpcore
import httpx

MAX_REDIRECTS = 3

# Cloud metadata endpoints that are not covered by the private/link-local ranges.
_METADATA_HOSTS = frozenset({"metadata.google.internal", "metadata", "metadata.azure.internal"})
_EXTRA_BLOCKED = (
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT; Alibaba metadata 100.100.100.200
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("fd00:ec2::/32"),  # AWS IMDS over IPv6
)


class BlockedURLError(ValueError):
    """The URL points somewhere a hosted server must not fetch."""


def is_blocked_ip(ip: str | ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    addr = ipaddress.ip_address(ip) if isinstance(ip, str) else ip
    if isinstance(addr, ipaddress.IPv6Address):
        mapped = addr.ipv4_mapped or addr.sixtofour
        if mapped is not None:
            return is_blocked_ip(mapped)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
        or any(addr in net for net in _EXTRA_BLOCKED)
    )


def check_url(url: str) -> None:
    """Reject non-http(s) URLs, credentials in URLs and literal internal hosts."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise BlockedURLError(f"Only http(s) URLs are allowed, got {parts.scheme or 'none'!r}.")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise BlockedURLError("URL has no host.")
    if parts.username or parts.password:
        raise BlockedURLError("URLs with embedded credentials are not allowed.")
    if host in _METADATA_HOSTS or host == "localhost" or host.endswith(".localhost"):
        raise BlockedURLError(f"Host {host!r} is not allowed.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return
    if is_blocked_ip(literal):
        raise BlockedURLError(f"Address {host} is private, loopback, link-local or reserved.")


async def resolve_public(host: str, port: int) -> list[str]:
    """Resolve ``host`` and return its IPs, or raise if any of them is internal."""
    try:
        infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise BlockedURLError(f"Could not resolve {host!r}: {exc}") from exc
    ips = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not ips:
        raise BlockedURLError(f"{host!r} did not resolve.")
    bad = [ip for ip in ips if is_blocked_ip(ip)]
    if bad:
        # Refuse if any record is internal, so a mixed answer cannot be raced.
        raise BlockedURLError(f"{host!r} resolves to a non-public address.")
    return ips


class _GuardedBackend(httpcore.AsyncNetworkBackend):
    """Connects only to vetted public IPs; the hostname is kept for TLS/SNI by httpcore."""

    def __init__(self) -> None:
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        if host.lower().rstrip(".") in _METADATA_HOSTS:
            raise httpcore.ConnectError(f"Host {host!r} is not allowed.")
        try:
            ips = await resolve_public(host, port)
        except BlockedURLError as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        return await self._inner.connect_tcp(
            ips[0], port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )

    async def connect_unix_socket(self, *args: Any, **kwargs: Any) -> httpcore.AsyncNetworkStream:
        raise httpcore.ConnectError("Unix sockets are not allowed.")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self) -> None:
        super().__init__(trust_env=False)
        # httpx exposes no network_backend option; swap in a pool that uses ours.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            network_backend=_GuardedBackend(),
        )


def guarded_client(timeout: httpx.Timeout) -> httpx.AsyncClient:
    """An httpx client that can only reach public addresses. No proxies, no cookies kept."""
    return httpx.AsyncClient(
        transport=_GuardedTransport(),
        timeout=timeout,
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        trust_env=False,
    )
