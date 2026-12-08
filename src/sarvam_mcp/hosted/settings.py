"""Hosted (remote, multi-tenant) mode settings + the process-wide mode switch.

``sarvam-mcp`` runs in one of two modes:

* **local** (default, stdio): one user, one machine. The API key comes from
  ``SARVAM_API_KEY`` / ``~/.sarvam/credentials``; tools read and write the
  local filesystem.
* **hosted** (``--transport http``): many users share one server. Every request
  carries its own API key; tools never touch the server's filesystem on a
  user's behalf. Inputs come from https URLs or ``upload://`` refs, and
  outputs are served from short-lived download links.

Tools check :func:`is_hosted` / :func:`hosted_settings` to pick their behavior.
"""

from __future__ import annotations

import logging
import os
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("sarvam_mcp.hosted")

DEFAULT_PORT = 8000
DEFAULT_MCP_PATH = "/mcp"
DEFAULT_FILE_TTL_SECONDS = 60 * 60  # 1 hour
DEFAULT_MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_list(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [x.strip() for x in raw.split(",") if x.strip()]


@dataclass(frozen=True)
class HostedSettings:
    """Runtime settings for hosted mode. Built once at startup from env vars."""

    # Public base URL clients reach this server at (no trailing slash), e.g.
    # ``https://mcp.sarvam.ai``. Used to build upload/download links.
    public_url: str
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT
    mcp_path: str = DEFAULT_MCP_PATH
    # Shared directory for uploads + generated outputs. With more than one
    # replica this MUST be a shared volume (e.g. Azure Files, ReadWriteMany).
    store_dir: Path = field(default_factory=lambda: Path(tempfile.gettempdir()) / "sarvam-mcp-store")
    # HMAC secret for signing upload/download links. MUST be identical on all
    # replicas, or a link minted by one pod is rejected by another.
    signing_secret: bytes = b""
    file_ttl_seconds: int = DEFAULT_FILE_TTL_SECONDS
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    # Accept ``?api_key=sk_...`` on the MCP URL, for clients that cannot send
    # headers (claude.ai / ChatGPT custom connectors). Off by default: query
    # strings end up in proxy/CDN access logs.
    allow_query_api_key: bool = False
    # Allow tools to fetch user-supplied URLs that resolve to private/loopback
    # addresses. Only for local testing; never enable in production (SSRF).
    allow_private_urls: bool = False
    # DNS-rebinding protection. Empty = derive from public_url.
    allowed_hosts: tuple[str, ...] = ()
    allowed_origins: tuple[str, ...] = ()

    @classmethod
    def from_env(
        cls,
        *,
        host: str | None = None,
        port: int | None = None,
        public_url: str | None = None,
    ) -> HostedSettings:
        port = port or int(os.environ.get("PORT") or os.environ.get("SARVAM_MCP_PORT") or DEFAULT_PORT)
        host = host or os.environ.get("SARVAM_MCP_HOST", "0.0.0.0")
        public_url = (
            public_url or os.environ.get("SARVAM_MCP_PUBLIC_URL") or f"http://localhost:{port}"
        ).rstrip("/")

        secret_raw = os.environ.get("SARVAM_MCP_SIGNING_SECRET", "")
        if secret_raw:
            secret = secret_raw.encode()
        else:
            secret = secrets.token_bytes(32)
            logger.warning(
                "SARVAM_MCP_SIGNING_SECRET is not set — using a random per-process secret. "
                "Upload/download links will break across restarts and replicas."
            )

        store_dir_raw = os.environ.get("SARVAM_MCP_STORE_DIR")
        store_dir = (
            Path(store_dir_raw).expanduser()
            if store_dir_raw
            else Path(tempfile.gettempdir()) / "sarvam-mcp-store"
        )

        return cls(
            public_url=public_url,
            host=host,
            port=port,
            mcp_path=os.environ.get("SARVAM_MCP_PATH", DEFAULT_MCP_PATH),
            store_dir=store_dir,
            signing_secret=secret,
            file_ttl_seconds=int(os.environ.get("SARVAM_MCP_FILE_TTL_SECONDS", DEFAULT_FILE_TTL_SECONDS)),
            max_upload_bytes=int(os.environ.get("SARVAM_MCP_MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES)),
            allow_query_api_key=_env_bool("SARVAM_MCP_ALLOW_QUERY_API_KEY", False),
            allow_private_urls=_env_bool("SARVAM_MCP_ALLOW_PRIVATE_URLS", False),
            allowed_hosts=tuple(_env_list("SARVAM_MCP_ALLOWED_HOSTS")),
            allowed_origins=tuple(_env_list("SARVAM_MCP_ALLOWED_ORIGINS")),
        )


_settings: HostedSettings | None = None


def enable_hosted(settings: HostedSettings) -> None:
    """Switch this process into hosted mode. Called once by the HTTP entry point."""
    global _settings
    _settings = settings


def disable_hosted() -> None:
    """Back to local mode. For tests."""
    global _settings
    _settings = None


def is_hosted() -> bool:
    return _settings is not None


def hosted_settings() -> HostedSettings:
    if _settings is None:
        raise RuntimeError("Not running in hosted mode.")
    return _settings
