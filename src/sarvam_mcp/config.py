"""Configuration: env vars, ~/.sarvam/credentials, output mode."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

OutputMode = Literal["files", "resources", "both"]

DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_BASE_PATH = "~/Desktop"
DEFAULT_OUTPUT_MODE: OutputMode = "files"
ALLOW_INSECURE_BASE_URL_ENV = "SARVAM_MCP_ALLOW_INSECURE_BASE_URL"


def _is_loopback_host(hostname: str) -> bool:
    host = hostname.lower()
    if host == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr.is_loopback


def validate_base_url(base_url: str, *, allow_insecure: bool = False) -> str:
    """Validate and normalize ``SARVAM_API_BASE_URL``.

    Requires ``https://`` and rejects embedded userinfo. Plaintext ``http://``
    is permitted only for loopback hosts when ``allow_insecure`` is True
    (set via ``SARVAM_MCP_ALLOW_INSECURE_BASE_URL=1``).
    """
    raw = base_url.strip()
    if not raw:
        raise ValueError("SARVAM_API_BASE_URL must not be empty.")
    try:
        parsed = urlsplit(raw)
    except ValueError as exc:
        raise ValueError("SARVAM_API_BASE_URL is not a valid URL.") from exc

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("SARVAM_API_BASE_URL must not contain embedded credentials (userinfo).")

    scheme = parsed.scheme.lower()
    if scheme not in ("https", "http"):
        raise ValueError(f"SARVAM_API_BASE_URL must use 'https://' (got scheme {scheme!r}).")

    if not parsed.hostname:
        raise ValueError("SARVAM_API_BASE_URL must include a hostname.")

    if scheme == "http":
        if not _is_loopback_host(parsed.hostname):
            raise ValueError(
                f"SARVAM_API_BASE_URL must use 'https://' for non-loopback host "
                f"{parsed.hostname!r}. Plaintext 'http://' is only allowed for loopback "
                f"hosts when {ALLOW_INSECURE_BASE_URL_ENV}=1 is set."
            )
        if not allow_insecure:
            raise ValueError(
                f"SARVAM_API_BASE_URL uses plaintext 'http://'. Use 'https://', or set "
                f"{ALLOW_INSECURE_BASE_URL_ENV}=1 for local loopback development."
            )

    normalized = urlunsplit((scheme, parsed.netloc, parsed.path, parsed.query, parsed.fragment))
    return normalized.rstrip("/")


def redact_url_userinfo(url: str) -> str:
    """Return ``url`` with any embedded userinfo (``user[:pass]@``) replaced by ``***@``."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if "@" not in parsed.netloc:
        return url
    host_port = parsed.netloc.rsplit("@", 1)[1]
    return urlunsplit((parsed.scheme, f"***@{host_port}", parsed.path, parsed.query, parsed.fragment))


def ws_base_url(base_url: str) -> str:
    """Convert an ``http(s)://`` base URL to its ``ws(s)://`` equivalent."""
    root = base_url.rstrip("/")
    parsed = urlsplit(root)
    scheme = parsed.scheme.lower()
    if scheme == "https":
        return urlunsplit(("wss", *parsed[1:]))
    if scheme == "http":
        return urlunsplit(("ws", *parsed[1:]))
    return root


@dataclass(frozen=True)
class Config:
    """Resolved runtime configuration. Built once at server startup."""

    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    base_path: Path = field(default_factory=lambda: Path(DEFAULT_BASE_PATH).expanduser())
    output_mode: OutputMode = DEFAULT_OUTPUT_MODE

    @classmethod
    def load(cls) -> Config:
        """Resolve config from env vars, falling back to ~/.sarvam/credentials."""
        creds = _read_credentials_file()

        api_key = os.environ.get("SARVAM_API_KEY") or creds.get("api_key")
        allow_insecure = os.environ.get(ALLOW_INSECURE_BASE_URL_ENV, "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        raw_base_url = os.environ.get("SARVAM_API_BASE_URL", DEFAULT_BASE_URL)
        base_url = validate_base_url(raw_base_url, allow_insecure=allow_insecure)
        base_path_str = os.environ.get("SARVAM_MCP_BASE_PATH", DEFAULT_BASE_PATH)
        mode_str = os.environ.get("SARVAM_AUDIO_OUTPUT_MODE", DEFAULT_OUTPUT_MODE).lower()

        if mode_str not in ("files", "resources", "both"):
            raise ValueError(
                f"SARVAM_AUDIO_OUTPUT_MODE must be one of 'files', 'resources', 'both'; "
                f"got {mode_str!r}"
            )

        base_path = Path(base_path_str).expanduser()

        return cls(
            api_key=api_key,
            base_url=base_url,
            base_path=base_path,
            output_mode=mode_str,  # type: ignore[arg-type]
        )


def _read_credentials_file() -> dict[str, str]:
    """Parse ~/.sarvam/credentials (simple key=value format). Missing file -> empty dict."""
    path = Path("~/.sarvam/credentials").expanduser()
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out
