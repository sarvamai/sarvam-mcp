"""``sarvam_code_snippet`` / ``sarvam_code_recommend_model`` /
``sarvam_code_validate_request`` — three builder helpers.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp._annotations import LOCAL_READ_ONLY
from sarvam_mcp.code import _data
from sarvam_mcp.code._snippets import SNIPPETS
from sarvam_mcp.tools._chat_models import CANNOT_DISABLE_THINKING
from sarvam_mcp.tools._common import ChatModel

SnippetApi = Literal[
    "stt", "tts", "translate", "llm", "chat_v2", "responses", "decisions", "embeddings",
]
SnippetLanguage = Literal["python", "python-sdk", "javascript", "typescript", "curl"]


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="sarvam_code_snippet",
        title="Get Code Snippet",
        annotations=LOCAL_READ_ONLY,
        description=(
            "Build-time tool — helps write code that uses Sarvam. For runtime actions, use sarvam_tools_* instead.\n\n"
            "Return a copy-paste-ready code snippet for calling a Sarvam API. The agent "
            "should use this as the starting point when adding Sarvam to an existing "
            "codebase. APIs: stt, tts, translate, llm (chat with sarvam-105b), chat_v2 "
            "(chat with open-weight models), responses, decisions (Sarvam Prism), embeddings. "
            "Languages: python (raw HTTP), python-sdk (official `sarvamai` SDK), javascript, "
            "typescript, curl — not every pair exists; a miss lists what does. Snippets "
            "assume `SARVAM_API_KEY` is set in the env."
        ),
    )
    async def sarvam_code_snippet(
        ctx: Context,
        api: SnippetApi = Field(description="Which Sarvam API."),
        language: SnippetLanguage = Field(
            default="python",
            description="Programming language for the snippet.",
        ),
    ) -> dict[str, Any]:
        snippet = SNIPPETS.get((api, language))
        if not snippet:
            return {
                "found": False,
                "api": api,
                "language": language,
                "available": sorted({(a, lang) for a, lang in SNIPPETS}),
            }
        return {
            "found": True,
            "api": api,
            "language": language,
            "code": snippet,
            "note": (
                "Set SARVAM_API_KEY in your environment before running. "
                "Get one at https://indus.sarvam.ai/key-management"
            ),
        }

    @mcp.tool(
        name="sarvam_code_recommend_model",
        title="Recommend Model",
        annotations=LOCAL_READ_ONLY,
        description=(
            "Build-time tool — helps write code that uses Sarvam. For runtime actions, use sarvam_tools_* instead.\n\n"
            "Given a plain-English description of what the dev wants to "
            "build, recommend the right Sarvam model + language code + any "
            "other key params. Useful as the first step when starting a "
            "new Sarvam-using app. Uses heuristics (no LLM call), so it's "
            "fast and works without an API key."
        ),
    )
    async def sarvam_code_recommend_model(
        ctx: Context,
        task_description: str = Field(
            description="What the dev wants to build, e.g. 'transcribe Hindi voicemails'.",
        ),
    ) -> dict[str, Any]:
        return _recommend(task_description)

    @mcp.tool(
        name="sarvam_code_validate_request",
        title="Validate API Request",
        annotations=LOCAL_READ_ONLY,
        description=(
            "Build-time tool — helps write code that uses Sarvam. For runtime actions, use sarvam_tools_* instead.\n\n"
            "Validate a draft Sarvam API request body against the canonical "
            "schema BEFORE the dev sends it. Catches: invalid model names, "
            "speaker/model mismatches, deprecated values, unsupported "
            "language codes, missing required fields. Returns a list of "
            "issues with fix suggestions."
        ),
    )
    async def sarvam_code_validate_request(
        ctx: Context,
        endpoint: Literal[
            "/text-to-speech",
            "/speech-to-text",
            "/translate",
            "/transliterate",
            "/text-lid",
            "/text-analytics",
            "/v2/chat/completions",
            "/v1/chat/completions",
        ] = Field(description="The Sarvam endpoint."),
        body: dict[str, Any] = Field(
            description="The draft request body the agent is about to send.",
        ),
    ) -> dict[str, Any]:
        issues = _validate(endpoint, body)
        return {
            "endpoint": endpoint,
            "body": body,
            "valid": not any(i["severity"] == "error" for i in issues),
            "issues": issues,
            "issue_count": len(issues),
        }


# ---- recommendation heuristics --------------------------------------------

_LANG_PATTERNS = {
    "hi-IN":  r"\b(hindi|हिन्दी|hin)\b",
    "ta-IN":  r"\b(tamil|தமிழ்|tam)\b",
    "te-IN":  r"\b(telugu|తెలుగు|tel)\b",
    "bn-IN":  r"\b(bengali|bangla|বাংলা|ben)\b",
    "mr-IN":  r"\b(marathi|मराठी|mar)\b",
    "gu-IN":  r"\b(gujarati|ગુજરાતી|guj)\b",
    "kn-IN":  r"\b(kannada|ಕನ್ನಡ|kan)\b",
    "ml-IN":  r"\b(malayalam|മലയാളം|mal)\b",
    "pa-IN":  r"\b(punjabi|ਪੰਜਾਬੀ|pan)\b",
    "od-IN":  r"\b(oriya|odia|ଓଡ଼ିଆ|ori)\b",
    "ur-IN":  r"\b(urdu|اردو)\b",
    "kok-IN": r"\b(konkani)\b",
    "sa-IN":  r"\b(sanskrit)\b",
    "mni-IN": r"\b(manipuri|meitei)\b",
    "ks-IN":  r"\b(kashmiri)\b",
    "sd-IN":  r"\b(sindhi)\b",
    "sat-IN": r"\b(santali)\b",
    "brx-IN": r"\b(bodo)\b",
    "mai-IN": r"\b(maithili)\b",
    "doi-IN": r"\b(dogri)\b",
    "as-IN":  r"\b(assamese|asm)\b",
    "ne-IN":  r"\b(nepali|nepalese|nep)\b",
    "en-IN":  r"\b(english|eng)\b",
}


# mayura:v1 covers these 11; every other Indic language needs sarvam-translate:v1.
_MAYURA_LANGS = {"bn-IN", "en-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}


def _detected_language_codes(text: str) -> set[str]:
    text_lower = text.lower()
    return {code for code, pattern in _LANG_PATTERNS.items() if re.search(pattern, text_lower)}


def _detect_language_code(text: str) -> str | None:
    text_lower = text.lower()
    for code, pattern in _LANG_PATTERNS.items():
        if re.search(pattern, text_lower):
            return code
    return None


def _recommend(task: str) -> dict[str, Any]:
    """Heuristic decision tree over the task description."""
    t = task.lower()
    detected_lang = _detect_language_code(t)

    # ---- speech in
    if re.search(r"\b(transcrib\w*|stt|speech.{0,5}to.{0,5}text|voice ?memo|voicemail\w*|recording|audio file)\b", t):
        if "english" in t or re.search(r"into english|to english", t):
            return _result(
                model="saaras:v4",
                endpoint="/speech-to-text",
                why="Audio in any Indic language, output as English text — use Saaras v4 with mode='translate'.",
                language_code=None,
                snippet_key=("stt", "python"),
                extras={"mode": "translate"},
            )
        return _result(
            model="saaras:v4",
            endpoint="/speech-to-text",
            why="Saaras v4 is the recommended STT model (23 languages). Supports transcribe/translate/verbatim/translit/codemix modes.",
            language_code=detected_lang or "unknown",
            snippet_key=("stt", "python"),
            extras={
                "mode": "transcribe",
                "tip_long_audio": "For audio >30s, use /speech-to-text/job/v1 for the async batch flow (create job → upload-files → start → poll status → download-files).",
            },
        )

    # ---- speech out
    if re.search(r"\b(tts|text.{0,5}to.{0,5}speech|speak|synthesi[sz]e|voice|read out|narrate)\b", t) and not re.search(
        r"\b(voice ?agent|voice ?bot|clon\w*)\b", t
    ):
        lang = detected_lang or "hi-IN"
        return _result(
            model="bulbul:v4-flash",
            endpoint="/text-to-speech",
            why=(
                "Indic text → speech. bulbul:v4-flash is the latest model and the docs' "
                "recommendation for new integrations: 222 persona voices "
                "(`<voice>_<lang>_<style>`, e.g. 'simran_en_customer'), lower price than v3. "
                "bulbul:v3 (37 short-name voices, default 'shubh') remains the API default when "
                "`model` is omitted. Speaker IDs are model-specific."
            ),
            language_code=lang,
            snippet_key=("tts", "python-sdk"),
            extras={
                "default_speaker": "shubh_enhi_ads",
                "tip_speakers": "Call sarvam_code_speakers('bulbul:v4-flash') or sarvam_code_speakers('bulbul:v3') for the voice lists.",
                "tip_long_text": "/text-to-speech takes up to 2,500 characters; /text-to-speech/stream takes 3,500 and streams raw audio.",
            },
        )

    # ---- dubbing
    if re.search(r"\b(dub|dubbing|dubbed)\b", t):
        return _result(
            model="—",
            endpoint="/dubbing/jobs",
            why=(
                "Dubbing API — localize video/audio into Indian languages with voice cloning. "
                "Async job: upload, start, poll, then download exports."
            ),
            language_code=detected_lang,
            snippet_key=None,
            extras={"note": "Runtime: sarvam_tools_dubbing_submit + sarvam_tools_dubbing_status."},
        )

    # ---- whole-document translation
    if re.search(r"\btransla(te|ting|tion)\b", t) and re.search(
        r"\b(pdf|docx?|pptx?|xlsx?|document|file|word|excel|powerpoint)\b", t
    ):
        return _result(
            model="—",
            endpoint="/translate/document/jobs",
            why=(
                "Document Translation — translates whole PDF/Office/HTML files into up to 12 "
                "languages per job with the layout preserved (PDF stays PDF). /translate is "
                "for short text only."
            ),
            language_code=detected_lang,
            snippet_key=None,
            extras={"note": "Runtime: sarvam_tools_document_translate + sarvam_tools_document_translate_status."},
        )

    # ---- text translation
    if re.search(r"\btransla(te|ting)\b", t):
        # sarvam-translate covers 22 languages; mayura only 11. Route by what was asked for.
        beyond_mayura = _detected_language_codes(t) - _MAYURA_LANGS
        if beyond_mayura or re.search(r"\b(22|all indi(c|an) languages|all indian)\b", t):
            return _result(
                model="sarvam-translate:v1",
                endpoint="/translate",
                why="Need broad Indic coverage (22 scheduled languages). Sarvam-Translate v1 is the right choice.",
                language_code=detected_lang,
                snippet_key=("translate", "python"),
            )
        return _result(
            model="mayura:v1",
            endpoint="/translate",
            why="Translation between English and a major Indic language. Mayura v1 supports formal/colloquial/code-mixed modes.",
            language_code=detected_lang,
            snippet_key=("translate", "python"),
            extras={"tip_modes": "mode='modern-colloquial' is usually the best default."},
        )

    # ---- transliteration
    if re.search(r"\btranslitera(te|tion)|romaniz|devanagari to|to devanagari", t):
        return _result(
            model="—",
            endpoint="/transliterate",
            why="Convert script without changing language (e.g. Devanagari ↔ Latin).",
            language_code=detected_lang,
            snippet_key=("translate", "python"),  # closest existing snippet
        )

    # ---- chat / LLM / agent
    if re.search(r"\b(voice ?agent|voice ?bot|calling agent|ivr)\b", t):
        return _result(
            model="sarvam-105b-conversations",
            endpoint="/v2/chat/completions",
            why=(
                "A voice agent needs three models: Saaras v4 realtime STT → "
                "sarvam-105b-conversations (post-trained for live dialogue, reasoning off, 32K "
                "context) → Bulbul v4 Flash TTS. Wire them with LiveKit or Pipecat, or use "
                "Sarvam's managed Voice Agents platform instead of building the loop yourself."
            ),
            language_code=detected_lang,
            snippet_key=("llm", "python"),
            extras={
                "stack": {
                    "stt": {"model": "saaras:v4", "endpoint": "wss /speech-to-text-realtime/ws"},
                    "llm": {
                        "model": "sarvam-105b-conversations",
                        "alternative": "sarvam-105b with reasoning_effort='none'",
                    },
                    "tts": {"model": "bulbul:v4-flash", "endpoint": "wss /text-to-speech/ws"},
                },
                "frameworks": {
                    "livekit": "pip install 'livekit-agents[sarvam]' — https://docs.sarvam.ai/api/integration/build-voice-agent-with-live-kit",
                    "pipecat": "pip install 'pipecat-ai[sarvam]' — https://docs.sarvam.ai/api/integration/build-voice-agent-with-pipecat",
                },
                "managed_alternative": (
                    "Sarvam Voice Agents (no code, phone numbers, campaigns) — "
                    "https://docs.sarvam.ai/voice-agents/overview. Its own MCP server: "
                    "https://mcp.sarvam.ai/voice-agents"
                ),
                "tip_odia": "Realtime STT uses or-IN for Odia; REST STT and TTS use od-IN.",
            },
        )
    if re.search(r"\b(real.?time (dialogue|chat)|chatbot|conversational)\b", t):
        return _result(
            model="sarvam-105b-conversations",
            endpoint="/v2/chat/completions",
            why=(
                "sarvam-105b-conversations — post-trained for real-time dialogue "
                "and voice agents, more natural/colloquial Indic replies, 32K "
                "context. Same price as sarvam-105b; switch to sarvam-105b only "
                "if you need deep reasoning, coding, or a longer context window."
            ),
            language_code=detected_lang,
            snippet_key=("llm", "python"),
        )
    if re.search(r"\b(embed\w*|vector search|semantic search|rag|retrieval)\b", t):
        return _result(
            model="embeddinggemma-2",
            endpoint="/v2/embeddings",
            why=(
                "EmbeddingGemma 2 — 768-dim text embeddings for search and RAG."
            ),
            language_code=detected_lang,
            snippet_key=("embeddings", "python"),
            extras={"note": "Prefix inputs with task prompts, e.g. 'task: search result | query: …' and 'title: none | text: …'."},
        )
    if re.search(r"\b(chat|llm|agent|generate text|reply|conversation|reasoning|reasoning agent)\b", t):
        return _result(
            model="sarvam-105b",
            endpoint="/v2/chat/completions",
            why=(
                "Sarvam-105B — flagship model, best reasoning + tool use across "
                "Indic languages, 128K context. For a low-latency voice/chat-agent "
                "loop instead, prefer sarvam-105b-conversations (32K ctx, same price)."
            ),
            language_code=detected_lang,
            snippet_key=("llm", "python"),
            extras={
                "open_weight_alternatives": (
                    "glm5.3, glm5.3-flash, gemma4, deepseekv4.1-flash-1214 and qwen38-27b are serverless on "
                    "/v2/chat/completions and /v2/responses — sarvam_code_snippet('chat_v2')."
                ),
            },
        )

    # ---- calibrated decisions
    if re.search(
        r"\b(prism|decision model|calibrated|yes[/ ]or[ /]no|yes/no|probabilit(y|ies)|triage|route (tickets?|requests?|messages?))\b",
        t,
    ):
        return _result(
            model="sarvam-prism",
            endpoint="/v2/systemone",
            why=(
                "Sarvam Prism — scores yes/no, pick-one and ordered-scale questions and returns a "
                "calibrated probability per option. No text generation, so no output to parse."
            ),
            language_code=detected_lang,
            snippet_key=None,
            extras={"note": "Batch every question about one input into one call (state is billed once). Question types: noul, choice, score."},
        )

    # ---- document classify / split
    if re.search(r"\b(classify|classification|categorize|categorise|document type)\b", t) and re.search(
        r"\b(document|pdf|page|pages|invoice|receipt|scan)\b", t
    ):
        return _result(
            model="sarvam-vision-v1",
            endpoint="/doc-ai/v1/job/classify",
            why="Document AI classify — label a document against categories you define (one decision per document).",
            language_code=detected_lang,
            snippet_key=None,
            extras={"note": "Send file plus a JSON `request` with config.categories (up to 20). Up to 20 pages per request. To label each part of a bundle, split first, then classify each part. Poll /doc-ai/v1/job/{job_id}/status, then /results. Check review_required."},
        )
    if re.search(r"\b(split|separate|segment)\b", t) and re.search(r"\b(document|documents|pdf|pages|bundle|scan)\b", t):
        return _result(
            model="sarvam-vision-v1",
            endpoint="/doc-ai/v1/job/split",
            why="Document AI split — divide a bundle of pages into separate child documents.",
            language_code=detected_lang,
            snippet_key=None,
            extras={"note": "Up to 500 pages per request. Each result segment has a document_ref and its pages. Poll /doc-ai/v1/job/{job_id}/status, then /results."},
        )

    # ---- vision / OCR / document
    if re.search(r"\b(ocr|document|pdf|image|extract text|scan|invoice|receipt)\b", t):
        return _result(
            model="sarvam-vision-v1",
            endpoint="/doc-ai/v1/job/parse",
            why="Document AI parse — full-document OCR to markdown, HTML, or JSON. Schema fields use /doc-ai/v1/job/extract.",
            language_code=detected_lang,
            snippet_key=None,
            extras={"note": "Poll /doc-ai/v1/job/{job_id}/status. Parse: up to 20 pages per request, 100 MiB per file. Extract: up to 500 pages. Pass output_format md, not markdown."},
        )

    # ---- language detection
    if re.search(r"\b(detect language|what language|language detect|identify language|lid)\b", t):
        return _result(
            model="—",
            endpoint="/text-lid",
            why="Detect language + script of input text.",
            language_code=None,
            snippet_key=None,
        )

    return {
        "matched": False,
        "task": task,
        "suggestion": (
            "Couldn't pick confidently from the task description. "
            "List available endpoints with sarvam_code_api_reference."
        ),
    }


def _result(
    *,
    model: str,
    endpoint: str,
    why: str,
    language_code: str | None,
    snippet_key: tuple[str, str] | None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "matched": True,
        "recommended_model": model,
        "endpoint": endpoint,
        "language_code": language_code,
        "rationale": why,
    }
    if snippet_key:
        out["snippet_hint"] = (
            f"Call sarvam_code_snippet(api='{snippet_key[0]}', language='{snippet_key[1]}') "
            "for a copy-paste starter."
        )
    if extras:
        out.update(extras)
    return out


# ---- request validation ---------------------------------------------------

_VALID_TTS_MODELS = {"bulbul:v3", "bulbul:v4-flash"}
_VALID_LLM_MODELS = {"sarvam-105b", "sarvam-105b-conversations"}
_VALID_V2_CHAT_MODELS = frozenset(ChatModel.__args__)  # type: ignore[attr-defined]
_REASONING_OFF_BY_DEFAULT = {"sarvam-105b-conversations", "gemma4"}
_VALID_TRANSLATE_MODELS = {"mayura:v1", "sarvam-translate:v1"}
_VALID_STT_MODELS = {"saaras:v4", "saaras:v3"}
_VALID_STT_MODES = {"transcribe", "translate", "verbatim", "translit", "codemix"}
_VALID_LANGUAGE_CODES = {lang["code"] for lang in _data.ALL_LANGUAGES} | {"auto", "unknown"}
_TTS_LANG_CODES = {lang["code"] for lang in _data.LANGUAGES_BY_API["tts"]}


def _err(field: str, message: str, fix: str = "") -> dict[str, Any]:
    return {"severity": "error", "field": field, "message": message, "fix": fix}


def _warn(field: str, message: str, fix: str = "") -> dict[str, Any]:
    return {"severity": "warning", "field": field, "message": message, "fix": fix}


def _validate(endpoint: str, body: dict[str, Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []

    if endpoint == "/text-to-speech":
        text, inputs = body.get("text"), body.get("inputs")
        if isinstance(text, str):
            if len(text) > 2500:
                issues.append(_err("text", f"{len(text)} characters; max is 2500.",
                                   "Split the text at sentence boundaries."))
        elif isinstance(inputs, list):
            if any(isinstance(i, str) and len(i) > 500 for i in inputs):
                issues.append(_err(
                    "inputs", "Each `inputs` item is limited to 500 characters.",
                    "Use `text` (max 2500 characters) instead of the legacy `inputs` array.",
                ))
        else:
            issues.append(_err("text", "Required: `text`, the string to synthesize (max 2500 characters)."))
        # The documented field is `language_code`; `target_language_code` is the older
        # spelling still seen in existing code, so it is tolerated.
        lang = body.get("language_code") or body.get("target_language_code")
        lang_field = "language_code" if body.get("language_code") else "target_language_code"
        if not lang:
            issues.append(_err("language_code", "Required."))
        elif lang not in _TTS_LANG_CODES:
            issues.append(_err(
                lang_field,
                f"'{lang}' not supported by TTS.",
                "TTS covers 11 codes; call sarvam_code_languages('tts').",
            ))
        model = body.get("model", "bulbul:v3")
        if model not in _VALID_TTS_MODELS:
            issues.append(_err("model", f"'{model}' invalid for TTS.",
                               f"Use one of: {sorted(_VALID_TTS_MODELS)}"))
        speaker = body.get("speaker")
        if speaker and model in _data.SPEAKERS_BY_MODEL:
            allowed = _data.SPEAKERS_BY_MODEL[model]
            if speaker not in allowed:
                fix = (f"Speakers compatible with {model}: "
                       f"{', '.join(allowed[:8])}, … Call sarvam_code_speakers('{model}').")
                issues.append(_err("speaker", f"'{speaker}' not compatible with {model}.", fix))
        if "speech_sample_rate" in body and body["speech_sample_rate"] not in (
            8000, 16000, 22050, 24000, 32000, 44100, 48000
        ):
            issues.append(_err("speech_sample_rate", "Invalid sample rate."))
        for f, lo, hi in (("pace", 0.5, 2.0), ("pitch", -0.5, 0.5), ("loudness", 0.1, 2.5)):
            v = body.get(f)
            if isinstance(v, (int, float)) and not lo <= v <= hi:
                issues.append(_err(
                    f, f"`{f}` must be between {lo} and {hi} for bulbul:v3 / v4-flash.",
                    f"Use a value in [{lo}, {hi}].",
                ))

    elif endpoint == "/speech-to-text":
        if not body.get("file") and "file" not in body:
            issues.append(_warn("file", "Required (multipart). Pass the audio file separately."))
        model = body.get("model", "saaras:v4")
        if model not in _VALID_STT_MODELS:
            issues.append(_err("model", f"'{model}' invalid for STT.",
                               "Use 'saaras:v4' (or 'saaras:v3')."))
        mode = body.get("mode")
        if mode and mode not in _VALID_STT_MODES:
            issues.append(_err("mode", f"'{mode}' invalid.",
                               f"Valid modes: {sorted(_VALID_STT_MODES)}"))
        lc = body.get("language_code", "unknown")
        if lc not in _VALID_LANGUAGE_CODES:
            issues.append(_err("language_code", f"Unknown code '{lc}'."))

    elif endpoint == "/translate":
        for f in ("input", "source_language_code", "target_language_code"):
            if not body.get(f):
                issues.append(_err(f, f"Required field '{f}' missing."))
        for f in ("source_language_code", "target_language_code"):
            v = body.get(f)
            if v and v not in _VALID_LANGUAGE_CODES:
                issues.append(_err(f, f"Unknown language code '{v}'."))
        model = body.get("model", "mayura:v1")
        if model not in _VALID_TRANSLATE_MODELS:
            issues.append(_err("model", f"'{model}' invalid for translate.",
                               f"Use one of: {sorted(_VALID_TRANSLATE_MODELS)}"))
        if model == "sarvam-translate:v1" and body.get("mode"):
            issues.append(_warn("mode", "Sarvam-Translate v1 ignores `mode` — formal only.",
                                "Drop the field or switch to mayura:v1 if you need modes."))
        if "enable_preprocessing" in body:
            issues.append(_warn(
                "enable_preprocessing",
                "This parameter was removed from /translate's schema and is "
                "silently ignored by the API — it no longer controls anything.",
                "Drop the field.",
            ))
        input_text = body.get("input")
        if isinstance(input_text, str):
            limit = 1000 if model == "mayura:v1" else 2000
            if len(input_text) > limit:
                issues.append(_err(
                    "input", f"{len(input_text)} chars exceeds the {limit}-char "
                    f"limit for {model}.",
                    "Shorten the input, or switch model if you need the higher limit.",
                ))

    elif endpoint in ("/v1/chat/completions", "/v2/chat/completions"):
        v2 = endpoint.startswith("/v2")
        valid_models = _VALID_V2_CHAT_MODELS if v2 else _VALID_LLM_MODELS
        if not body.get("messages"):
            issues.append(_err("messages", "Required."))
        model = body.get("model", "sarvam-105b")
        if model not in valid_models:
            issues.append(_err("model", f"'{model}' invalid.",
                               f"Valid: {sorted(valid_models)}"))
        t = body.get("temperature")
        if t is not None and not (0.0 <= t <= 2.0):
            issues.append(_err("temperature", "Must be between 0.0 and 2.0."))
        # /v2 turns reasoning off with "none" and ignores null; /v1 is the other way round.
        effort = body.get("reasoning_effort")
        if v2:
            always_thinks = model in CANNOT_DISABLE_THINKING
            off_hint = "" if always_thinks else " Or send reasoning_effort: 'none' to turn it off."
            reasoning_off = not always_thinks and (
                effort == "none" or (model in _REASONING_OFF_BY_DEFAULT and not effort)
            )
            if always_thinks and effort in ("none", "medium"):
                issues.append(_err(
                    "reasoning_effort", f"{model} does not accept '{effort}'.",
                    "Use another level (low, high or max), or drop the field.",
                ))
            if (
                "reasoning_effort" in body
                and effort is None
                and not reasoning_off
                and model != "glm5.3"  # has its own warning below
            ):
                issues.append(_warn(
                    "reasoning_effort",
                    "null leaves the model's default reasoning on.",
                    "Drop the field." + off_hint,
                ))
        else:
            off_hint = " Or send reasoning_effort: null to turn it off on /v1."
            reasoning_off = "reasoning_effort" in body and effort is None
        max_tokens = body.get("max_tokens")
        if (
            isinstance(max_tokens, int)
            and max_tokens < 1024
            and not reasoning_off
            and model != "sarvam-105b-conversations"  # never reasons, whatever the level
        ):
            issues.append(_warn(
                "max_tokens",
                f"{model} will reason here and reasoning tokens count against "
                f"max_tokens — {max_tokens} can be consumed entirely by hidden reasoning, "
                "returning empty content with finish_reason='length'.",
                "Send max_tokens: 16384." if v2 and model == "glm5.3"
                else "Omit max_tokens or raise it to 1024+." + off_hint,
            ))
        if v2 and model == "glm5.3":
            if effort in (None, "max"):
                issues.append(_warn(
                    "reasoning_effort",
                    "glm5.3 runs at effort max unless told otherwise, which can use even 16384 "
                    "tokens on reasoning and return empty content.",
                    "Send reasoning_effort: 'high' or 'low'.",
                ))
            if max_tokens is None or (isinstance(max_tokens, int) and 1024 <= max_tokens <= 2048):
                issues.append(_warn(
                    "max_tokens",
                    "2048 tokens (also glm5.3's default) can all go on reasoning, returning empty "
                    "content.",
                    "Send max_tokens: 16384.",
                ))
        n = body.get("n")
        if isinstance(n, int) and n > 1:
            issues.append(_err("n", "n must be 1; n > 1 returns 400.", "Drop `n` or set it to 1."))

    elif endpoint == "/text-analytics":
        if not body.get("text"):
            issues.append(_err("text", "Required."))
        qs = body.get("questions")
        if not isinstance(qs, list) or not qs:
            issues.append(_err("questions", "Required: non-empty list."))
        else:
            valid_types = {"boolean", "enum", "short answer", "long answer", "number"}
            for i, q in enumerate(qs):
                if not isinstance(q, dict):
                    issues.append(_err(f"questions[{i}]", "Must be an object with id/text/type."))
                    continue
                missing = {"id", "text", "type"} - set(q.keys())
                if missing:
                    for mf in sorted(missing):
                        issues.append(_err(
                            f"questions[{i}].{mf}",
                            f"Missing required field '{mf}'.",
                            "Each question needs id, text, type.",
                        ))
                if q.get("type") and q["type"] not in valid_types:
                    issues.append(_err(f"questions[{i}].type",
                                       f"Invalid type '{q['type']}'.",
                                       f"Allowed: {sorted(valid_types)}"))

    elif endpoint == "/text-lid":
        if not body.get("input"):
            issues.append(_err("input", "Required."))

    elif endpoint == "/transliterate":
        for f in ("input", "source_language_code", "target_language_code"):
            if not body.get(f):
                issues.append(_err(f, f"Required field '{f}' missing."))

    return issues
