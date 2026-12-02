"""Round 4 docs sync (docs.sarvam.ai as of 2026-12-02)."""

from __future__ import annotations

import base64
import json

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.tools import stt
from tests.tools.conftest import call_tool

B64 = base64.b64encode(b"x").decode()

# ---- STT: timestamp_granularity (changelog 2026-11-26) ----------------------


async def test_stt_word_timestamps_sent_and_returned(make_server, httpx_mock):
    words = [{"text": "नमस्ते,", "start": 0.018, "end": 0.667}, {"text": "ठीक", "start": None, "end": None}]
    httpx_mock.add_response(
        url="https://api.sarvam.ai/speech-to-text",
        json={"transcript": "नमस्ते, ठीक", "language_code": "hi-IN", "words": words},
    )
    out = await call_tool(
        make_server(stt),
        "sarvam_tools_stt_transcribe",
        audio_base64=B64,
        filename="a.wav",
        timestamp_granularity="word",
    )
    sent = httpx_mock.get_requests()[0].content
    assert b'name="timestamp_granularity"' in sent and b"word" in sent
    assert out["words"] == words and "segments" not in out


async def test_stt_segment_timestamps_returned(make_server, httpx_mock):
    segments = [{"text": "hello", "start": 0.0, "end": 6.79}]
    httpx_mock.add_response(
        url="https://api.sarvam.ai/speech-to-text",
        json={"transcript": "hello", "segments": segments},
    )
    out = await call_tool(
        make_server(stt),
        "sarvam_tools_stt_transcribe",
        audio_base64=B64,
        filename="a.wav",
        model="saaras:v3",
        mode="translate",
        timestamp_granularity="segment",
    )
    assert out["segments"] == segments


async def test_stt_omits_granularity_by_default(make_server, httpx_mock):
    httpx_mock.add_response(url="https://api.sarvam.ai/speech-to-text", json={"transcript": "x"})
    out = await call_tool(
        make_server(stt), "sarvam_tools_stt_transcribe", audio_base64=B64, filename="a.wav"
    )
    assert b"timestamp_granularity" not in httpx_mock.get_requests()[0].content
    assert "words" not in out and "segments" not in out


@pytest.mark.parametrize(
    ("model", "mode", "match"),
    [("saaras:v3", "transcribe", "only by saaras:v4"), ("saaras:v4", "translate", "mode 'translate'")],
)
async def test_stt_word_timestamps_rejected_like_the_api(make_server, model, mode, match):
    with pytest.raises(ToolError, match=match):
        await call_tool(
            make_server(stt),
            "sarvam_tools_stt_transcribe",
            audio_base64=B64,
            filename="a.wav",
            model=model,
            mode=mode,
            timestamp_granularity="word",
        )
    with pytest.raises(ToolError, match=match):
        await call_tool(
            make_server(stt),
            "sarvam_tools_stt_batch_submit",
            audio_base64=B64,
            filename="a.wav",
            model=model,
            mode=mode,
            timestamp_granularity="word",
        )


async def test_stt_batch_sends_granularity_in_job_parameters(make_server, httpx_mock, monkeypatch):
    monkeypatch.setattr(stt, "POLL_INTERVAL_SECONDS", 0)
    base = "https://api.sarvam.ai/speech-to-text/job/v1"
    words = [{"text": "hi", "start": 0.1, "end": 0.4}]
    httpx_mock.add_response(url=base, json={"job_id": "j1"})
    httpx_mock.add_response(
        url=f"{base}/upload-files",
        json={"upload_urls": {"a.wav": {"file_url": "https://blob.example/a.wav"}}},
    )
    httpx_mock.add_response(url="https://blob.example/a.wav", method="PUT")
    httpx_mock.add_response(url=f"{base}/j1/start", json={"job_state": "Running"})
    httpx_mock.add_response(
        url=f"{base}/j1/status",
        json={"job_state": "Completed", "result": {"transcript": "hi", "words": words}},
    )
    out = await call_tool(
        make_server(stt),
        "sarvam_tools_stt_batch_submit",
        audio_base64=B64,
        filename="a.wav",
        timestamp_granularity="word",
    )
    create = json.loads(httpx_mock.get_requests()[0].content)
    assert create["job_parameters"]["timestamp_granularity"] == "word"
    assert out["words"] == words


# ---- TTS WebSocket: completion event, error frames, settings ---------------


class _FakeWs:
    def __init__(self, frames: list[str]) -> None:
        self.frames = list(frames)
        self.sent: list[dict] = []

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    async def recv(self) -> str:
        return self.frames.pop(0)


def _patch_ws(monkeypatch, frames: list[str]) -> dict:
    from contextlib import asynccontextmanager

    from sarvam_mcp.http import SarvamClient

    seen: dict = {}

    @asynccontextmanager
    async def fake_stream_ws(self, url, *, scope=None):
        seen["url"] = url
        seen["ws"] = _FakeWs(frames)
        yield seen["ws"]

    monkeypatch.setattr(SarvamClient, "stream_ws", fake_stream_ws)
    return seen


def _audio_frame(raw: bytes) -> str:
    return json.dumps({"type": "audio", "data": {"audio": base64.b64encode(raw).decode()}})


async def test_tts_stream_requests_completion_event_and_sends_settings(make_server, monkeypatch):
    from sarvam_mcp.tools import tts

    final = json.dumps({"type": "event", "data": {"event_type": "final"}})
    seen = _patch_ws(monkeypatch, [_audio_frame(b"abc"), _audio_frame(b"def"), final])
    out = await call_tool(
        make_server(tts),
        "sarvam_tools_tts_stream",
        text="नमस्ते",
        target_language_code="hi-IN",
        speech_sample_rate=24000,
        temperature=0.3,
        dict_id="p_1234abcd",
    )
    assert "send_completion_event=true" in seen["url"]
    config = seen["ws"].sent[0]["data"]
    assert config["speech_sample_rate"] == 24000 and config["temperature"] == 0.3
    assert config["dict_id"] == "p_1234abcd" and config["enable_preprocessing"] is False
    assert out["size_bytes"] == 6


async def test_tts_stream_raises_server_error_frame_without_rest_fallback(
    make_server, monkeypatch, httpx_mock
):
    from sarvam_mcp.tools import tts

    error = json.dumps({"type": "error", "data": {"code": 422, "message": "Invalid speaker"}})
    _patch_ws(monkeypatch, [error])
    with pytest.raises(ToolError, match="422: Invalid speaker"):
        await call_tool(
            make_server(tts), "sarvam_tools_tts_stream", text="hi", target_language_code="hi-IN"
        )
    assert httpx_mock.get_requests() == []


async def test_tts_rejects_text_over_2500_chars(make_server):
    from sarvam_mcp.tools import tts

    with pytest.raises(ToolError):
        await call_tool(
            make_server(tts), "sarvam_tools_tts_speak", text="a" * 2501, target_language_code="hi-IN"
        )


# ---- Chat V2 / Responses: per-model 400s from the model pages ---------------

MSG = [{"role": "user", "content": "hi"}]


@pytest.mark.parametrize(
    ("args", "match"),
    [
        ({"model": "kimi-k3.1-pro", "seed": 7}, "seed is not supported"),
        ({"model": "kimi-k3.1-pro", "top_k": 20}, "top_k is not supported"),
        ({"model": "kimi-k3.1-pro", "extra_body": {"min_p": 0.1}}, "min_p is not supported"),
        ({"model": "glm5.3", "top_k": 20}, "top_k is not supported"),
        (
            {"model": "qwen38-27b", "messages": [{"role": "developer", "content": "be brief"}, *MSG]},
            "'developer' role",
        ),
    ],
)
async def test_chat_v2_rejects_documented_400s(make_server, args, match):
    from sarvam_mcp.tools import chat_v2

    with pytest.raises(ToolError, match=match):
        await call_tool(
            make_server(chat_v2), "sarvam_tools_chat_v2_complete", **{"messages": MSG, **args}
        )


@pytest.mark.parametrize(
    "model", ["kimi-k3.1-pro", "qwen38-27b", "deepseekv4.1-flash-1017", "glm5.3"]
)
async def test_responses_rejects_top_k(make_server, model):
    from sarvam_mcp.tools import responses

    with pytest.raises(ToolError, match="top_k is not supported"):
        await call_tool(
            make_server(responses), "sarvam_tools_responses_create", input="hi", model=model, top_k=5
        )


async def test_responses_allows_top_k_on_interactive_deepseek(make_server, httpx_mock):
    from sarvam_mcp.tools import responses

    httpx_mock.add_response(
        url="https://api.sarvam.ai/v2/responses",
        json={"output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]},
    )
    await call_tool(
        make_server(responses),
        "sarvam_tools_responses_create",
        input="hi",
        model="deepseekv4.1-flash-1017-interactive",
        top_k=5,
    )
    assert json.loads(httpx_mock.get_requests()[0].content)["top_k"] == 5


async def test_llm_complete_v2_route_applies_same_rules(make_server):
    from sarvam_mcp.tools import llm

    with pytest.raises(ToolError, match="seed is not supported"):
        await call_tool(
            make_server(llm), "sarvam_tools_llm_complete", messages=MSG, model="kimi-k3.1-pro", seed=1
        )


# ---- Builder snippets for the newer APIs ------------------------------------


@pytest.mark.parametrize("api", ["chat_v2", "responses", "decisions", "embeddings"])
@pytest.mark.parametrize("language", ["python", "python-sdk", "curl"])
async def test_snippets_exist_for_newer_apis(api, language):
    from fastmcp import Client

    from sarvam_mcp.server import build_server

    async with Client(build_server()) as c:
        out = (await c.call_tool("sarvam_code_snippet", {"api": api, "language": language})).data
    assert out["found"], (api, language)


def test_chat_snippets_do_not_cap_max_tokens_below_reasoning_needs():
    from sarvam_mcp.code._snippets import SNIPPETS

    for (api, lang), code in SNIPPETS.items():
        if api == "llm":
            assert '"max_tokens":' not in code and "max_tokens: " not in code, lang


# ---- sarvam_code_integration -------------------------------------------------


async def _integration(name=None):
    from fastmcp import Client

    from sarvam_mcp.server import build_server

    args = {} if name is None else {"name": name}
    async with Client(build_server()) as c:
        return (await c.call_tool("sarvam_code_integration", args)).data


async def test_integration_tool_lists_everything():
    out = await _integration()
    assert {"livekit", "pipecat", "langchain"} <= set(out["integrations"])
    assert {"elevenlabs", "deepgram", "gemini"} <= set(out["migrations"])


async def test_integration_tool_returns_install_and_pitfalls():
    out = await _integration("LiveKit")
    assert out["found"] and "livekit-agents[sarvam]" in out["install"]
    assert any("beta_access_required" in p for p in out["pitfalls"])


async def test_integration_tool_migration_and_self_hosted():
    eleven = await _integration("from-elevenlabs")
    assert eleven["type"] == "migration" and eleven["param_map"]["voice_id"].startswith("speaker")
    assert any("403" in n for n in eleven["shared_notes"])
    hosted = await _integration("sagemaker")
    assert hosted["type"] == "self-hosted" and any("424" in d for d in hosted["contract_differences"])
    assert (await _integration("nope"))["found"] is False


# ---- localize: partial output instead of losing work ------------------------


async def test_localize_writes_partial_output_when_the_api_fails(make_server, httpx_mock, tmp_path):
    from sarvam_mcp.workflows import localize

    src = tmp_path / "messages.en.json"
    src.write_text(json.dumps({"a": "one", "b": "two", "c": "three"}))
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate", json={"translated_text": "एक"}
    )
    httpx_mock.add_response(  # not retried: needs a top-up
        url="https://api.sarvam.ai/translate", status_code=429,
        json={"error": {"message": "Seat budget used", "code": "seat_budget_exhausted_error"}},
    )
    out = await call_tool(
        make_server(localize), "sarvam_tools_localize",
        source_path=str(src), target_language_code="hi-IN",
    )
    written = json.loads((tmp_path / "messages.hi-IN.json").read_text())
    assert written == {"a": "एक", "b": "two", "c": "three"}
    assert out["complete"] is False and out["strings_translated"] == 1
    assert out["strings_remaining"] == 2 and "seat_budget" in out["error"]


async def test_localize_pacer_spaces_calls(monkeypatch):
    from sarvam_mcp.workflows import localize

    delays: list[float] = []

    async def fake_sleep(d):
        delays.append(d)

    monkeypatch.setattr(localize.asyncio, "sleep", fake_sleep)
    pacer = localize._Pacer(60)
    await pacer.wait()
    await pacer.wait()
    assert len(delays) == 1 and 0.9 < delays[0] <= 1.0
