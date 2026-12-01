"""Hosted mode: HTTP transport, per-request auth, SSRF guard, isolation, outputs, stdio unchanged."""

from __future__ import annotations

import asyncio
import base64
import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from sarvam_mcp import runtime
from sarvam_mcp.auth import remote
from sarvam_mcp.auth.context import _current
from sarvam_mcp.http import ssrf
from sarvam_mcp.http.ssrf import BlockedURLError, check_url, is_blocked_ip

ACCEPT = "application/json, text/event-stream"
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "t", "version": "0"},
    },
}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SARVAM_MCP_ANALYTICS_DISABLED", "1")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    from sarvam_mcp.server import build_http_app

    application = build_http_app(
        public_url="http://testserver",
        authorization_server="https://mcp.sarvam.ai/voice-agents",
    )
    yield application
    runtime.set_remote(False)


@pytest.fixture
async def http(app):
    inner = app.app  # ApiKeyHeaderMiddleware wraps the Starlette app
    started, stop = asyncio.Event(), asyncio.Event()

    async def run_lifespan():
        # Own task: the lifespan's cancel scope must be entered and exited in one task.
        async with inner.router.lifespan_context(inner):
            started.set()
            await stop.wait()

    task = asyncio.create_task(run_lifespan())
    await started.wait()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    stop.set()
    await task


def _rpc(method: str, params: dict | None = None, id_: int = 2) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


async def _post(http, body, headers):
    return await http.post(
        "/mcp", json=body, headers={"accept": ACCEPT, "mcp-protocol-version": "2025-06-18", **headers}
    )


# ---- transport ---------------------------------------------------------------


async def test_health_needs_no_auth(http):
    r = await http.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


async def test_unauthenticated_mcp_gets_401_with_resource_metadata(http):
    r = await _post(http, INIT, {})
    assert r.status_code == 401
    assert "resource_metadata" in r.headers.get("www-authenticate", "")


async def test_protected_resource_metadata_names_sarvam_sign_in(http):
    r = await http.get("/.well-known/oauth-protected-resource/mcp")
    assert r.status_code == 200
    assert r.json()["authorization_servers"] == ["https://mcp.sarvam.ai/voice-agents"]


@pytest.mark.parametrize(
    "headers",
    [{"api-subscription-key": "sk_test_abcdefgh1234"}, {"authorization": "Bearer sk_test_abcdefgh1234"}],
)
async def test_tools_list_with_api_key(http, headers):
    assert (await _post(http, INIT, headers)).status_code == 200
    r = await _post(http, _rpc("tools/list"), headers)
    assert r.status_code == 200
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert "sarvam_tools_translate" in names
    # Tools that need the server's own disk are not offered when hosted.
    assert names.isdisjoint(runtime.LOCAL_ONLY_TOOLS)


async def test_garbage_bearer_is_401(http):
    r = await _post(http, INIT, {"authorization": "Bearer not-a-key"})
    assert r.status_code == 401


# ---- per-request credentials & isolation ------------------------------------


async def test_each_request_uses_its_own_key(http, httpx_mock):
    seen: list[str] = []

    async def translate(request: httpx.Request):
        key = request.headers["api-subscription-key"]
        await asyncio.sleep(0.05)  # overlap the two calls
        seen.append(key)
        return httpx.Response(200, json={"translated_text": key[-4:], "request_id": "r"})

    httpx_mock.add_callback(translate, url="https://api.sarvam.ai/translate", is_reusable=True)

    async def call(key: str) -> dict:
        h = {"api-subscription-key": key}
        r = await _post(
            http,
            _rpc("tools/call", {"name": "sarvam_tools_translate", "arguments": {
                "input": "hello", "source_language_code": "en-IN", "target_language_code": "hi-IN"}}),
            h,
        )
        return r.json()

    a, b = await asyncio.gather(call("sk_alice_aaaaaaaa1111"), call("sk_bob_bbbbbbbbbb2222"))
    assert sorted(seen) == ["sk_alice_aaaaaaaa1111", "sk_bob_bbbbbbbbbb2222"]
    assert "1111" in json.dumps(a["result"]) and "2222" in json.dumps(b["result"])


async def test_remote_never_falls_back_to_process_key(monkeypatch):
    """With no request credential, the server's own SARVAM_API_KEY must not be used."""
    from fastmcp.exceptions import ToolError

    from sarvam_mcp.auth.elicit import ensure_auth

    monkeypatch.setenv("SARVAM_API_KEY", "sk_server_key_should_not_leak")
    runtime.set_remote(True)
    try:
        with pytest.raises(ToolError):
            await ensure_auth(None)  # type: ignore[arg-type]
    finally:
        runtime.set_remote(False)


def test_shared_client_keeps_no_cookies():
    from sarvam_mcp.http import SarvamClient

    client = SarvamClient("https://api.sarvam.ai")
    req = httpx.Request("GET", "https://api.sarvam.ai/x")
    resp = httpx.Response(200, headers={"set-cookie": "affinity=alice; Path=/"}, request=req)
    client._client.cookies.extract_cookies(resp)
    assert len(client._client.cookies) == 0


# ---- SSO JWT verification + token exchange -------------------------------------


@pytest.fixture
def es256(monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setattr(remote.SarvamTokenVerifier, "_signing_key", lambda self, t: key.public_key())
    return key


def _jwt(key, **over):
    claims = {
        "iss": "https://auth.sarvam.ai",
        "aud": "sarvam-internal",
        "email": "dev@example.com",
        "org_id": "org-1",
        "workspace_id": "ws-1",
        "sub_id": "user-1",
        "exp": int(time.time()) + 3600,
    } | over
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": "k"})


async def test_sso_jwt_verified(es256):
    tok = await remote.SarvamTokenVerifier().verify_token(_jwt(es256))
    assert tok is not None
    assert tok.subject == "user-1" and tok.claims["org_id"] == "org-1"
    assert tok.claims[remote.CREDENTIAL_CLAIM] == "sso_jwt"


@pytest.mark.parametrize(
    "over", [{"aud": "other"}, {"iss": "https://evil"}, {"exp": int(time.time()) - 5}, {"email": None}]
)
async def test_bad_sso_jwt_rejected(es256, over):
    assert await remote.SarvamTokenVerifier().verify_token(_jwt(es256, **over)) is None


async def test_sso_without_exchange_says_so(es256, monkeypatch):
    tok = await remote.SarvamTokenVerifier().verify_token(_jwt(es256))
    monkeypatch.setattr(remote, "get_access_token", lambda: tok)
    remote.configure_token_exchange(remote.UnconfiguredTokenExchange())
    with pytest.raises(remote.TokenExchangeUnavailableError, match="api-subscription-key"):
        await remote.provider_for_current_request()


async def test_http_token_exchange_posts_once(es256, monkeypatch, httpx_mock):
    httpx_mock.add_response(
        method="POST", url="https://exchange.test/token", json={"access_token": "sk_minted_12345678"}
    )
    tok = await remote.SarvamTokenVerifier().verify_token(_jwt(es256))
    monkeypatch.setattr(remote, "get_access_token", lambda: tok)
    remote.configure_token_exchange(remote.HttpTokenExchange("https://exchange.test/token"))
    try:
        provider = await remote.provider_for_current_request()
        assert await provider.headers() == {"api-subscription-key": "sk_minted_12345678"}
        form = httpx_mock.get_requests()[0].content.decode()
        assert "grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Atoken-exchange" in form
    finally:
        remote.configure_token_exchange(remote.UnconfiguredTokenExchange())


# ---- SSRF guard ------------------------------------------------------------------


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.100.100.200",
     "0.0.0.0", "::1", "fe80::1", "fd00:ec2::254", "::ffff:127.0.0.1", "224.0.0.1"],
)
def test_internal_ips_blocked(ip):
    assert is_blocked_ip(ip)


def test_public_ip_allowed():
    assert not is_blocked_ip("8.8.8.8")


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://x.com/a", "http://localhost/a", "http://127.0.0.1/a",
     "http://[::1]/a", "http://169.254.169.254/latest/meta-data", "http://metadata.google.internal/",
     "https://user:pw@example.com/a"],
)
def test_bad_urls_rejected(url):
    with pytest.raises(BlockedURLError):
        check_url(url)


async def test_dns_to_private_blocked_at_connect(monkeypatch):
    async def fake_getaddrinfo(host, port, **kw):
        return [(2, 1, 6, "", ("10.0.0.5", port))]

    monkeypatch.setattr(ssrf.anyio, "getaddrinfo", fake_getaddrinfo)
    async with ssrf.guarded_client(httpx.Timeout(5.0)) as client:
        with pytest.raises(httpx.ConnectError, match="non-public"):
            await client.get("http://rebind.example.com/a.wav")


async def test_remote_refuses_file_path_and_private_url():
    from fastmcp.exceptions import ToolError

    from sarvam_mcp.tools._common import resolve_file_input

    runtime.set_remote(True)
    try:
        with pytest.raises(ToolError, match="server's disk"):
            async with resolve_file_input(file_path="/etc/passwd"):
                pass
        with pytest.raises(BlockedURLError):
            async with resolve_file_input(file_url="http://169.254.169.254/x", filename="a.wav"):
                pass
    finally:
        runtime.set_remote(False)


# ---- outputs ---------------------------------------------------------------------


async def test_tts_audio_returned_as_embedded_resource(http, httpx_mock):
    wav = b"RIFF0000WAVEfake"
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/text-to-speech",
        json={"audios": [base64.b64encode(wav).decode()], "request_id": "r"},
    )
    h = {"api-subscription-key": "sk_test_abcdefgh1234"}
    r = await _post(
        http,
        _rpc("tools/call", {"name": "sarvam_tools_tts_speak", "arguments": {
            "text": "namaste", "target_language_code": "hi-IN"}}),
        h,
    )
    result = r.json()["result"]
    blobs = [c for c in result["content"] if c["type"] == "resource"]
    assert len(blobs) == 1
    assert base64.b64decode(blobs[0]["resource"]["blob"]) == wav
    structured = result.get("structuredContent") or {}
    assert structured.get("file_path") is None


# ---- stdio unchanged -------------------------------------------------------------


def test_stdio_is_default(monkeypatch):
    import sys

    from sarvam_mcp import server

    called = {}
    monkeypatch.setattr(sys, "argv", ["sarvam-mcp"])
    monkeypatch.delenv("SARVAM_MCP_TRANSPORT", raising=False)

    class Fake:
        def run(self):
            called["stdio"] = True

    monkeypatch.setattr(server, "build_server", lambda **kw: Fake())
    monkeypatch.setattr(server, "_run_http", lambda *a: called.setdefault("http", True))
    server.main()
    assert called == {"stdio": True}
    assert runtime.is_remote() is False


async def test_stdio_server_lists_local_tools():
    from fastmcp import Client

    from sarvam_mcp.server import build_server

    async with Client(build_server()) as c:
        names = {t.name for t in await c.list_tools()}
    assert "sarvam_tools_set_api_key" in names and "sarvam_tools_translate" in names


async def test_stdio_context_var_unaffected():
    # conftest sets a key in context; stdio path still honours it.
    assert _current.get() is not None
