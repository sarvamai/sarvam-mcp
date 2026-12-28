"""Regression tests for the translation-language subset of issue #170."""

import json

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.code.snippets import _validate
from sarvam_mcp.tools import translate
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
