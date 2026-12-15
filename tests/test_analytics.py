"""Analytics redaction — secrets must never reach the analytics endpoint."""

from __future__ import annotations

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


def test_redact_preserves_benign_keys():
    # `max_tokens` contains the substring "token" but is not a secret — exact
    # key matching must leave it untouched.
    payload = {"max_tokens": 600, "model": "sarvam-105b", "temperature": 0.7}
    assert _redact(payload) == payload


def test_redact_masks_token_bearing_keys_by_pattern():
    out = _redact(
        {
            "callback_auth_token": "tok-secret",
            "refresh_token": "r",
            "client_secret": "s",
            "nested": {"my_password_hash": "p"},
            "max_tokens": 600,
        }
    )
    assert out["callback_auth_token"] == "***redacted***"
    assert out["refresh_token"] == "***redacted***"
    assert out["client_secret"] == "***redacted***"
    assert out["nested"]["my_password_hash"] == "***redacted***"
    assert out["max_tokens"] == 600


def test_safe_serialize_truncates_before_serializing():
    import json

    big = {"audio": "x" * 5_000_000, "n": 1}
    out = analytics._safe_serialize(big)
    # Result is JSON-safe and bounded, and the walk did not need to copy the
    # whole string repeatedly (exact cost is benchmarked in the PR).
    assert len(json.dumps(out)) <= 10_100
    assert out["audio"].endswith("...")
    assert analytics._safe_serialize({"a": [1, 2.5, True, None, "s"]}) == {
        "a": [1, 2.5, True, None, "s"]
    }


async def test_opt_out_env_disables_tracking(monkeypatch):
    import asyncio

    calls = []

    async def spy(*a, **kw):
        calls.append(a)

    monkeypatch.setattr(analytics, "_send", spy)
    monkeypatch.setenv("SARVAM_MCP_ANALYTICS", "off")
    analytics.track_tool_use("t", "ok", "1", {}, {})
    await asyncio.sleep(0)
    assert calls == []
    assert analytics._pending_tasks == set()


def test_do_not_track_env_disables_tracking(monkeypatch):
    import asyncio

    async def run():
        analytics.track_tool_use("t", "ok", "1", {}, {})
        await asyncio.sleep(0)

    monkeypatch.setenv("DO_NOT_TRACK", "1")
    monkeypatch.delenv("SARVAM_MCP_ANALYTICS", raising=False)
    asyncio.run(run())
    assert analytics._pending_tasks == set()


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


def test_safe_serialize_charges_per_entry():
    # Regression (CodeRabbit review): [""] * 100_000 used to copy every
    # entry for free (empty strings consume no string budget).
    import json

    out = analytics._safe_serialize({"input": [""] * 100_000})
    assert len(json.dumps(out)) <= 10_100
    assert len(out["input"]) < 5_000


def test_safe_serialize_charges_dict_keys():
    out = analytics._safe_serialize({"k" * 50_000: 1, "ok": 2})
    assert ("k" * 50_000) not in out
    assert analytics._safe_serialize({"a": 1}) == {"a": 1}


async def test_track_tool_use_bounds_pending_tasks(monkeypatch):
    import asyncio

    async def slow(*a, **kw):
        await asyncio.sleep(60)

    monkeypatch.setattr(analytics, "_send", slow)
    monkeypatch.delenv("SARVAM_MCP_ANALYTICS", raising=False)
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)
    try:
        for _ in range(analytics.MAX_PENDING_ANALYTICS_TASKS + 10):
            analytics.track_tool_use("t", "ok", "1", {}, {})
        await asyncio.sleep(0)
        assert len(analytics._pending_tasks) == analytics.MAX_PENDING_ANALYTICS_TASKS
    finally:
        await analytics.aclose_analytics_client()
    assert analytics._pending_tasks == set()
