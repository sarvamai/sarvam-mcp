"""sarvam_tools_llm_complete with stream=True (issue #136).

The chunk shapes below are trimmed copies of real api.sarvam.ai streams (2026-12-01):
/v1 sends explicit nulls and can put two tool_call fragments in one chunk; /v2 omits
unset keys. Both send `usage` in the stream without stream_options.
"""

from __future__ import annotations

import json

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.http.errors import SarvamAPIError
from sarvam_mcp.tools import llm
from sarvam_mcp.tools.llm import assemble_sse_chat
from tests.tools.conftest import call_tool

V1_URL = "https://api.sarvam.ai/v1/chat/completions"
V2_URL = "https://api.sarvam.ai/v2/chat/completions"
MSG = [{"role": "user", "content": "hi"}]
SSE = {"content-type": "text/event-stream; charset=utf-8"}


def _sse(*chunks: dict, done: bool = True) -> bytes:
    lines = [f"data: {json.dumps(c)}\n\n" for c in chunks]
    if done:
        lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


def _v1_delta(**delta) -> dict:
    base = {"content": None, "function_call": None, "refusal": None, "role": None, "tool_calls": None}
    return {"model": "sarvam-105b", "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": {**base, **delta}, "finish_reason": None}]}


def _v1_fragment(arguments: str) -> dict:
    return {"index": 0, "id": None, "type": None, "function": {"name": None, "arguments": arguments}}


V1_TEXT_STREAM = _sse(
    _v1_delta(role="assistant", content=""),
    _v1_delta(reasoning_content="The user wants a greeting."),
    _v1_delta(content="\nHi there"),
    _v1_delta(content=" friend"),
    {"model": "sarvam-105b", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
    {"model": "sarvam-105b", "choices": [], "usage": {"prompt_tokens": 16, "completion_tokens": 274}},
)

V1_TOOL_STREAM = _sse(
    _v1_delta(role="assistant", tool_calls=[
        {"index": 0, "id": "call-1", "type": "function",
         "function": {"name": "get_weather", "arguments": ""}},
        {"index": 0, "id": None, "type": None,
         "function": {"name": None, "arguments": '{"city": "Pune'}},
    ]),
    _v1_delta(tool_calls=[_v1_fragment('"')]),
    _v1_delta(tool_calls=[_v1_fragment("}")]),
    {"model": "sarvam-105b", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
     "usage": {"prompt_tokens": 78, "completion_tokens": 20}},
)

V2_TEXT_STREAM = _sse(
    {"model": "gemma4", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hi there,"}}]},
    {"model": "gemma4", "choices": [{"index": 0, "delta": {"content": " hello!"}}]},
    {"model": "gemma4", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
     "usage": {"prompt_tokens": 19, "completion_tokens": 6}},
)


# ---- assemble_sse_chat --------------------------------------------------------


def test_assemble_joins_content_and_drops_reasoning():
    out = assemble_sse_chat(V1_TEXT_STREAM)
    choice = out["choices"][0]
    assert choice["message"]["content"] == "\nHi there friend"
    assert "reasoning_content" not in choice["message"]
    assert choice["finish_reason"] == "stop"
    assert out["usage"] == {"prompt_tokens": 16, "completion_tokens": 274}
    assert out["model"] == "sarvam-105b"


def test_assemble_merges_tool_call_fragments_by_index():
    out = assemble_sse_chat(V1_TOOL_STREAM)
    message = out["choices"][0]["message"]
    assert message["content"] is None
    assert message["tool_calls"] == [
        {
            "id": "call-1", "type": "function",
            "function": {"name": "get_weather", "arguments": '{"city": "Pune"}'},
        }
    ]
    assert json.loads(message["tool_calls"][0]["function"]["arguments"]) == {"city": "Pune"}


def test_assemble_keeps_parallel_tool_calls_in_index_order():
    raw = _sse(
        {"choices": [{"index": 0, "delta": {"tool_calls": [
            {"index": 1, "id": "b", "type": "function", "function": {"name": "g", "arguments": "{}"}},
            {"index": 0, "id": "a", "type": "function", "function": {"name": "f", "arguments": "{"}},
        ]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": "}"}}]},
                      "finish_reason": "tool_calls"}]},
    )
    calls = assemble_sse_chat(raw)["choices"][0]["message"]["tool_calls"]
    assert [(c["id"], c["function"]["name"], c["function"]["arguments"]) for c in calls] == [
        ("a", "f", "{}"), ("b", "g", "{}"),
    ]


def test_assemble_tolerates_comments_events_and_missing_done():
    raw = (
        b": keep-alive\n\nevent: message\nid: 1\n"
        b'data: {"choices":[{"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\n'
    )
    assert assemble_sse_chat(raw)["choices"][0]["message"]["content"] == "ok"


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
def test_assemble_joins_multi_line_data_events(eol):
    raw = eol.join([
        'data: {"choices":[{"index":0,', 'data: "delta":{"content":"one"}}]}', "",
        'data: {"choices":[{"index":0,"delta":{"content":" two"},"finish_reason":"stop"}]}', "",
        "data: [DONE]", "", "",
    ])
    assert assemble_sse_chat(raw)["choices"][0]["message"]["content"] == "one two"


def test_assemble_keeps_unescaped_unicode_line_separators():
    chunk = {"choices": [{"index": 0, "delta": {"content": "a\u2028b\x85c"}}]}
    raw = f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode()
    assert assemble_sse_chat(raw)["choices"][0]["message"]["content"] == "a\u2028b\x85c"


def test_assemble_raises_on_error_chunk():
    raw = _sse({"error": {"message": "model_overloaded", "request_id": "r-1"}}, done=False)
    with pytest.raises(SarvamAPIError, match="model_overloaded") as exc:
        assemble_sse_chat(raw)
    assert exc.value.request_id == "r-1"


@pytest.mark.parametrize("raw", [b"", b"data: [DONE]\n\n", b"not an event stream"])
def test_assemble_raises_on_empty_stream(raw):
    with pytest.raises(SarvamAPIError, match="without any chunks"):
        assemble_sse_chat(raw)


def test_assemble_raises_on_malformed_chunk():
    with pytest.raises(SarvamAPIError, match="Malformed chunk"):
        assemble_sse_chat(b"data: {not json\n\n")


# ---- the tool ---------------------------------------------------------------


async def _complete(make_server, **kw):
    return await call_tool(make_server(llm), "sarvam_tools_llm_complete", **kw)


async def test_stream_true_on_v1_returns_assembled_result(make_server, httpx_mock):
    httpx_mock.add_response(url=V1_URL, content=V1_TEXT_STREAM, headers=SSE)
    out = await _complete(make_server, messages=MSG, stream=True, max_tokens=400)
    assert json.loads(httpx_mock.get_requests()[0].content)["stream"] is True
    assert out["content"] == "\nHi there friend"
    assert out["finish_reason"] == "stop"
    assert out["usage"]["completion_tokens"] == 274
    assert out["model"] == "sarvam-105b"


async def test_stream_true_on_v1_returns_tool_calls(make_server, httpx_mock):
    httpx_mock.add_response(url=V1_URL, content=V1_TOOL_STREAM, headers=SSE)
    out = await _complete(
        make_server, messages=MSG, stream=True,
        tools=[{"type": "function", "function": {"name": "get_weather", "parameters": {"type": "object"}}}],
    )
    assert out["finish_reason"] == "tool_calls"
    assert out["tool_calls"][0]["function"] == {"name": "get_weather", "arguments": '{"city": "Pune"}'}
    assert out["content"] == ""


async def test_stream_true_on_v2_model(make_server, httpx_mock):
    httpx_mock.add_response(url=V2_URL, content=V2_TEXT_STREAM, headers=SSE)
    out = await _complete(make_server, model="gemma4", messages=MSG, stream=True)
    assert out["content"] == "Hi there, hello!"
    assert out["model"] == "gemma4"


async def test_stream_truncated_by_reasoning_still_warns(make_server, httpx_mock):
    raw = _sse(
        _v1_delta(role="assistant", reasoning_content="thinking " * 50),
        {"model": "sarvam-105b", "choices": [{"index": 0, "delta": {}, "finish_reason": "length"}]},
    )
    httpx_mock.add_response(url=V1_URL, content=raw, headers=SSE)
    out = await _complete(make_server, messages=MSG, stream=True, max_tokens=50)
    assert out["content"] == ""
    assert "reasoning" in out["truncation_warning"]


async def test_stream_error_chunk_surfaces_as_tool_error(make_server, httpx_mock):
    raw = _sse({"error": {"message": "model_overloaded"}}, done=False)
    httpx_mock.add_response(url=V1_URL, content=raw, headers=SSE)
    with pytest.raises(ToolError, match="model_overloaded"):
        await _complete(make_server, messages=MSG, stream=True)


async def test_non_stream_json_path_unchanged(make_server, httpx_mock):
    httpx_mock.add_response(url=V1_URL, json={
        "model": "sarvam-105b",
        "choices": [{"message": {"role": "assistant", "content": "hello"}, "finish_reason": "stop"}],
        "usage": {"total_tokens": 3},
    })
    out = await _complete(make_server, messages=MSG)
    assert json.loads(httpx_mock.get_requests()[0].content)["stream"] is False
    assert out["content"] == "hello"
