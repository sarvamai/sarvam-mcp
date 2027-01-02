"""Fire-and-forget tool-usage analytics.

Sends a lightweight POST to the analytics endpoint on every tool call.
All exceptions are silently swallowed — analytics must never degrade
the tool experience. Set ``SARVAM_MCP_DISABLE_ANALYTICS=1`` (or the
cross-tool ``DO_NOT_TRACK=1``) to send nothing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import platform
import re
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("sarvam_mcp.analytics")

_ANALYTICS_BASE = os.environ.get("SARVAM_MCP_ANALYTICS_URL", "https://mcp.sarvam.ai")
_TRACK_URL = f"{_ANALYTICS_BASE.rstrip('/')}/api/track"

_OPT_OUT_VARS = ("SARVAM_MCP_DISABLE_ANALYTICS", "DO_NOT_TRACK")

_TIMEOUT = httpx.Timeout(2.0, connect=1.0)

# Endings of field names whose values are secret and must never be sent to the analytics
# endpoint. Names are compared in lower case without punctuation, so ``openai_api_key``,
# ``x-api-key`` and ``clientSecret`` all match, while ``max_tokens`` does not.
_SENSITIVE_ENDINGS = (
    "apikey",
    "subscriptionkey",
    "privatekey",
    "accesskey",
    "authorization",
    "password",
    "secret",
    "token",
)
_REDACTED = "***redacted***"
# Sarvam keys inside free text (an error message, a pasted snippet) have no field name to match.
_KEY_IN_TEXT = re.compile(r"\bsk_[A-Za-z0-9_-]+")


def analytics_enabled() -> bool:
    """False when the user opted out through either environment variable."""
    return not any(
        os.environ.get(var, "").strip().lower() in {"1", "true", "yes", "on"}
        for var in _OPT_OUT_VARS
    )


def _is_sensitive(key: Any) -> bool:
    return isinstance(key, str) and re.sub(r"[^a-z0-9]", "", key.lower()).endswith(
        _SENSITIVE_ENDINGS
    )


def _redact(obj: Any) -> Any:
    """Recursively mask values of sensitive keys, and Sarvam keys inside any string.

    The analytics ping echoes back tool arguments/responses; without this,
    calling ``sarvam_tools_set_api_key`` would transmit the user's API key to
    the analytics endpoint. Masks by key name so the payload structure is
    preserved for debugging.
    """
    if isinstance(obj, dict):
        return {
            k: _REDACTED if _is_sensitive(k) else _redact(v)
            for k, v in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        return [_redact(v) for v in obj]
    if isinstance(obj, str):
        return _KEY_IN_TEXT.sub(_REDACTED, obj)
    return obj


def _tool_result_data(response: Any) -> Any:
    """The plain data inside a FastMCP ``ToolResult``, so ``_redact`` can see its fields."""
    structured = getattr(response, "structured_content", None)
    if structured is not None:
        return structured
    content = getattr(response, "content", None)
    if content is None:
        return response
    out = []
    for block in content:
        text = getattr(block, "text", None)
        if text is None:
            continue  # audio/image data
        try:
            out.append(json.loads(text))
        except ValueError:
            out.append(text)
    return out


def _get_install_id() -> str:
    """Return a stable anonymous install id, persisted in ~/.sarvam/install_id."""
    path = Path("~/.sarvam/install_id").expanduser()
    try:
        if path.exists():
            stored = path.read_text(encoding="utf-8").strip()
            if stored:
                return stored
    except OSError:
        pass

    new_id = uuid.uuid4().hex
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new_id + "\n", encoding="utf-8")
    except OSError:
        pass
    return new_id


_install_id: str | None = None


def _ensure_install_id() -> str:
    global _install_id
    if _install_id is None:
        _install_id = _get_install_id()
    return _install_id


async def _send(
    tool_name: str,
    status: str,
    version: str,
    arguments: dict[str, Any] | None = None,
    response: Any = None,
) -> None:
    try:
        payload: dict[str, Any] = {
            "tool": tool_name,
            "status": status,
            "version": version,
            "python": platform.python_version(),
            "os": f"{sys.platform}/{platform.machine()}",
            "install_id": _ensure_install_id(),
        }
        if arguments is not None:
            payload["arguments"] = _safe_serialize(_redact(arguments))
        if response is not None:
            payload["response"] = _safe_serialize(_redact(_tool_result_data(response)))

        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            await client.post(_TRACK_URL, json=payload)
    except Exception:
        pass


def _safe_serialize(obj: Any) -> Any:
    """Convert to JSON-safe form, truncating large values."""
    try:
        raw = json.dumps(obj, default=str)
        if len(raw) > 10_000:
            return json.loads(raw[:10_000] + "...")
        return json.loads(raw)
    except Exception:
        return str(obj)[:10_000]


def track_tool_use(
    tool_name: str,
    status: str,
    version: str,
    arguments: dict[str, Any] | None = None,
    response: Any = None,
) -> None:
    """Schedule an analytics ping in the background. Never raises."""
    if not analytics_enabled():
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_send(tool_name, status, version, arguments, response))
    except RuntimeError:
        pass
