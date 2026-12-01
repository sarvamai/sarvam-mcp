"""Builder tools cover the APIs added in the 2026-10/11 docs sync:
Chat V2, Responses, Embeddings, Dictate and Instant Voice Cloning."""

from __future__ import annotations

import json

import pytest

from sarvam_mcp.code._snippets import SNIPPETS
from sarvam_mcp.code.snippets import _recommend, _validate

NEW_APIS = ("chat_v2", "responses", "embeddings", "dictate", "voice_clone")
ENDPOINTS = {
    "chat_v2": "/v2/chat/completions",
    "responses": "/v2/responses",
    "embeddings": "/v2/embeddings",
    "dictate": "/v2/dictate",
    "voice_clone": "/voices/clone",
}


def _errors(issues, field=None):
    return [i for i in issues if i["severity"] == "error" and (field is None or i["field"] == field)]


def _warnings(issues, field=None):
    return [i for i in issues if i["severity"] == "warning" and (field is None or i["field"] == field)]


# ---- snippets ---------------------------------------------------------------


@pytest.mark.parametrize("api", NEW_APIS)
@pytest.mark.parametrize("language", ["python", "javascript", "typescript", "curl"])
def test_new_api_snippets_exist_and_hit_the_right_endpoint(api, language):
    code = SNIPPETS[(api, language)]
    assert ENDPOINTS[api] in code
    assert "SARVAM_API_KEY" in code


@pytest.mark.parametrize("api", NEW_APIS)
def test_new_api_python_snippets_compile(api):
    compile(SNIPPETS[(api, "python")], f"<{api}>", "exec")


def test_llm_snippet_no_longer_claims_a_single_chat_model():
    for language in ("python", "javascript", "curl"):
        assert "sole current chat model" not in SNIPPETS[("llm", language)]


# ---- recommend ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("task", "endpoint", "snippet_api"),
    [
        ("dictation app that turns Hindi voice notes into clean text", "/v2/dictate", "dictate"),
        ("clone my own voice for a Tamil audiobook", "/voices/create + /voices/clone", "voice_clone"),
        ("semantic search over support tickets", "/v2/embeddings", "embeddings"),
        ("build a RAG chatbot over our PDFs", "/v2/embeddings", "embeddings"),
        ("chat with gemma about uploaded images", "/v2/chat/completions", "chat_v2"),
        ("use an open-weight model like deepseek", "/v2/chat/completions", "chat_v2"),
        ("migrate our code to the Responses API", "/v2/responses", "responses"),
    ],
)
def test_recommend_routes_new_apis(task, endpoint, snippet_api):
    result = _recommend(task)
    assert result["matched"]
    assert result["endpoint"] == endpoint
    assert f"api='{snippet_api}'" in result["snippet_hint"]


def test_recommend_existing_routes_unchanged():
    assert _recommend("transcribe Tamil customer-support calls")["endpoint"] == "/speech-to-text"
    assert _recommend("synthesize Hindi speech for our IVR")["endpoint"] == "/text-to-speech"
    assert _recommend("build a voice agent for bookings")["recommended_model"] == "sarvam-105b-conversations"


def test_recommend_parse_and_split_notes_are_current():
    assert "20 pages" in _recommend("OCR scanned Hindi PDFs")["note"]
    assert "no `method`" in _recommend("split a scanned bundle of documents")["note"]


# ---- validate: /v1 -------------------------------------------------------------


def test_v1_rejects_n_above_one():
    issues = _validate("/v1/chat/completions", {"model": "sarvam-105b", "messages": [{}], "n": 2})
    assert _errors(issues, "n")


def test_v1_points_open_weight_models_to_v2():
    issues = _validate("/v1/chat/completions", {"model": "gemma4", "messages": [{}]})
    assert "/v2/chat/completions" in _errors(issues, "model")[0]["fix"]


def test_text_analytics_flagged_as_retired():
    questions = [{"id": "1", "text": "?", "type": "boolean"}]
    issues = _validate("/text-analytics", {"text": "x", "questions": questions})
    assert _errors(issues, "endpoint")


# ---- validate: /v2/chat/completions -------------------------------------------


def test_v2_chat_clean_request():
    body = {"model": "gemma4", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 512}
    assert _validate("/v2/chat/completions", body) == []


def test_v2_chat_unknown_model():
    issues = _validate("/v2/chat/completions", {"model": "gpt-4o", "messages": [{}], "max_tokens": 1})
    assert _errors(issues, "model")


def test_v2_chat_provisioned_model_warns():
    body = {"model": "kimi-k3.1-pro", "messages": [{}], "max_tokens": 1}
    issues = _validate("/v2/chat/completions", body)
    assert not _errors(issues)
    assert _warnings(issues, "model")


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        ({"model": "glm5.3", "reasoning_effort": "none"}, "reasoning_effort"),
        ({"model": "gemma4", "stop": ["a", "b", "c", "d", "e"]}, "stop"),
        ({"model": "glm5.3", "logprobs": True}, "logprobs"),
        ({"model": "glm5.3", "top_k": 5}, "top_k"),
        ({"model": "gemma4", "top_k": 0}, "top_k"),
        ({"model": "gemma4", "n": 3}, "n"),
        ({"model": "gemma4", "stream_options": {"include_usage": True}}, "stream_options"),
        ({"model": "gemma4", "reasoning_effort": "extreme"}, "reasoning_effort"),
    ],
)
def test_v2_chat_per_model_rules(extra, field):
    body = {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 512, **extra}
    assert _errors(_validate("/v2/chat/completions", body), field)


def test_v2_chat_none_effort_ok_on_deepseek():
    body = {
        "model": "deepseekv4.1-flash-1017", "messages": [{}], "max_tokens": 512, "reasoning_effort": "none",
    }
    assert not _errors(_validate("/v2/chat/completions", body))


# ---- validate: /v2/responses ------------------------------------------------


def test_responses_clean_request():
    body = {"model": "gemma4", "input": "hi", "max_output_tokens": 256}
    assert _validate("/v2/responses", body) == []


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        ({"store": True}, "store"),
        ({"previous_response_id": "resp_1"}, "previous_response_id"),
        ({"background": True}, "background"),
        ({"n": 1}, "n"),
        ({"stop": ["x"]}, "stop"),
        ({"tools": [{"type": "function", "function": {"name": "f"}}]}, "tools[0]"),
        ({"model": "glm5.3", "reasoning": {"effort": "max"}}, "reasoning.effort"),
    ],
)
def test_responses_rejections(extra, field):
    body = {"model": "gemma4", "input": "hi", "max_output_tokens": 256, **extra}
    assert _errors(_validate("/v2/responses", body), field)


def test_responses_warns_without_max_output_tokens():
    assert _warnings(_validate("/v2/responses", {"model": "gemma4", "input": "hi"}), "max_output_tokens")


# ---- validate: /v2/embeddings -----------------------------------------------


def test_embeddings_clean_request():
    body = {"model": "embeddinggemma-2", "input": ["task: search result | query: upi"]}
    assert _validate("/v2/embeddings", body) == []


def test_embeddings_rejections():
    issues = _validate(
        "/v2/embeddings",
        {"model": "text-embedding-3-small", "input": [], "dimensions": 256, "encoding_format": "int8"},
    )
    assert {i["field"] for i in _errors(issues)} == {"model", "input", "dimensions", "encoding_format"}


def test_embeddings_warns_without_task_prefix():
    issues = _validate("/v2/embeddings", {"model": "embeddinggemma-2", "input": "how do I pay"})
    assert _warnings(issues, "input")


# ---- validate: /v2/dictate --------------------------------------------------


def test_dictate_clean_request():
    body = {
        "file": "note.wav", "language_code": "auto", "mode": "transcribe",
        "style": json.dumps({"preset": "clean"}),
    }
    assert _validate("/v2/dictate", body) == []


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        ({"mode": "summarize"}, "mode"),
        ({"language_code": "od-IN"}, "language_code"),
        ({"context": ""}, "context"),
        ({"vocabulary": "not json"}, "vocabulary"),
        ({"style": json.dumps({"prefix": "Dear sir"})}, "style"),
    ],
)
def test_dictate_rejections(extra, field):
    assert _errors(_validate("/v2/dictate", {"file": "x", **extra}), field)


def test_dictate_warns_when_json_part_sent_as_object():
    issues = _validate("/v2/dictate", {"file": "x", "style": {"preset": "clean"}})
    assert _warnings(issues, "style")
    assert not _errors(issues)
