from __future__ import annotations

import json

from fastmcp import Client

from sarvam_mcp.tools import llm


async def test_llm_complete_stream_reassembles_sse(make_server, httpx_mock):
    sse_body = (
        'data: {"id":"1","model":"sarvam-105b","choices":[{"index":0,'
        '"delta":{"role":"assistant","content":"Hello "},"finish_reason":null}]}\n\n'
        'data: {"id":"1","model":"sarvam-105b","choices":[{"index":0,'
        '"delta":{"content":"world!"},"finish_reason":null}]}\n\n'
        'data: {"id":"1","model":"sarvam-105b","choices":[{"index":0,'
        '"delta":{},"finish_reason":"stop"}],"usage":{"total_tokens":5}}\n\n'
        "data: [DONE]\n\n"
    )
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/v1/chat/completions",
        content=sse_body.encode("utf-8"),
        headers={"content-type": "text/event-stream"},
    )

    server = make_server(llm)
    async with Client(server) as client:
        res = await client.call_tool(
            "sarvam_tools_llm_complete",
            {"messages": [{"role": "user", "content": "hi"}], "stream": True},
        )
    data = json.loads(res.content[0].text)
    assert data["content"] == "Hello world!"
    assert data["finish_reason"] == "stop"
    assert data["usage"] == {"total_tokens": 5}
