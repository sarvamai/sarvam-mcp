"""Recommendation heuristics + request validator."""

from __future__ import annotations

import pytest

from sarvam_mcp.code.snippets import _recommend, _validate

# ---- recommend ------------------------------------------------------------


def test_recommend_picks_saaras_for_audio_to_english():
    result = _recommend("transcribe Hindi voicemails into English text")
    assert result["matched"]
    assert result["recommended_model"] == "saaras:v4"
    assert result["endpoint"] == "/speech-to-text"
    assert result["mode"] == "translate"


def test_recommend_picks_saaras_for_indic_transcription():
    result = _recommend("transcribe Tamil customer-support calls")
    assert result["matched"]
    assert result["recommended_model"] == "saaras:v4"
    assert result["language_code"] == "ta-IN"
    assert result["mode"] == "transcribe"


def test_recommend_picks_bulbul_for_tts():
    result = _recommend("synthesize Hindi speech for our IVR")
    assert result["matched"]
    # docs: bulbul:v4-flash is "the latest model, recommended for new integrations"
    assert result["recommended_model"] == "bulbul:v4-flash"
    assert result["language_code"] == "hi-IN"


def test_recommend_v4_flash_for_malayalam_and_odia():
    # docs: "Malayalam and Odia work with any v4 persona" (live 200, 2026-12-03)
    for lang, code in (("Malayalam", "ml-IN"), ("Odia", "od-IN")):
        result = _recommend(f"read out {lang} news articles as speech")
        assert result["recommended_model"] == "bulbul:v4-flash" and result["language_code"] == code


def test_recommend_voice_agent_returns_full_stack():
    result = _recommend("build a Hindi voice agent for customer support calls")
    assert result["recommended_model"] == "sarvam-105b-conversations"
    assert result["stack"]["stt"]["model"] == "saaras:v4"
    assert result["stack"]["tts"]["model"] == "bulbul:v4-flash"
    assert "voice-agents" in result["managed_alternative"]


def test_recommend_routes_non_mayura_languages_to_sarvam_translate():
    for lang in ("Urdu", "Assamese", "Nepali", "Konkani", "Sanskrit", "Manipuri"):
        result = _recommend(f"translate product descriptions from English to {lang}")
        assert result["recommended_model"] == "sarvam-translate:v1", lang
    assert _recommend("translate chat messages to Tamil")["recommended_model"] == "mayura:v1"


def test_recommend_routes_documents_and_dubbing():
    assert _recommend("translate this PDF contract into Hindi")["endpoint"] == "/translate/document/jobs"
    assert _recommend("dub our training videos into Telugu")["endpoint"] == "/dubbing/jobs"


def test_recommend_embeddings():
    result = _recommend("semantic search over support articles with embeddings")
    assert result["recommended_model"] == "embeddinggemma-2" and result["endpoint"] == "/v2/embeddings"


def test_recommend_picks_sarvam_translate_for_22_langs():
    result = _recommend("translate strings into Sindhi and Maithili and Bodo")
    assert result["matched"]
    assert result["recommended_model"] == "sarvam-translate:v1"


def test_recommend_picks_105b_for_reasoning_signal():
    result = _recommend("build a complex reasoning agent that uses tool use")
    assert result["matched"]
    assert result["recommended_model"] == "sarvam-105b"


def test_recommend_returns_unmatched_for_unrelated():
    result = _recommend("sort my photos by date")
    assert result["matched"] is False


# ---- validate -------------------------------------------------------------


def test_validate_tts_v3_with_v2_speaker_flags_error():
    issues = _validate(
        "/text-to-speech",
        {
            "inputs": ["hi"],
            "target_language_code": "hi-IN",
            "model": "bulbul:v3",
            "speaker": "anushka",  # v2-only speaker
        },
    )
    speaker_errors = [i for i in issues if i["field"] == "speaker"]
    assert speaker_errors and speaker_errors[0]["severity"] == "error"


def test_validate_tts_v3_with_v3_speaker_passes():
    issues = _validate(
        "/text-to-speech",
        {
            "inputs": ["hi"],
            "target_language_code": "hi-IN",
            "model": "bulbul:v3",
            "speaker": "priya",
        },
    )
    assert not [i for i in issues if i["severity"] == "error"]


def test_validate_stt_rejects_invalid_stt_model():
    issues = _validate("/speech-to-text", {"model": "stt-legacy-99"})
    assert [i for i in issues if i["field"] == "model"]
    assert any("saaras:v4" in (i.get("fix", "") + i.get("message", "")) for i in issues)


def test_validate_translate_rejects_unknown_language():
    issues = _validate(
        "/translate",
        {
            "input": "hello",
            "source_language_code": "en-IN",
            "target_language_code": "xx-XX",  # bogus
            "model": "mayura:v1",
        },
    )
    lang_errors = [i for i in issues if i["field"] == "target_language_code"]
    assert lang_errors


def test_validate_text_analytics_requires_typed_questions():
    issues = _validate(
        "/text-analytics",
        {
            "text": "Sarvam is an Indian AI company.",
            "questions": [{"id": "q1", "text": "Where is Sarvam based?"}],  # missing 'type'
        },
    )
    assert any("type" in i["field"] for i in issues)


def test_validate_clean_request_returns_no_errors():
    issues = _validate(
        "/v1/chat/completions",
        {
            "model": "sarvam-105b",
            "messages": [{"role": "user", "content": "hi"}],
            "temperature": 0.5,
        },
    )
    assert not [i for i in issues if i["severity"] == "error"]


_TTS = {"text": "hi", "target_language_code": "en-IN"}


def test_validate_tts_v4_flash_persona_speaker_passes():
    issues = _validate(
        "/text-to-speech",
        {**_TTS, "model": "bulbul:v4-flash", "speaker": "simran_en_customer"},
    )
    assert not [i for i in issues if i["severity"] == "error"]


def test_validate_tts_v3_speaker_on_v4_flash_flags_error():
    issues = _validate(
        "/text-to-speech", {**_TTS, "model": "bulbul:v4-flash", "speaker": "shubh"}
    )
    assert [i for i in issues if i["field"] == "speaker" and i["severity"] == "error"]


def test_validate_tts_v4_speaker_on_v3_flags_error():
    issues = _validate(
        "/text-to-speech", {**_TTS, "model": "bulbul:v3", "speaker": "simran_en_customer"}
    )
    assert [i for i in issues if i["field"] == "speaker" and i["severity"] == "error"]


def test_validate_tts_pitch_loudness_are_allowed_in_range():
    # bulbul:v3 used to reject these outright; both models accept them now.
    for model, speaker in (("bulbul:v3", "shubh"), ("bulbul:v4-flash", "shubh_enhi_ads")):
        issues = _validate(
            "/text-to-speech",
            {**_TTS, "model": model, "speaker": speaker, "pitch": 0.2, "loudness": 1.5, "pace": 1.2},
        )
        assert not [i for i in issues if i["severity"] == "error"], model


def test_validate_tts_out_of_range_pace_pitch_loudness_flagged():
    issues = _validate(
        "/text-to-speech",
        {**_TTS, "model": "bulbul:v3", "speaker": "shubh", "pace": 3.0, "pitch": 0.9, "loudness": 0.0},
    )
    assert {i["field"] for i in issues if i["severity"] == "error"} >= {"pace", "pitch", "loudness"}


def test_validate_tts_text_over_2500_flagged():
    issues = _validate(
        "/text-to-speech", {**_TTS, "text": "a" * 2501, "model": "bulbul:v3", "speaker": "shubh"}
    )
    assert [i for i in issues if i["field"] == "text" and i["severity"] == "error"]


def test_validate_tts_text_at_2500_ok():
    issues = _validate(
        "/text-to-speech", {**_TTS, "text": "a" * 2500, "model": "bulbul:v3", "speaker": "shubh"}
    )
    assert not [i for i in issues if i["severity"] == "error"]


def test_validate_tts_legacy_inputs_item_over_500_flagged():
    body = {"inputs": ["a" * 501], "target_language_code": "en-IN", "model": "bulbul:v3", "speaker": "shubh"}
    assert [i for i in _validate("/text-to-speech", body) if i["field"] == "inputs"]


def test_validate_tts_requires_text_or_inputs():
    issues = _validate("/text-to-speech", {"target_language_code": "en-IN"})
    assert [i for i in issues if i["field"] == "text" and i["severity"] == "error"]


def test_validate_chat_warns_on_small_max_tokens_unless_reasoning_off():
    msgs = [{"role": "user", "content": "hi"}]
    issues = _validate("/v1/chat/completions", {"model": "sarvam-105b", "messages": msgs, "max_tokens": 200})
    assert any(i["field"] == "max_tokens" for i in issues)
    off = {"model": "sarvam-105b", "messages": msgs, "max_tokens": 200, "reasoning_effort": None}
    assert not any(i["field"] == "max_tokens" for i in _validate("/v1/chat/completions", off))


def test_validate_chat_rejects_n_above_one():
    body = {"model": "sarvam-105b", "messages": [{"role": "user", "content": "hi"}], "n": 2}
    issues = _validate("/v1/chat/completions", body)
    assert any(i["field"] == "n" and i["severity"] == "error" for i in issues)


def test_validate_chat_v2_reasoning_is_turned_off_by_none_not_null():
    body = {"model": "sarvam-105b", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 200}
    path = "/v2/chat/completions"
    assert _validate(path, {**body, "reasoning_effort": "none"}) == []
    fields = {i["field"] for i in _validate(path, {**body, "reasoning_effort": None})}
    assert fields == {"reasoning_effort", "max_tokens"}


def test_validate_chat_v2_knows_open_weight_models():
    body = {"model": "gemma4", "messages": [{"role": "user", "content": "hi"}]}
    assert _validate("/v2/chat/completions", body) == []
    assert [i["field"] for i in _validate("/v2/chat/completions", {**body, "model": "x"})] == ["model"]


@pytest.mark.parametrize(
    ("model", "effort", "fields"),
    [
        ("glm5.3", "none", ["reasoning_effort", "max_tokens"]),
        ("glm5.3-flash", "medium", ["reasoning_effort", "max_tokens"]),
        ("gemma4", "none", []),
        ("gemma4", "high", ["max_tokens"]),
        ("sarvam-105b-conversations", "high", []),
    ],
)
def test_validate_chat_v2_effort_rules_per_model(model, effort, fields):
    body = {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 100}
    issues = _validate("/v2/chat/completions", {**body, "model": model, "reasoning_effort": effort})
    assert [i["field"] for i in issues] == fields


def test_validate_chat_v2_does_not_suggest_none_where_it_is_rejected():
    body = {"model": "glm5.3-flash", "messages": [{"role": "user", "content": "hi"}]}
    body["reasoning_effort"] = None
    (issue,) = _validate("/v2/chat/completions", body)
    assert "'none'" not in str(issue)


def test_validate_chat_v2_small_cap_advice_for_glm53_is_enough():
    body = {"model": "glm5.3", "messages": [{"role": "user", "content": "hi"}], "reasoning_effort": "high"}
    (issue,) = _validate("/v2/chat/completions", {**body, "max_tokens": 500})
    assert "16384" in str(issue) and "Omit" not in str(issue)


@pytest.mark.parametrize(
    ("extra", "fields"),
    [
        ({}, ["reasoning_effort", "max_tokens"]),
        ({"reasoning_effort": None, "max_tokens": 16384}, ["reasoning_effort"]),
        ({"reasoning_effort": "max", "max_tokens": 16384}, ["reasoning_effort"]),
        ({"reasoning_effort": "high", "max_tokens": 2048}, ["max_tokens"]),
        ({"reasoning_effort": "high", "max_tokens": 16384}, []),
    ],
)
def test_validate_chat_v2_warns_when_glm53_may_return_nothing(extra, fields):
    body = {"model": "glm5.3", "messages": [{"role": "user", "content": "hi"}], **extra}
    assert [i["field"] for i in _validate("/v2/chat/completions", body)] == fields
