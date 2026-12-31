"""Translation responses must contain text even when HTTP reports success."""

import json
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.http import SarvamClient
from sarvam_mcp.http.contracts import post_translation
from sarvam_mcp.http.errors import SarvamContractError
from sarvam_mcp.tools import translate
from sarvam_mcp.workflows import localize
from tests.tools.conftest import call_tool

URL = "https://api.sarvam.ai/translate"


async def run_translation(make_server):
    return await call_tool(
        make_server(translate),
        "sarvam_tools_translate",
        input="Hello",
        source_language_code="en-IN",
        target_language_code="hi-IN",
    )


@pytest.mark.parametrize(
    "response",
    [
        {"json": {}},
        {"json": {"translation": "private text"}},
        {"json": {"translated_text": None}},
        {"json": {"translated_text": 123}},
        {"json": {"translated_text": ["private text"]}},
        {"json": {"translated_text": "private text", "source_language_code": 1}},
        {"content": b"private text", "headers": {"content-type": "text/plain"}},
    ],
)
async def test_invalid_translation_response(make_server, httpx_mock, response):
    httpx_mock.add_response(url=URL, **response)
    with pytest.raises(ToolError, match="/translate: invalid") as err:
        await run_translation(make_server)
    assert "private text" not in str(err.value)


async def test_contract_error_retains_request_id(httpx_mock):
    httpx_mock.add_response(url=URL, json={}, headers={"x-request-id": "req_123"})
    client = SarvamClient("https://api.sarvam.ai")
    try:
        with pytest.raises(SarvamContractError, match="translated_text") as err:
            await post_translation(client, {"input": "Hello"}, None)
        assert err.value.request_id == "req_123"
        assert err.value.status_code == 200
    finally:
        await client.aclose()


@pytest.mark.parametrize("text", ["नमस्ते", ""])
async def test_translation_allows_extra_fields(make_server, httpx_mock, text):
    httpx_mock.add_response(url=URL, json={"translated_text": text, "extra": 1})
    result = await run_translation(make_server)
    assert result["translated_text"] == text
    assert result["source_language_code"] is None


@pytest.mark.parametrize(
    "bad_response",
    [
        {"json": {"renamed": "private text"}},
        {"content": b'{"translated_text":', "headers": {"content-type": "application/json"}},
    ],
)
async def test_localize_preserves_unfinished_strings(make_server, httpx_mock, tmp_path, bad_response):
    src = tmp_path / "messages.en.json"
    src.write_text(json.dumps(["Hello", "World", "Next"]))
    httpx_mock.add_response(url=URL, json={"translated_text": "नमस्ते"})
    httpx_mock.add_response(url=URL, **bad_response)
    result = await call_tool(
        make_server(localize),
        "sarvam_tools_localize",
        source_path=str(src),
        target_language_code="hi-IN",
    )
    assert result["complete"] is False
    assert result["strings_translated"] == 1
    assert result["strings_remaining"] == 2
    assert "/translate" in result["error"]
    assert "/translate" in result["next_steps"]
    assert json.loads(Path(result["output_path"]).read_text()) == ["नमस्ते", "World", "Next"]
