"""Turn user-supplied file references into local temp files, safely, in hosted mode.

In hosted mode a ``*_path`` argument can't mean "a path on the server". It
may instead be:

* an ``upload://<id>`` ref from ``sarvam_tools_upload_file`` (owned by the
  caller's API key), or
* an ``http(s)://`` URL, fetched with SSRF protection (public addresses only,
  redirects re-checked, size-capped).

Anything else is rejected with a message telling the agent what to do.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import httpx

from sarvam_mcp.hosted.settings import hosted_settings
from sarvam_mcp.hosted.store import UPLOAD_SCHEME, get_store, owner_hash, safe_filename

MAX_REDIRECTS = 3


class BlockedURLError(ValueError):
    """The URL points somewhere the server must not fetch (SSRF guard)."""


def local_path_rejected(raw: str) -> ValueError:
    return ValueError(
        f"{raw!r} looks like a local file path, but this Sarvam MCP server is hosted remotely and "
        "cannot read files on your machine. Either: (1) call `sarvam_tools_upload_file` to get an "
        "upload URL, upload the file to it (e.g. `curl -T <file> <upload_url>`), then pass the "
        "returned `upload://...` ref here; (2) pass a public https URL to the file; or (3) for "
        "small files, use the tool's base64 parameter if it has one."
    )


def _is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def check_url_allowed(url: str) -> None:
    """Raise BlockedURLError unless ``url`` is http(s) and every resolved IP is public."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise BlockedURLError(f"Only http(s) URLs can be fetched, got {parsed.scheme!r}.")
    host = parsed.hostname
    if not host:
        raise BlockedURLError("URL has no host.")
    if hosted_settings().allow_private_urls:
        return
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise BlockedURLError(f"Could not resolve {host!r}: {exc}") from exc
    ips = {info[4][0] for info in infos}
    if not ips or not all(_is_public_ip(ip) for ip in ips):
        raise BlockedURLError(
            f"Refusing to fetch {host!r}: it resolves to a private, loopback or reserved address."
        )


async def fetch_url_to(url: str, dest, max_bytes: int) -> str:  # noqa: ANN001 — binary file handle
    """Stream ``url`` into ``dest`` with SSRF checks on every hop. Returns the final URL."""
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(120.0, connect=10.0), follow_redirects=False
    ) as client:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            await check_url_allowed(current)
            async with client.stream("GET", current) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location")
                    if not location:
                        raise ValueError(f"Redirect without Location from {current}")
                    current = urljoin(current, location)
                    continue
                resp.raise_for_status()
                total = 0
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Downloaded file exceeds {max_bytes} byte limit.")
                    dest.write(chunk)
                if total == 0:
                    raise ValueError(f"{url} returned an empty body.")
                return current
        raise ValueError(f"Too many redirects fetching {url}")


def _url_filename(url: str) -> str:
    return safe_filename(unquote(Path(urlparse(url).path).name), default="download.bin")


@asynccontextmanager
async def open_hosted_input(
    raw: str,
    *,
    api_key: str,
    filename: str | None = None,
    max_bytes: int | None = None,
) -> AsyncIterator[Path]:
    """Resolve a hosted-mode file reference to a readable local Path.

    The returned path keeps the original filename, so ``path.name`` and
    ``path.suffix`` still work for MIME detection and job names.
    """
    raw = raw.strip()
    limit = max_bytes or hosted_settings().max_upload_bytes

    if raw.startswith(UPLOAD_SCHEME):
        stored = get_store().resolve_upload_ref(raw, owner_hash(api_key))
        yield stored.path
        return

    if raw.startswith(("http://", "https://")):
        name = safe_filename(filename) if filename else _url_filename(raw)
        with tempfile.TemporaryDirectory(prefix="sarvam-mcp-in-") as tmpdir:
            path = Path(tmpdir) / name
            with path.open("wb") as fh:
                await fetch_url_to(raw, fh, limit)
            yield path
        return

    raise local_path_rejected(raw)


async def materialize_hosted_input(raw: str, *, api_key: str, filename: str | None = None) -> Path:
    """Like :func:`open_hosted_input`, but returns a Path that outlives the call.

    URL inputs are downloaded into the shared store as an owner-bound slot and
    removed by the TTL sweep, so callers need no cleanup block.
    """
    raw = raw.strip()
    store = get_store()
    owner = owner_hash(api_key)
    if raw.startswith(UPLOAD_SCHEME):
        return store.resolve_upload_ref(raw, owner).path
    if raw.startswith(("http://", "https://")):
        name = safe_filename(filename) if filename else _url_filename(raw)
        slot, _ = store.create_upload(filename=name, mime_type="application/octet-stream", owner=owner)
        with slot.path.open("wb") as fh:
            await fetch_url_to(raw, fh, hosted_settings().max_upload_bytes)
        store.mark_uploaded(slot.file_id, slot.path.stat().st_size)
        return slot.path
    raise local_path_rejected(raw)
