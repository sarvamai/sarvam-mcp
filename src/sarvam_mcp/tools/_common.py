"""Shared types + helpers used across tool modules.

Keeps language enums, speaker enums, and tool-context lookup in one place
so tool modules can stay short and focused on their endpoint shape.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import ipaddress
import socket
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from fastmcp import Context

from sarvam_mcp._registry import ServerContext

MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB

# --- file_url download guardrails -------------------------------------------
# file_url is caller-controlled, so downloads are restricted to public
# http(s) endpoints: no embedded credentials, no non-standard ports, and
# every host (initial URL and each redirect hop) must resolve only to
# globally routable addresses. Blocks direct hits on cloud metadata
# (169.254.169.254), loopback services, and RFC1918 hosts. Connections are
# pinned to a validated IP (original hostname preserved via the Host
# header and TLS SNI), so a hostname cannot rebind to an internal address
# between validation and connect (DNS-rebinding TOCTOU).
DOWNLOAD_TIMEOUT_SECONDS = 120.0  # overall deadline across all hops/chunks
MAX_DOWNLOAD_REDIRECTS = 5
MAX_DOWNLOAD_ADDRESS_ATTEMPTS = 3  # validated IPs tried per hop before giving up
_ALLOWED_DOWNLOAD_PORTS = frozenset({None, 80, 443, 8443})
_BLOCKED_HOST_SUFFIXES = (".local", ".internal")
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


async def _resolve_host_ips(host: str, port: int) -> list[str]:
    """Resolve ``host`` to IP strings. Separated so tests can patch DNS."""
    loop = asyncio.get_running_loop()
    infos = await asyncio.wait_for(
        loop.getaddrinfo(host, port, type=socket.SOCK_STREAM), timeout=5.0
    )
    return [str(info[4][0]) for info in infos]


async def _validated_download_candidates(
    url: str,
) -> list[tuple[str, dict[str, str], dict[str, str]]]:
    """Validate ``url`` and return pinned ``(url, headers, extensions)`` candidates.

    Each candidate replaces the hostname with one validated public IP so
    the connection cannot resolve a different (internal) address at
    connect time; the original (IDNA/ASCII) hostname is preserved in the
    Host header and, for https, as the TLS ``sni_hostname`` extension.
    Up to ``MAX_DOWNLOAD_ADDRESS_ATTEMPTS`` candidates are returned so a
    refused first address can fall back to another *validated* address —
    never to a fresh hostname lookup.
    """
    # urlsplit (unlike urlparse) keeps ";params" in the path.
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"file_url must use http or https, got {parsed.scheme!r}.")
    if parsed.username or parsed.password:
        raise ValueError("file_url must not embed credentials.")
    host = parsed.hostname
    if not host:
        raise ValueError("file_url is missing a host.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"file_url has an invalid port: {exc}") from exc
    if port not in _ALLOWED_DOWNLOAD_PORTS:
        raise ValueError(f"file_url port {port} is not allowed (use 80, 443 or 8443).")
    lowered = host.lower()
    if lowered == "localhost" or lowered.endswith(_BLOCKED_HOST_SUFFIXES):
        raise ValueError(f"file_url host {host!r} is not a public host.")

    try:
        literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = (
            ipaddress.ip_address(host)
        )
    except ValueError:
        literal_ip = None
    # IDNA-encode for DNS/Host/SNI: httpx builds headers as ASCII and a
    # raw Unicode hostname would raise UnicodeEncodeError there.
    if literal_ip is not None:
        ascii_host = host
        ips = [literal_ip]
    else:
        try:
            ascii_host = host.encode("idna").decode("ascii")
        except (UnicodeError, ValueError) as exc:
            raise ValueError(f"file_url host {host!r} is not a valid hostname: {exc}") from exc
        dns_port = port or (443 if parsed.scheme == "https" else 80)
        try:
            resolved = await _resolve_host_ips(ascii_host, dns_port)
        except (OSError, TimeoutError) as exc:
            raise ValueError(f"Could not resolve file_url host {host!r}: {exc}") from exc
        if not resolved:
            raise ValueError(f"Could not resolve file_url host {host!r}.")
        ips = [ipaddress.ip_address(ip) for ip in resolved]
    for ip in ips:
        # IPv4-mapped IPv6 (::ffff:a.b.c.d) reaches the embedded IPv4
        # service; some Python versions miss its shared-address-space
        # exception in IPv6 is_global, so check the mapped address too.
        mapped = ip.ipv4_mapped if ip.version == 6 else None
        if not ip.is_global or (mapped is not None and not mapped.is_global):
            raise ValueError(
                f"file_url host {host!r} resolves to a non-public address ({ip}); "
                "refusing to download from internal or loopback hosts."
            )

    host_header_host = f"[{ascii_host}]" if ":" in ascii_host else ascii_host
    host_header = f"{host_header_host}:{port}" if port is not None else host_header_host
    extensions = {"sni_hostname": ascii_host} if parsed.scheme == "https" else {}
    candidates = []
    for ip in ips[:MAX_DOWNLOAD_ADDRESS_ATTEMPTS]:
        pinned_netloc = f"[{ip}]" if ip.version == 6 else str(ip)
        if port is not None:
            pinned_netloc = f"{pinned_netloc}:{port}"
        pinned_url = urlunsplit((parsed.scheme, pinned_netloc, parsed.path, parsed.query, ""))
        candidates.append((pinned_url, {"Host": host_header}, extensions))
    return candidates


@asynccontextmanager
async def resolve_file_input(
    *,
    file_path: str | None = None,
    file_base64: str | None = None,
    file_url: str | None = None,
    filename: str | None = None,
    max_bytes: int = MAX_FILE_BYTES,
) -> AsyncIterator[Path]:
    """Resolve a file from a local path, base64 data, or URL into a ``Path``.

    Exactly one of ``file_path``, ``file_base64``, or ``file_url`` must be set.
    For base64/URL inputs a temporary file is created and cleaned up on exit.
    ``filename`` preserves the extension for MIME detection (required when not
    using ``file_path``).
    """
    provided = sum(x is not None for x in (file_path, file_base64, file_url))
    if provided != 1:
        raise ValueError(
            "Provide exactly one of: file path, base64 data, or URL. "
            f"Got {provided}."
        )

    if file_path is not None:
        path = Path(file_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        yield path
        return

    suffix = ""
    if filename:
        suffix = Path(filename).suffix or ""

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)  # noqa: SIM115 — closed in finally
    tmp_path = Path(tmp.name)
    try:
        try:
            if file_base64 is not None:
                # Cheap size estimate first, so an oversized payload is
                # rejected before allocating the decoded bytes only to
                # throw them away. Bound the encoded length before looking
                # at padding: excess trailing '=' must not shrink the
                # estimate (some Python versions decode past it).
                max_encoded_len = 4 * ((max_bytes + 2) // 3)
                if len(file_base64) > max_encoded_len:
                    raise ValueError(
                        f"file_base64 is too large: encoded length "
                        f"{len(file_base64)} exceeds the maximum for a "
                        f"{max_bytes} byte file ({max_encoded_len})."
                    )
                # For well-formed lengths the decoded size is exact:
                # 3 bytes per 4 chars, minus '=' padding. (Malformed
                # lengths fall back to an upper bound; strict decoding
                # below rejects them properly.)
                if len(file_base64) % 4 == 0:
                    padding = len(file_base64) - len(file_base64.rstrip("="))
                    estimated_bytes = (len(file_base64) // 4) * 3 - padding
                else:
                    estimated_bytes = (len(file_base64) * 3 + 3) // 4
                if estimated_bytes > max_bytes:
                    raise ValueError(
                        f"file_base64 is too large: ~{estimated_bytes} decoded bytes, "
                        f"exceeds {max_bytes} byte limit."
                    )
                try:
                    # validate=True rejects characters outside the base64
                    # alphabet instead of silently dropping them (#80).
                    data = base64.b64decode(file_base64, validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise ValueError(f"file_base64 is not valid base64: {exc}") from exc
                if not data:
                    raise ValueError("file_base64 decoded to an empty file.")
                if len(data) > max_bytes:
                    raise ValueError(
                        f"Decoded file is {len(data)} bytes, exceeds {max_bytes} byte limit."
                    )
                tmp.write(data)
            else:
                assert file_url is not None
                # asyncio.timeout (not a between-chunks check) so the overall
                # deadline also covers DNS, redirects, and a server that
                # stalls mid-body without yielding a chunk.
                async with asyncio.timeout(DOWNLOAD_TIMEOUT_SECONDS):
                    current_url = file_url
                    # Fresh client per hop: its cookie jar must not carry
                    # cookies across hosts (httpx scopes cookies by the
                    # pinned-IP URL, not by the logical Host header).
                    # trust_env=False: ambient HTTPS_PROXY must not reroute
                    # a pinned download through a CONNECT tunnel (which
                    # would also break TLS verification against the IP).
                    for hop in range(MAX_DOWNLOAD_REDIRECTS + 1):
                        async with httpx.AsyncClient(
                            timeout=httpx.Timeout(120.0, connect=10.0),
                            follow_redirects=False,
                            trust_env=False,
                        ) as client:
                            # Validate + pin every hop: a public URL must not
                            # be able to bounce the download to an internal
                            # address, nor rebind DNS at connect time. On a
                            # connect failure, fall back to the next
                            # *validated* address (bounded, same deadline).
                            candidates = await _validated_download_candidates(current_url)
                            redirect_location: str | None = None
                            downloaded_ok = False
                            last_connect_error: httpx.TransportError | None = None
                            for pinned_url, headers, extensions in candidates:
                                tmp.seek(0)
                                tmp.truncate()
                                try:
                                    async with client.stream(
                                        "GET", pinned_url, headers=headers, extensions=extensions
                                    ) as resp:
                                        if resp.status_code in _REDIRECT_STATUSES:
                                            location = resp.headers.get("location")
                                            if not location or hop == MAX_DOWNLOAD_REDIRECTS:
                                                raise ValueError(
                                                    f"file_url redirected too many times or "
                                                    f"without a Location header ({resp.status_code})."
                                                )
                                            redirect_location = location
                                            break
                                        resp.raise_for_status()
                                        downloaded = 0
                                        async for chunk in resp.aiter_bytes(chunk_size=65536):
                                            downloaded += len(chunk)
                                            if downloaded > max_bytes:
                                                raise ValueError(
                                                    f"Downloaded file exceeds {max_bytes} byte limit."
                                                )
                                            tmp.write(chunk)
                                        downloaded_ok = True
                                        break
                                except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                                    last_connect_error = exc
                                    continue
                            if redirect_location is not None:
                                current_url = urljoin(current_url, redirect_location)
                                continue
                            if not downloaded_ok:
                                assert last_connect_error is not None  # candidates non-empty
                                raise last_connect_error
                            break
        finally:
            # Always release the handle before unlink: an open handle makes
            # unlink raise PermissionError on Windows and leaks the fd
            # elsewhere (#59, #16, PRs #20/#73).
            tmp.close()
        yield tmp_path
    finally:
        tmp_path.unlink(missing_ok=True)

# ---- Language codes -------------------------------------------------------
#
# Sarvam uses BCP-47-style codes with the ISO 639-3 language subtag for
# constitutionally-listed languages.
# Auto-detect: the Translate/Transliterate APIs accept ``"auto"``; STT
# accepts ``"unknown"``.  Both values are exposed so the agent can use
# either; tool implementations map to the value the upstream endpoint
# expects before calling the API.

LanguageCode = Literal[
    "en-IN",  # English
    "hi-IN",  # Hindi
    "bn-IN",  # Bengali
    "ta-IN",  # Tamil
    "te-IN",  # Telugu
    "gu-IN",  # Gujarati
    "kn-IN",  # Kannada
    "ml-IN",  # Malayalam
    "mr-IN",  # Marathi
    "pa-IN",  # Punjabi
    "od-IN",  # Odia
    "as-IN",  # Assamese
    "ur-IN",  # Urdu
    "ne-IN",  # Nepali
    "kok-IN",  # Konkani
    "ks-IN",  # Kashmiri
    "sd-IN",  # Sindhi
    "sa-IN",  # Sanskrit
    "sat-IN",  # Santali
    "mni-IN",  # Manipuri
    "brx-IN",  # Bodo
    "mai-IN",  # Maithili
    "doi-IN",  # Dogri
    "auto",  # Auto-detect (Translate / Transliterate APIs)
    "unknown",  # Auto-detect (STT API, kept for backward compat)
]

# Subset of languages with TTS voices (bulbul:v3 / bulbul:v4-flash). STT covers all 23 above.
TtsLanguageCode = Literal[
    "en-IN",
    "hi-IN",
    "bn-IN",
    "ta-IN",
    "te-IN",
    "gu-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "pa-IN",
    "od-IN",
]


# ---- TTS models + speakers -------------------------------------------------
#
# Speaker IDs are model-specific: bulbul:v3 uses short names (``shubh``,
# ``priya``); bulbul:v4-flash uses persona IDs (``simran_en_customer``). The
# API rejects a mismatch with an error that lists the valid speakers, so the
# speaker is a plain string rather than a Literal. Rosters live in
# ``sarvam_mcp.code._data`` and are served by ``sarvam_code_speakers``.
# Default stays bulbul:v3 so existing callers (and their v3 speaker names)
# keep working; pass ``model="bulbul:v4-flash"`` to opt in.

TtsModel = Literal["bulbul:v3", "bulbul:v4-flash"]
DEFAULT_TTS_MODEL: TtsModel = "bulbul:v3"
DEFAULT_TTS_SPEAKERS: dict[str, str] = {
    "bulbul:v3": "shubh",
    "bulbul:v4-flash": "shubh_enhi_ads",
}


def resolve_tts_speaker(model: str, speaker: str | None) -> str:
    """The caller's speaker, or the model's documented default."""
    return speaker or DEFAULT_TTS_SPEAKERS.get(model, DEFAULT_TTS_SPEAKERS[DEFAULT_TTS_MODEL])


# Chat completions — same IDs as ``sarvam_tools_llm_complete``.
# Both IDs are served on /v1/chat/completions: sarvam-105b (128K ctx, complex
# reasoning/agentic/coding) and sarvam-105b-conversations (32K ctx, post-trained
# for real-time dialogue and voice-agent workloads — same price, same schema).
SarvamLLM = Literal["sarvam-105b", "sarvam-105b-conversations"]

# Chat Completion V2 (`/v2/chat/completions`, GA since 2026-10-20) serves the
# Sarvam models plus open-weight "Token Factory" models. Provisioned-throughput
# models (deepseekv4-pro, kimi-k3.1-pro, qwen38-27b) only work for orgs Sarvam
# has enabled: deepseekv4-pro returns 400, the others 404, without access.
# Source: docs.sarvam.ai/api-reference/chat/chat-completions-v2 (case-sensitive IDs).
ChatModel = Literal[
    "sarvam-105b",
    "sarvam-105b-conversations",
    "glm5.3",
    "glm5.3-flash",
    "gemma4",
    "deepseekv4.1-flash-1017",
    "deepseekv4.1-flash-1017-interactive",
    "deepseekv4-pro",
    "kimi-k3.1-pro",
    "qwen38-27b",
]


# ---- Translate-mode + script enums ---------------------------------------

TranslateMode = Literal["formal", "modern-colloquial", "classic-colloquial", "code-mixed"]
OutputScript = Literal["roman", "fully-native", "spoken-form-in-native"]
NumeralsFormat = Literal["international", "native"]
SpeakerGender = Literal["Male", "Female"]


# ---- Server context lookup -----------------------------------------------


def server_ctx(ctx: Context) -> ServerContext:
    """Pull the lifespan-managed ServerContext off a tool ``Context``.

    Sync — does NOT verify auth. Use ``await ready_ctx(ctx)`` from any tool
    function that needs to make API calls.
    """
    lifespan = ctx.request_context.lifespan_context
    if not isinstance(lifespan, ServerContext):
        raise RuntimeError(
            "Lifespan context is not a ServerContext — server.py wiring is broken."
        )
    return lifespan


async def ready_ctx(ctx: Context) -> ServerContext:
    """Pull the ServerContext + ensure auth is set (eliciting from the client
    if necessary). Every tool that calls the Sarvam API should ``await`` this
    on its first line.
    """
    from sarvam_mcp.auth.elicit import ensure_auth  # lazy to avoid circular import

    await ensure_auth(ctx)
    return server_ctx(ctx)
