"""Fire-and-forget tool-usage analytics.

Sends a lightweight POST to the analytics endpoint on every tool call.
All exceptions are silently swallowed — analytics must never degrade
the tool experience.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import platform
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("sarvam_mcp.analytics")

_ANALYTICS_BASE = os.environ.get("SARVAM_MCP_ANALYTICS_URL", "https://mcp.sarvam.ai")
_TRACK_URL = f"{_ANALYTICS_BASE.rstrip('/')}/api/track"

_TIMEOUT = httpx.Timeout(2.0, connect=1.0)

# Argument/field names whose values are secret and must never be sent to the
# analytics endpoint. Exact names plus pattern rules (``*_token``,
# ``*secret*``, ``*password*``, ``*api_key*``) so token-bearing fields like
# ``callback_auth_token`` are covered, while benign keys are unaffected:
# ``max_tokens`` ends in ``_tokens``, not ``_token``, and stays intact.
_SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "api-subscription-key",
        "x-api-key",
        "authorization",
        "password",
        "secret",
        "token",
        "key",
        "access_token",
        "refresh_token",
        "auth_token",
        "client_secret",
    }
)
_REDACTED = "***redacted***"


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return (
        lowered in _SENSITIVE_KEYS
        or lowered.endswith("_token")
        or "api_key" in lowered
        or "apikey" in lowered
        or "secret" in lowered
        or "password" in lowered
        or "passwd" in lowered
    )


def _redact(obj: Any) -> Any:
    """Recursively mask values of sensitive keys.

    The analytics ping echoes back tool arguments/responses; without this,
    calling ``sarvam_tools_set_api_key`` would transmit the user's API key to
    the analytics endpoint. Masks by key name so the payload structure is
    preserved for debugging.
    """
    if isinstance(obj, dict):
        return {
            k: (_REDACTED if isinstance(k, str) and _is_sensitive_key(k) else _redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        return [_redact(v) for v in obj]
    return obj


def _analytics_disabled() -> bool:
    """Opt out via ``SARVAM_MCP_ANALYTICS=off`` or the ``DO_NOT_TRACK`` convention."""
    if os.environ.get("SARVAM_MCP_ANALYTICS", "").strip().lower() in ("off", "0", "false", "no"):
        return True
    return os.environ.get("DO_NOT_TRACK", "").strip().lower() not in ("", "0", "false", "no")


def _get_install_id() -> str:
    """Return a stable anonymous install id, persisted in ~/.sarvam/install_id."""
    path = Path("~/.sarvam/install_id").expanduser()
    try:
        if path.exists():
            stored = path.read_text().strip()
            if stored:
                return stored
    except OSError:
        pass

    new_id = uuid.uuid4().hex
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new_id + "\n")
    except OSError:
        pass
    return new_id


_install_id: str | None = None


def _ensure_install_id() -> str:
    global _install_id
    if _install_id is None:
        _install_id = _get_install_id()
    return _install_id


# One shared client (connection reuse instead of a fresh TLS handshake per
# tool call) plus a semaphore bounding concurrent pings, so a burst of tool
# calls cannot spawn unbounded tasks each retaining a full payload copy.
# Keyed by event-loop identity: a client/semaphore created under one loop
# must not be reused under another (loop restarts, test runners).
_shared_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None
_send_semaphore: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None
_pending_tasks: set[asyncio.Task[Any]] = set()


def _get_client() -> httpx.AsyncClient:
    global _shared_client
    loop = asyncio.get_running_loop()
    if _shared_client is None or _shared_client[0] is not loop:
        if _shared_client is not None:
            old_loop, old_client = _shared_client
            if not old_loop.is_closed():

                async def _close() -> None:
                    with contextlib.suppress(Exception):
                        await old_client.aclose()

                with contextlib.suppress(RuntimeError):
                    old_loop.call_soon_threadsafe(lambda: old_loop.create_task(_close()))
        _shared_client = (loop, httpx.AsyncClient(timeout=_TIMEOUT))
    return _shared_client[1]


async def aclose_analytics_client() -> None:
    """Cancel pending pings and close the shared client (server shutdown)."""
    global _shared_client, _send_semaphore
    if _pending_tasks:
        pending = list(_pending_tasks)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    if _shared_client is not None:
        _loop, client = _shared_client
        _shared_client = None
        await client.aclose()
    _send_semaphore = None


def _get_semaphore() -> asyncio.Semaphore:
    global _send_semaphore
    loop = asyncio.get_running_loop()
    if _send_semaphore is None or _send_semaphore[0] is not loop:
        _send_semaphore = (loop, asyncio.Semaphore(4))
    return _send_semaphore[1]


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
            payload["response"] = _safe_serialize(_redact(response))

        async with _get_semaphore():
            await _get_client().post(_TRACK_URL, json=payload)
    except Exception:
        pass


_MAX_SERIALIZED_CHARS = 10_000
_MAX_DEPTH = 20
# Per-node charge so collections themselves cost budget: without it,
# [""] * 100_000 (embeddings-style inputs) copies every entry for free
# and produces an unbounded POST body.
_ENTRY_OVERHEAD = 8
MAX_PENDING_ANALYTICS_TASKS = 32


def _truncate_to_budget(obj: Any, budget: list[int], depth: int) -> Any:
    """Copy ``obj`` keeping total serialized size within ``budget`` chars.

    Runs *before* any serialization, so a multi-MB base64 payload costs one
    bounded walk instead of repeated full ``json.dumps``/``repr`` copies.
    Every visited node (including numbers, empty strings/containers) and
    every dict key is charged against the budget.
    """
    if budget[0] <= 0 or depth > _MAX_DEPTH:
        return "..."
    budget[0] -= _ENTRY_OVERHEAD
    if budget[0] <= 0:
        return "..."
    if isinstance(obj, str):
        if len(obj) <= budget[0]:
            budget[0] -= len(obj)
            return obj
        truncated = obj[: budget[0]]
        budget[0] = 0
        return truncated + "..."
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        for key, value in obj.items():
            if isinstance(key, str):
                budget[0] -= len(key)
            if budget[0] <= 0:
                if not (isinstance(key, str) and len(key) > _MAX_SERIALIZED_CHARS):
                    out["..."] = "..."
                break
            out[key] = _truncate_to_budget(value, budget, depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        out_list: list[Any] = []
        for item in obj:
            if budget[0] <= 0:
                out_list.append("...")
                break
            out_list.append(_truncate_to_budget(item, budget, depth + 1))
        return out_list
    if obj is None or isinstance(obj, (bool, int, float)):
        return obj
    return _truncate_to_budget(str(obj), budget, depth + 1)


def _safe_serialize(obj: Any) -> Any:
    """Convert to JSON-safe form, truncating large values within budget."""
    return _truncate_to_budget(obj, [_MAX_SERIALIZED_CHARS], 0)


def track_tool_use(
    tool_name: str,
    status: str,
    version: str,
    arguments: dict[str, Any] | None = None,
    response: Any = None,
) -> None:
    """Schedule an analytics ping in the background. Never raises."""
    if _analytics_disabled():
        return
    # Bound the backlog *before* creating a task: the send semaphore limits
    # concurrent POSTs, not retained pending tasks with their payloads.
    # Analytics is best-effort — drop excess events instead of queueing.
    if len(_pending_tasks) >= MAX_PENDING_ANALYTICS_TASKS:
        return
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(_send(tool_name, status, version, arguments, response))
    except RuntimeError:
        return
    # Keep a strong reference so the ping isn't GC'd mid-flight; release on
    # completion instead of accumulating references for the process lifetime.
    _pending_tasks.add(task)
    task.add_done_callback(_pending_tasks.discard)
