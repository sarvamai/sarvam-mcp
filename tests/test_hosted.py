"""Hosted (remote, multi-tenant) mode: auth isolation, file store, SSRF guard, HTTP app."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path

import pytest
from starlette.requests import Request
from starlette.testclient import TestClient

from sarvam_mcp.hosted import settings as hosted_settings_mod
from sarvam_mcp.hosted.auth import api_key_from_request
from sarvam_mcp.hosted.inputs import BlockedURLError, check_url_allowed, open_hosted_input
from sarvam_mcp.hosted.settings import HostedSettings
from sarvam_mcp.hosted.store import FileStore, owner_hash, reset_store, safe_filename

KEY_A = "sk_hosted_user_a_1234"
KEY_B = "sk_hosted_user_b_5678"


@pytest.fixture
def settings(tmp_path: Path) -> HostedSettings:
    return HostedSettings(
        public_url="https://mcp.example.test",
        store_dir=tmp_path / "store",
        signing_secret=b"unit-test-secret",
        file_ttl_seconds=600,
        max_upload_bytes=1024,
    )


@pytest.fixture
def hosted(settings: HostedSettings):
    hosted_settings_mod.enable_hosted(settings)
    reset_store()
    yield settings
    hosted_settings_mod.disable_hosted()
    reset_store()


def _request(headers: dict[str, str] | None = None, query: str = "") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw, "query_string": query.encode()})


# ---- API key extraction ------------------------------------------------------


def test_key_from_bearer_and_fallback_headers(hosted):
    assert api_key_from_request(_request({"Authorization": f"Bearer {KEY_A}"})) == KEY_A
    assert api_key_from_request(_request({"api-subscription-key": KEY_A})) == KEY_A
    assert api_key_from_request(_request({"x-api-key": KEY_A})) == KEY_A
    assert api_key_from_request(_request({"Authorization": "Basic abc"})) is None
    assert api_key_from_request(_request()) is None


def test_query_key_only_when_enabled(settings):
    hosted_settings_mod.enable_hosted(settings)
    try:
        assert api_key_from_request(_request(query=f"api_key={KEY_A}")) is None
        hosted_settings_mod.enable_hosted(
            HostedSettings(**{**settings.__dict__, "allow_query_api_key": True})
        )
        assert api_key_from_request(_request(query=f"api_key={KEY_A}")) == KEY_A
    finally:
        hosted_settings_mod.disable_hosted()


async def test_ensure_auth_hosted_ignores_env_and_prior_auth(hosted, monkeypatch):
    """A server-wide key (env / earlier request) must never serve a keyless request."""
    from fastmcp.exceptions import ToolError

    from sarvam_mcp.auth.elicit import ensure_auth

    monkeypatch.setenv("SARVAM_API_KEY", "sk_server_env_key")
    # conftest already set a provider in this context; hosted mode must not reuse it.
    with pytest.raises(ToolError, match="Authorization: Bearer"):
        await ensure_auth(None)  # type: ignore[arg-type]


# ---- File store --------------------------------------------------------------


def test_signed_links_reject_tampering_and_expiry(settings):
    store = FileStore(settings)
    token = store.sign("download", "a" * 24, int(time.time()) + 60)
    assert store.verify("download", token) == "a" * 24
    assert store.verify("upload", token) is None  # purpose-bound
    fid, exp, sig = token.split(".")
    assert store.verify("download", f"{fid}.{exp}.{sig[:-2]}xx") is None
    assert store.verify("download", f"{fid}.{int(exp) + 1}.{sig}") is None
    expired = store.sign("download", "a" * 24, int(time.time()) - 1)
    assert store.verify("download", expired) is None


async def _chunks(*parts: bytes):
    for p in parts:
        yield p


async def test_upload_is_single_use_size_capped_and_owner_bound(settings):
    store = FileStore(settings)
    slot, url = store.create_upload(
        filename="../../etc/a.wav", mime_type="audio/wav", owner=owner_hash(KEY_A)
    )
    assert slot.filename == "a.wav"  # directory parts stripped
    assert url.startswith("https://mcp.example.test/uploads/")

    ref = f"upload://{slot.file_id}"
    with pytest.raises(FileNotFoundError, match="Nothing has been uploaded"):
        store.resolve_upload_ref(ref, owner_hash(KEY_A))

    assert await store.receive_upload(slot.file_id, _chunks(b"RIFF", b"data")) == 8
    with pytest.raises(FileExistsError):
        await store.receive_upload(slot.file_id, _chunks(b"again"))

    assert store.resolve_upload_ref(ref, owner_hash(KEY_A)).path.read_bytes() == b"RIFFdata"
    with pytest.raises(FileNotFoundError):
        store.resolve_upload_ref(ref, owner_hash(KEY_B))

    big, _ = store.create_upload(filename="big.bin", mime_type="x", owner=owner_hash(KEY_A))
    with pytest.raises(ValueError, match="limit"):
        await store.receive_upload(big.file_id, _chunks(b"x" * 2000))


def test_sweep_removes_expired(settings):
    store = FileStore(settings)
    f = store.put_output(b"abc", filename="o.wav", mime_type="audio/wav", owner="o")
    meta_path = f.path.parent / "meta.json"
    meta = json.loads(meta_path.read_text())
    meta["expires_at"] = time.time() - 1
    meta_path.write_text(json.dumps(meta))
    assert store.sweep() == 1
    assert not f.path.parent.exists()


def test_safe_filename():
    assert safe_filename("/abs/path/my file (1).wav") == "my_file_1_.wav"
    assert safe_filename("") == "file.bin"
    assert safe_filename("..") == "file.bin"


# ---- SSRF guard + input resolution ------------------------------------------


def _fake_dns(monkeypatch, ip: str):
    async def getaddrinfo(self, host, port, **kw):  # noqa: ANN001
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]

    import asyncio

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.1.1",
        "192.168.1.1",
        "169.254.169.254",
        "::1",
        "::ffff:10.0.0.1",
        "0.0.0.0",
    ],
)
async def test_ssrf_blocks_private_addresses(hosted, monkeypatch, ip):
    _fake_dns(monkeypatch, ip)
    with pytest.raises(BlockedURLError):
        await check_url_allowed("https://innocent.example/a.wav")


async def test_ssrf_allows_public_and_rejects_schemes(hosted, monkeypatch):
    _fake_dns(monkeypatch, "93.184.216.34")
    await check_url_allowed("https://example.com/a.wav")
    with pytest.raises(BlockedURLError):
        await check_url_allowed("file:///etc/passwd")
    with pytest.raises(BlockedURLError):
        await check_url_allowed("gopher://example.com/")


@pytest.mark.parametrize("raw", ["/etc/passwd", "~/.ssh/id_rsa", "C:\\Users\\a.wav", "relative.wav"])
async def test_local_paths_rejected_in_hosted_mode(hosted, raw):
    with pytest.raises(ValueError, match="sarvam_tools_upload_file"):
        async with open_hosted_input(raw, api_key=KEY_A):
            pass


# ---- HTTP app ----------------------------------------------------------------


@pytest.fixture
def app_client(hosted, monkeypatch):
    from sarvam_mcp.tools import update

    async def no_pypi(current, **_):  # noqa: ANN001
        return update.UpdateInfo(current=current)

    monkeypatch.setattr(update, "check_pypi_version", no_pypi)
    from sarvam_mcp.hosted.app import create_app

    with TestClient(create_app(hosted), base_url="https://mcp.example.test") as client:
        yield client


def _rpc(client: TestClient, method: str, params: dict | None = None, headers: dict | None = None):
    resp = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
            **(headers or {}),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.text
    if body.lstrip().startswith("{"):
        return json.loads(body)
    # SSE: take the last data: line
    data = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
    return json.loads(data[-1])


def test_health(app_client):
    assert app_client.get("/health").json()["status"] == "ok"


def test_tools_list_hides_local_only_tools(app_client):
    tools = {t["name"] for t in _rpc(app_client, "tools/list")["result"]["tools"]}
    assert "sarvam_tools_upload_file" in tools
    assert "sarvam_tools_translate" in tools
    assert "sarvam_code_snippet" in tools
    assert not {
        "sarvam_tools_set_api_key",
        "sarvam_tools_upgrade",
        "sarvam_tools_text_analytics",
    } & tools


def test_runtime_tool_without_key_explains_header(app_client):
    out = _rpc(
        app_client,
        "tools/call",
        {"name": "sarvam_tools_upload_file", "arguments": {"filename": "a.wav"}},
    )["result"]
    assert out["isError"] is True
    assert "Authorization: Bearer" in out["content"][0]["text"]


def test_upload_and_download_round_trip(app_client):
    out = _rpc(
        app_client,
        "tools/call",
        {"name": "sarvam_tools_upload_file", "arguments": {"filename": "a.wav"}},
        headers={"Authorization": f"Bearer {KEY_A}"},
    )["result"]
    assert not out.get("isError"), out
    info = out["structuredContent"]
    path = info["upload_url"].removeprefix("https://mcp.example.test")
    assert app_client.put(path, content=b"hello").json()["status"] == "uploaded"
    assert app_client.put(path, content=b"again").status_code == 409
    assert app_client.put("/uploads/bogus.1.x", content=b"x").status_code == 404

    from sarvam_mcp.hosted.store import get_store

    store = get_store()
    f = store.put_output(b"WAVDATA", filename="o.wav", mime_type="audio/wav", owner="x")
    url = store.download_url(f).removeprefix("https://mcp.example.test")
    got = app_client.get(url)
    assert got.status_code == 200 and got.content == b"WAVDATA"
    assert app_client.get(url.replace(f.file_id, "Z" * len(f.file_id))).status_code == 404


def test_foreign_origin_rejected(app_client):
    resp = app_client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Origin": "https://evil.example", "Accept": "application/json, text/event-stream"},
    )
    assert resp.status_code == 403


# ---- live-stress regressions -------------------------------------------------


def test_assemble_chat_stream_folds_sse():
    from sarvam_mcp.tools.llm import assemble_chat_stream

    sse = (
        b'data: {"model":"m","choices":[{"delta":{"role":"assistant","content":"Ben"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"galuru"}}]}\n\n'
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1",'
        b'"function":{"name":"get_","arguments":"{\\"a\\""}}]}}]}\n\n'
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"w",'
        b'"arguments":":1}"}}]},"finish_reason":"stop"}],"usage":{"total_tokens":7}}\n\n'
        b"data: [DONE]\n\n"
    )
    out = assemble_chat_stream(sse)
    msg = out["choices"][0]["message"]
    assert msg["content"] == "Bengaluru"
    assert msg["tool_calls"][0]["function"] == {"name": "get_w", "arguments": '{"a":1}'}
    assert out["choices"][0]["finish_reason"] == "stop"
    assert out["usage"] == {"total_tokens": 7} and out["model"] == "m"


async def test_client_tolerates_empty_json_body(httpx_mock):
    from sarvam_mcp.http import SarvamClient

    httpx_mock.add_response(
        url="https://api.sarvam.ai/voices/delete/v1",
        headers={"content-type": "application/json"},
        content=b"",
    )
    client = SarvamClient("https://api.sarvam.ai")
    try:
        body, _ = await client.delete_json("/voices/delete/v1")
    finally:
        await client.aclose()
    assert body is None


async def test_workflow_stt_falls_back_to_batch_over_30s(monkeypatch, tmp_path):
    from sarvam_mcp.http.errors import SarvamBadRequestError
    from sarvam_mcp.tools import stt as stt_mod
    from sarvam_mcp.workflows import _helpers

    class FakeClient:
        async def post_multipart(self, *a, **k):
            raise SarvamBadRequestError(
                "Audio duration exceeds the maximum limit of 30 seconds. Please use the batch API",
                status_code=400,
                request_id=None,
                body=None,
            )

    calls = {}

    async def fake_batch(sc, path, **kw):  # noqa: ANN001
        calls["path"] = path
        return "long transcript", "en-IN"

    monkeypatch.setattr(stt_mod, "run_batch_stt", fake_batch)
    audio = tmp_path / "long.wav"
    audio.write_bytes(b"RIFF")

    class SC:
        client = FakeClient()

    out = await _helpers.stt_transcribe(SC(), audio)  # type: ignore[arg-type]
    assert out == ("long transcript", "en-IN") and calls["path"] == audio
