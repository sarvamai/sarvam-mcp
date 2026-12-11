"""Round 5 docs sync (docs.sarvam.ai + live API, 2026-12-03)."""

from __future__ import annotations

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.code import _data
from sarvam_mcp.tools import _chat_models, dubbing, translate
from tests.tools.conftest import call_tool


def test_qwen_is_serverless():
    assert "qwen38-27b" in _chat_models.SERVERLESS_MODELS
    assert not _chat_models.is_provisioned("qwen38-27b")
    assert _data.PRICING["qwen38-27b"]["access"] == "serverless"


def test_transliterate_covers_only_eleven_languages():
    codes = {lang["code"] for lang in _data.LANGUAGES_BY_API["transliterate"]}
    assert len(codes) == 11 and "ur-IN" not in codes and "od-IN" in codes


async def test_translate_auto_source_rejected_off_mayura(make_server, httpx_mock):
    with pytest.raises(ToolError, match="mayura:v1"):
        await call_tool(
            make_server(translate),
            "sarvam_tools_translate",
            input="hello",
            source_language_code="auto",
            target_language_code="hi-IN",
            model="sarvam-translate:v1",
        )
    assert not httpx_mock.get_requests()


@pytest.mark.parametrize(
    ("kw", "match"),
    [
        ({"export_options": ["mp3"]}, ""),
        ({"num_speakers": 0}, "num_speakers"),
        ({"num_speakers": 11}, ""),
    ],
)
async def test_dubbing_rejects_values_the_api_400s(make_server, httpx_mock, tmp_path, kw, match):
    media = tmp_path / "v.mp4"
    media.write_bytes(b"x")
    with pytest.raises(ToolError, match=match):
        await call_tool(
            make_server(dubbing),
            "sarvam_tools_dubbing_submit",
            media_path=str(media),
            src_lang="en-IN",
            target_langs=["hi-IN"],
            **kw,
        )
    assert not httpx_mock.get_requests()


async def test_realtime_stt_sends_odia_as_or_in(make_server, monkeypatch, tmp_path):
    """Realtime WS rejects od-IN (4000 Unsupported language_code); the tool must send or-IN."""
    import wave

    from sarvam_mcp.tools import stt

    clip = tmp_path / "a.wav"
    with wave.open(str(clip), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\0\0" * 1600)

    seen: dict = {}

    def fake_ws_url(base_url, path, params):
        seen.update(params)
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(stt, "_ws_url", fake_ws_url)
    with pytest.raises(ToolError, match="stop before connecting"):
        await call_tool(
            make_server(stt), "sarvam_tools_stt_realtime", audio_path=str(clip), language_code="od-IN"
        )
    assert seen["language_code"] == "or-IN"


async def test_realtime_stt_sends_word_timestamp_granularity(make_server, monkeypatch, tmp_path):
    """Word timestamps on the realtime WS ride the `timestamp_granularity` query param."""
    import wave

    from sarvam_mcp.tools import stt

    clip = tmp_path / "a.wav"
    with wave.open(str(clip), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\0\0" * 1600)

    seen: dict = {}

    def fake_ws_url(base_url, path, params):
        seen.update(params)
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(stt, "_ws_url", fake_ws_url)
    with pytest.raises(ToolError, match="stop before connecting"):
        await call_tool(
            make_server(stt),
            "sarvam_tools_stt_realtime",
            audio_path=str(clip),
            timestamp_granularity="word",
        )
    assert seen["timestamp_granularity"] == "word"


async def test_realtime_stt_rejects_word_timestamps_on_legacy_model(
    make_server, monkeypatch, tmp_path
):
    """`word` timestamps are saaras:v4 only, so the legacy model is refused before upload."""
    import wave

    from sarvam_mcp.tools import stt

    clip = tmp_path / "a.wav"
    with wave.open(str(clip), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\0\0" * 1600)

    def fake_ws_url(base_url, path, params):  # pragma: no cover - must not run
        raise AssertionError("connected despite an unsupported model")

    monkeypatch.setattr(stt, "_ws_url", fake_ws_url)
    with pytest.raises((ValueError, ToolError), match="saaras:v4"):
        await call_tool(
            make_server(stt),
            "sarvam_tools_stt_realtime",
            audio_path=str(clip),
            model="saaras:v3-realtime",
            timestamp_granularity="word",
        )
