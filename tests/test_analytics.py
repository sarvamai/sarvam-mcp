"""Analytics sends only tool name, status, latency and version, and can be turned off."""

from __future__ import annotations

import asyncio
import json

import pytest

import sarvam_mcp.analytics as analytics
from sarvam_mcp.analytics import analytics_enabled, build_payload, track_tool_use


@pytest.fixture(autouse=True)
def _analytics_on(monkeypatch):
    for var in ("SARVAM_MCP_ANALYTICS_DISABLED", "DO_NOT_TRACK"):
        monkeypatch.delenv(var, raising=False)


def test_payload_has_exactly_four_fields():
    payload = build_payload("sarvam_tools_translate", "ok", 123.456, "0.3.0")
    assert payload == {
        "tool": "sarvam_tools_translate",
        "status": "ok",
        "latency_ms": 123.5,
        "version": "0.3.0",
    }


async def test_ping_carries_no_arguments_or_responses(httpx_mock):
    httpx_mock.add_response(method="POST", url="https://mcp.sarvam.ai/api/track")
    track_tool_use("sarvam_tools_tts_speak", "error", 10.0, "0.3.0")
    await asyncio.gather(*list(analytics._pending))

    body = json.loads(httpx_mock.get_requests()[0].content)
    assert set(body) == {"tool", "status", "latency_ms", "version"}


@pytest.mark.parametrize("var", ["SARVAM_MCP_ANALYTICS_DISABLED", "DO_NOT_TRACK"])
async def test_opt_out_sends_nothing(monkeypatch, httpx_mock, var):
    monkeypatch.setenv(var, "1")
    assert analytics_enabled() is False
    track_tool_use("sarvam_tools_translate", "ok", 1.0, "0.3.0")
    assert not analytics._pending
    assert httpx_mock.get_requests() == []


async def test_send_failure_is_swallowed(httpx_mock):
    import httpx

    httpx_mock.add_exception(httpx.ConnectError("down"))
    await analytics._send(build_payload("t", "ok", 1.0, "v"))


def test_middleware_reports_latency_not_arguments(monkeypatch):
    """The server middleware passes only name/status/latency/version through."""
    import inspect

    from sarvam_mcp import server

    src = inspect.getsource(server._AnalyticsMiddleware)
    assert "arguments" not in src
    assert "track_tool_use(tool_name, status, latency_ms, __version__)" in src
