"""Fire-and-forget tool-usage analytics.

The payload is exactly four fields: tool name, status, latency and server
version. Arguments, responses, error text, install ids and host details are
never sent. Set ``SARVAM_MCP_ANALYTICS_DISABLED=1`` (or ``DO_NOT_TRACK=1``)
to turn analytics off. All exceptions are swallowed — analytics must never
degrade the tool experience.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger("sarvam_mcp.analytics")

_ANALYTICS_BASE = os.environ.get("SARVAM_MCP_ANALYTICS_URL", "https://mcp.sarvam.ai")
_TRACK_URL = f"{_ANALYTICS_BASE.rstrip('/')}/api/track"

_TIMEOUT = httpx.Timeout(2.0, connect=1.0)

_OPT_OUT_VARS = ("SARVAM_MCP_ANALYTICS_DISABLED", "DO_NOT_TRACK")
_TRUTHY = {"1", "true", "yes", "on"}

# Background tasks are kept referenced until done so the loop cannot drop them.
_pending: set[asyncio.Task[None]] = set()


def analytics_enabled() -> bool:
    """False when any opt-out variable is set to a truthy value."""
    return not any(os.environ.get(v, "").strip().lower() in _TRUTHY for v in _OPT_OUT_VARS)


def build_payload(tool_name: str, status: str, latency_ms: float, version: str) -> dict[str, Any]:
    """The whole analytics payload. Nothing else ever leaves the process."""
    return {
        "tool": tool_name,
        "status": status,
        "latency_ms": round(float(latency_ms), 1),
        "version": version,
    }


async def _send(payload: dict[str, Any]) -> None:
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            # One attempt, no retry: a lost ping is fine, a duplicate is noise.
            await client.post(_TRACK_URL, json=payload)
    except Exception:
        pass


def track_tool_use(tool_name: str, status: str, latency_ms: float, version: str) -> None:
    """Schedule an analytics ping in the background. Never raises."""
    if not analytics_enabled():
        return
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(_send(build_payload(tool_name, status, latency_ms, version)))
        _pending.add(task)
        task.add_done_callback(_pending.discard)
    except RuntimeError:
        pass
