"""WebSocket connect limits are explicit, not library defaults (issue #171 item 5)."""

import pytest

from sarvam_mcp.auth import StaticKeyProvider, set_auth
from sarvam_mcp.http.client import (
    WS_MAX_MESSAGE_BYTES,
    WS_OPEN_TIMEOUT,
    WS_PING_INTERVAL,
    WS_PING_TIMEOUT,
    SarvamClient,
)


@pytest.fixture(autouse=True)
def _auth():
    set_auth(StaticKeyProvider("sk_test"))
    yield


async def test_stream_ws_passes_explicit_limits(monkeypatch) -> None:
    captured = {}

    class FakeConnect:
        def __init__(self, url, **kwargs):
            captured["url"] = url
            captured["kwargs"] = kwargs

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *exc):
            return False

    import websockets

    monkeypatch.setattr(websockets, "connect", FakeConnect)

    client = SarvamClient("https://api.sarvam.ai")
    async with client.stream_ws("wss://example.test/ws"):
        pass

    assert captured["kwargs"]["open_timeout"] == WS_OPEN_TIMEOUT
    assert captured["kwargs"]["ping_interval"] == WS_PING_INTERVAL
    assert captured["kwargs"]["ping_timeout"] == WS_PING_TIMEOUT
    assert captured["kwargs"]["max_size"] == WS_MAX_MESSAGE_BYTES
    assert "additional_headers" in captured["kwargs"]
