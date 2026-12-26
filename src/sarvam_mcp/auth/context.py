"""Process-wide active auth provider for the single-tenant MCP server."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sarvam_mcp.auth.api_key import StaticKeyProvider

_current_provider: StaticKeyProvider | None = None


def set_auth(provider: StaticKeyProvider) -> None:
    """Set the active provider for the server process."""
    global _current_provider
    _current_provider = provider


def clear_auth() -> None:
    """Clear the active provider (primarily for tests)."""
    global _current_provider
    _current_provider = None


def has_auth() -> bool:
    """Return True if an active auth provider is currently set."""
    return _current_provider is not None


def current_auth() -> StaticKeyProvider:
    """Return the active provider, or raise if none has been set."""
    if _current_provider is None:
        raise RuntimeError(
            "Not authenticated. Set SARVAM_API_KEY environment variable or "
            "add your key to ~/.sarvam/credentials. "
            "Get a key at https://indus.sarvam.ai/key-management"
        )
    return _current_provider
