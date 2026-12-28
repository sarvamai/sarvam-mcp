"""The chat step of the recall and voice workflows: reasoning must not eat the answer."""

from __future__ import annotations

import base64
import io
import json
import wave

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.workflows import recall, voice
from sarvam_mcp.workflows._helpers import split_for_tts
from tests.tools.conftest import call_tool

URL = "https://api.sarvam.ai/v2/chat/completions"


async def _ask(make_server, tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("The offsite is in Goa.")
    return await call_tool(make_server(recall), "sarvam_tools_recall", question="Where?", paths=[str(notes)])


async def test_recall_leaves_room_for_reasoning(make_server, httpx_mock, tmp_path):
    httpx_mock.add_response(
        url=URL, json={"choices": [{"message": {"content": "Goa"}, "finish_reason": "stop"}]}
    )
    out = await _ask(make_server, tmp_path)
    assert out["answer"] == "Goa" and out["answer_truncated"] is False
    assert json.loads(httpx_mock.get_requests()[0].content)["max_tokens"] >= 4096


async def test_recall_says_when_the_answer_was_cut_off(make_server, httpx_mock, tmp_path):
    httpx_mock.add_response(
        url=URL, json={"choices": [{"message": {"content": "The offsite is"}, "finish_reason": "length"}]}
    )
    out = await _ask(make_server, tmp_path)
    assert out["answer"] == "The offsite is" and out["answer_truncated"] is True


async def test_recall_raises_when_reasoning_used_the_whole_budget(make_server, httpx_mock, tmp_path):
    httpx_mock.add_response(
        url=URL, json={"choices": [{"message": {"content": None}, "finish_reason": "length"}]}
    )
    with pytest.raises(ToolError, match="empty answer"):
        await _ask(make_server, tmp_path)


async def test_voice_replies_with_reasoning_off(make_server, httpx_mock, tmp_path):
    httpx_mock.add_response(url="https://api.sarvam.ai/speech-to-text", json={"transcript": "hi"})
    httpx_mock.add_response(
        url=URL, json={"choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}]}
    )
    httpx_mock.add_response(url="https://api.sarvam.ai/text-to-speech", json={"audios": ["UklGRg=="]})
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    out = await call_tool(
        make_server(voice), "sarvam_tools_voice", audio_path=str(audio), llm_model="sarvam-105b"
    )
    (chat,) = [r for r in httpx_mock.get_requests() if str(r.url) == URL]
    assert out["reply_text"] == "hello"
    body = json.loads(chat.content)
    assert body["reasoning_effort"] == "none" and body["max_tokens"] >= 1500
    assert out["reply_truncated"] is False


def _wav(frames: int) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x01\x00" * frames)
    return base64.b64encode(buf.getvalue()).decode()


async def test_voice_speaks_a_reply_longer_than_one_tts_request(make_server, httpx_mock, tmp_path):
    reply = "यह एक लंबा जवाब है। " * 180
    httpx_mock.add_response(url="https://api.sarvam.ai/speech-to-text", json={"transcript": "hi"})
    httpx_mock.add_response(
        url=URL, json={"choices": [{"message": {"content": reply}, "finish_reason": "length"}]}
    )
    for frames in (100, 50):
        httpx_mock.add_response(url="https://api.sarvam.ai/text-to-speech", json={"audios": [_wav(frames)]})
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    out = await call_tool(make_server(voice), "sarvam_tools_voice", audio_path=str(audio))
    sent = [
        json.loads(r.content)["text"] for r in httpx_mock.get_requests() if "text-to-speech" in str(r.url)
    ]
    assert len(sent) == 2 and all(len(s) <= 2500 and s.endswith("।") for s in sent)
    assert " ".join(sent) == reply.strip()
    assert out["reply_truncated"] is True
    with wave.open(out["audio_file_path"]) as w:
        assert w.getnframes() == 150


@pytest.mark.parametrize(
    ("text", "limit", "pieces"),
    [
        ("Short.", 10, ["Short."]),
        ("One. Two three.", 10, ["One.", "Two three."]),
        ("Pi is 3.14 ok", 9, ["Pi is", "3.14 ok"]),
        ("abcdefgh", 3, ["abc", "def", "gh"]),
        ("abcd. efgh", 5, ["abcd.", "efgh"]),
        ("abcd. ...", 5, ["abcd."]),
        ("...", 5, ["..."]),
    ],
)
def test_split_for_tts(text, limit, pieces):
    assert split_for_tts(text, limit) == pieces
