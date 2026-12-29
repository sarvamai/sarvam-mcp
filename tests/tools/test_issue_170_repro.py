"""Regression tests for the translation-language subset of issue #170."""

import json

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.code.snippets import _validate
from sarvam_mcp.tools import translate
from sarvam_mcp.workflows import dub, localize
from tests.tools.conftest import call_tool

CASES = [
    pytest.param("mayura:v1", "en-IN", "hi-IN", True, id="mayura-hindi"),
    pytest.param("mayura:v1", "en-IN", "ur-IN", False, id="mayura-urdu-target"),
    pytest.param("mayura:v1", "ur-IN", "en-IN", False, id="mayura-urdu-source"),
    pytest.param("sarvam-translate:v1", "en-IN", "ur-IN", True, id="sarvam-urdu"),
    pytest.param("mayura:v1", "en-IN", "auto", False, id="auto-target"),
    pytest.param("sarvam-translate:v1", "en-IN", "unknown", False, id="unknown-target"),
    pytest.param("mayura:v1", "auto", "hi-IN", True, id="mayura-auto-source"),
    pytest.param("sarvam-translate:v1", "auto", "hi-IN", False, id="sarvam-auto-source"),
]


@pytest.mark.parametrize(("model", "source", "target", "valid"), CASES)
def test_builder_translation_languages(model, source, target, valid):
    body = dict(input="hello", model=model, source_language_code=source, target_language_code=target)
    errors = [item for item in _validate("/translate", body) if item["severity"] == "error"]
    assert bool(errors) == (not valid), f"expected valid={valid}, got errors={errors} for {body}"
    if not valid:
        expected_field = "source_language_code" if source in ("ur-IN", "auto") else "target_language_code"
        assert [item["field"] for item in errors] == [expected_field]


@pytest.mark.parametrize(("model", "source", "target", "valid"), CASES)
async def test_runtime_translation_languages(make_server, httpx_mock, model, source, target, valid):
    # A mock 400 represents rejection by the upstream API. We verify whether
    # the invalid request was sent at all, rather than relying on its error text.
    response = dict(translated_text="mock translation", source_language_code="en-IN")
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate",
        method="POST",
        status_code=200 if valid else 400,
        json=response if valid else {"error": {"message": "unsupported language"}},
        is_optional=not valid,
    )
    rejected = False
    try:
        await call_tool(
            make_server(translate),
            "sarvam_tools_translate",
            input="hello",
            model=model,
            source_language_code=source,
            target_language_code=target,
        )
    except ToolError:
        rejected = True
        if valid:
            raise
    requests = httpx_mock.get_requests()
    if valid:
        assert len(requests) == 1
        body = json.loads(requests[0].content)
        assert body["target_language_code"] == target
        assert body["source_language_code"] == source
        assert body["model"] == model
    else:
        assert not requests, f"invalid request forwarded: {json.loads(requests[0].content)}"
        assert rejected, "invalid request was not rejected"


async def test_runtime_unknown_source_alias_preserved(make_server, httpx_mock):
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate",
        method="POST",
        json={"translated_text": "mock translation", "source_language_code": "en-IN"},
    )
    await call_tool(
        make_server(translate),
        "sarvam_tools_translate",
        input="hello",
        source_language_code="unknown",
        target_language_code="hi-IN",
    )
    request = httpx_mock.get_request()
    assert json.loads(request.content)["source_language_code"] == "auto"


def test_builder_unknown_source_is_not_a_valid_wire_code():
    issues = _validate(
        "/translate", {"input": "hello", "source_language_code": "unknown", "target_language_code": "hi-IN"}
    )
    assert [item["field"] for item in issues if item["severity"] == "error"] == ["source_language_code"]


def test_builder_defaults_to_mayura():
    issues = _validate(
        "/translate", {"input": "hello", "source_language_code": "en-IN", "target_language_code": "ur-IN"}
    )
    assert [item["field"] for item in issues if item["severity"] == "error"] == ["target_language_code"]


@pytest.mark.parametrize(
    ("model", "source", "target", "valid"),
    [
        *CASES,
        pytest.param("mayura:v1", "unknown", "hi-IN", True, id="mayura-unknown-source"),
        pytest.param("sarvam-translate:v1", "unknown", "hi-IN", False, id="sarvam-unknown-source"),
    ],
)
async def test_localize_translation_languages(
    make_server, httpx_mock, tmp_path, model, source, target, valid
):
    src = tmp_path / "messages.json"
    src.write_text(json.dumps({"hello": "Hello"}), encoding="utf-8")
    output = tmp_path / "localized.json"
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate",
        method="POST",
        json={"translated_text": "mock translation"},
        is_optional=not valid,
    )

    server = make_server(localize)
    args = dict(
        source_path=str(src),
        output_path=str(output),
        source_language_code=source,
        target_language_code=target,
        model=model,
    )
    if not valid:
        with pytest.raises(ToolError, match="source_language_code|target_language_code"):
            await call_tool(server, "sarvam_tools_localize", **args)
        assert not httpx_mock.get_requests()
        assert not output.exists()
    else:
        result = await call_tool(server, "sarvam_tools_localize", **args)
        assert result["strings_translated"] == 1
        assert json.loads(output.read_text(encoding="utf-8")) == {"hello": "mock translation"}
        request = httpx_mock.get_request()
        body = json.loads(request.content)
        assert body["source_language_code"] == ("auto" if source == "unknown" else source)
        assert body["target_language_code"] == target
        assert body["model"] == model


@pytest.mark.parametrize(("model", "valid"), [("mayura:v1", False), ("sarvam-translate:v1", True)])
async def test_dub_translation_languages(make_server, httpx_mock, tmp_path, model, valid):
    audio = tmp_path / "source.wav"
    audio.write_bytes(b"mock audio")
    httpx_mock.add_response(
        url="https://api.sarvam.ai/speech-to-text",
        method="POST",
        json={"transcript": "hello", "language_code": "ur-IN"},
    )
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate",
        method="POST",
        json={"translated_text": "mock translation"},
        is_optional=not valid,
    )
    httpx_mock.add_response(
        url="https://api.sarvam.ai/text-to-speech",
        method="POST",
        json={"audios": ["YQ=="]},
        is_optional=not valid,
    )

    server = make_server(dub)
    args = dict(audio_path=str(audio), target_language_code="hi-IN", translate_model=model)
    if not valid:
        with pytest.raises(ToolError, match="source_language_code"):
            await call_tool(server, "sarvam_tools_dub", **args)
        assert [request.url.path for request in httpx_mock.get_requests()] == ["/speech-to-text"]
    else:
        result = await call_tool(server, "sarvam_tools_dub", **args)
        assert result["translated_transcript"] == "mock translation"
        requests = httpx_mock.get_requests()
        assert [request.url.path for request in requests] == [
            "/speech-to-text",
            "/translate",
            "/text-to-speech",
        ]
        body = json.loads(requests[1].content)
        assert body["source_language_code"] == "ur-IN"
        assert body["target_language_code"] == "hi-IN"
        assert body["model"] == model
