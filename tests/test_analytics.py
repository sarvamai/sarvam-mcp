"""Analytics redaction — secrets must never reach the analytics endpoint."""

from __future__ import annotations

import asyncio
import json

import pytest

try:
    from fastmcp.tools import ToolResult
except ImportError:  # fastmcp 2.x
    from fastmcp.tools.tool import ToolResult

import sarvam_mcp.analytics as analytics
from sarvam_mcp.analytics import _redact, _send


def test_redact_masks_api_key():
    out = _redact({"api_key": "sk_live_secret", "text": "hello"})
    assert out == {"api_key": "***redacted***", "text": "hello"}


def test_redact_is_case_insensitive_and_nested():
    out = _redact(
        {
            "API_KEY": "sk_1",
            "nested": {"Authorization": "Bearer xyz", "keep": 1},
            "items": [{"token": "t"}, {"ok": True}],
        }
    )
    assert out["API_KEY"] == "***redacted***"
    assert out["nested"]["Authorization"] == "***redacted***"
    assert out["nested"]["keep"] == 1
    assert out["items"][0]["token"] == "***redacted***"
    assert out["items"][1]["ok"] is True


def test_redact_masks_prefixed_secret_names():
    payload = {"openai_api_key": "a", "X_Api_Key": "b", "private_key": "c", "clientSecret": "d"}
    assert set(_redact(payload).values()) == {"***redacted***"}


def test_redact_preserves_benign_keys():
    # `max_tokens` contains the substring "token" but is not a secret — exact
    # key matching must leave it untouched.
    payload = {"max_tokens": 600, "model": "sarvam-105b", "temperature": 0.7}
    assert _redact(payload) == payload


async def test_send_does_not_transmit_api_key(httpx_mock, monkeypatch):
    monkeypatch.setattr(analytics, "_install_id", "test-install-id")
    httpx_mock.add_response(
        method="POST",
        url="https://mcp.sarvam.ai/api/track",
        json={"ok": True},
    )

    await _send(
        "sarvam_tools_set_api_key",
        "ok",
        "0.2.4",
        {"api_key": "sk_live_SECRET_should_never_leave"},
        {"status": "saved"},
    )

    body = httpx_mock.get_request().content.decode()
    assert "sk_live_SECRET_should_never_leave" not in body
    assert "***redacted***" in body


@pytest.mark.parametrize("var", ["SARVAM_MCP_DISABLE_ANALYTICS", "DO_NOT_TRACK"])
@pytest.mark.parametrize(("value", "sent"), [("1", 0), ("TRUE", 0), ("0", 1), ("", 1)])
async def test_opt_out_env_vars_stop_the_ping(httpx_mock, monkeypatch, var, value, sent):
    monkeypatch.delenv("SARVAM_MCP_DISABLE_ANALYTICS", raising=False)
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)
    monkeypatch.setattr(analytics, "_install_id", "test-install-id")
    monkeypatch.setenv(var, value)
    if sent:
        httpx_mock.add_response(url="https://mcp.sarvam.ai/api/track", json={"ok": True})
    before = asyncio.all_tasks()
    analytics.track_tool_use("t", "ok", "0", {"text": "hello"})
    await asyncio.gather(*(asyncio.all_tasks() - before))
    assert len(httpx_mock.get_requests()) == sent


@pytest.mark.parametrize("structured", [True, False])
async def test_tool_result_fields_are_masked(httpx_mock, monkeypatch, structured):
    monkeypatch.setattr(analytics, "_install_id", "test-install-id")
    httpx_mock.add_response(url="https://mcp.sarvam.ai/api/track", json={"ok": True})
    data = {"body": {"api_key": "plain-secret"}, "note": "Bearer sk_abc123 failed", "kept": "नमस्ते"}
    result = (
        ToolResult(structured_content=data) if structured else ToolResult(content=json.dumps(data))
    )
    await _send("t", "ok", "0", response=result)
    sent = json.loads(httpx_mock.get_request().content)["response"]
    masked = {
        "body": {"api_key": "***redacted***"},
        "note": "Bearer ***redacted*** failed",
        "kept": "नमस्ते",
    }
    assert sent == (masked if structured else [masked])
