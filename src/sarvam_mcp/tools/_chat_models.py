"""Token Factory model facts shared by the chat, responses, decisions and embeddings tools.

Source: docs.sarvam.ai — Chat Completion overview ("V2 models", "V2 feature support",
"V2 behaviour notes"), Open-Weight Models, Responses API.
Reviewed 2026-11-23 against sarvamai/sarvam-fern-config @ c817b5b.

Only serverless models, which work with any API key, are listed.
"""

from __future__ import annotations

from typing import Literal

# Models served by POST /v2/chat/completions and POST /v2/responses (IDs are case-sensitive).
# `sarvam-105b-conversations` accepts a reasoning level but ignores it (reasoning is always off).
V2ChatModel = Literal[
    "sarvam-105b",
    "sarvam-105b-conversations",
    "glm5.3",
    "glm5.3-flash",
    "gemma4",
    "deepseekv4.1-flash-1017",
    "deepseekv4.1-flash-1017-interactive",
    "deepseekv4.1-flash-1214",
    "qwen38-27b",
]

SERVERLESS_MODELS = frozenset(
    {
        "sarvam-105b",
        "sarvam-105b-conversations",
        "sarvam-prism",
        "clef",
        "embeddinggemma-2",
        "glm5.3",
        "glm5.3-flash",
        "gemma4",
        "deepseekv4.1-flash-1017",
        "deepseekv4.1-flash-1017-interactive",
        "deepseekv4.1-flash-1214",
        "qwen38-27b",
    }
)

# --- capability tables (docs "V2 feature support" + "V2 behaviour notes") --------------------
NO_LOGPROBS_CHAT = frozenset({"glm5.3"})  # chat: 400
NO_LOGPROBS_RESPONSES = frozenset({"glm5.3", "gemma4"})  # responses: 400

# Sampling fields that return 400 (model pages' "supported parameters" tables, 2026-12-02).
NO_TOP_K_CHAT = frozenset({"glm5.3"})
NO_TOP_K_RESPONSES = frozenset({"glm5.3", "qwen38-27b"})
# Chat Completion V2 rejects the `developer` role here (Responses accepts it).
NO_DEVELOPER_ROLE_CHAT = frozenset({"qwen38-27b"})


def check_v2_sampling(
    model: str,
    *,
    top_k: int | None = None,
    extra_body: dict | None = None,
    api: Literal["chat", "responses"] = "chat",
) -> None:
    """Raise before the call on sampling fields the model's docs say return 400."""
    extra = extra_body or {}
    no_top_k = NO_TOP_K_RESPONSES if api == "responses" else NO_TOP_K_CHAT
    where = "the Responses API" if api == "responses" else "Chat Completion V2"
    if (top_k is not None or "top_k" in extra) and model in no_top_k:
        raise ValueError(f"top_k is not supported for {model} on {where} (400) — omit it.")


GLM53_EFFORT = "high"
GLM53_MAX_TOKENS = 16384


def fill_glm53_defaults(
    model: str, effort: str | None, max_tokens: int | None
) -> tuple[str | None, int | None]:
    """Replace glm5.3's API defaults (effort max, 2,048 tokens), which can return empty answers.

    Live-tested 2026-12-23: on a long prompt reasoning uses the whole 2,048, and at effort
    max even 16,384. Values the caller set are kept.
    """
    if model != "glm5.3":
        return effort, max_tokens
    return effort or GLM53_EFFORT, max_tokens or GLM53_MAX_TOKENS


# These always think: reasoning_effort="none" (and "medium") is a 400.
CANNOT_DISABLE_THINKING = frozenset({"glm5.3", "glm5.3-flash"})
STOP_MAX_FOUR = frozenset({"sarvam-105b", "glm5.3", "gemma4"})  # >4 -> 400; others accept more
SESSION_AFFINITY_MODELS = frozenset({"gemma4"})  # header ignored elsewhere
TEXT_ONLY_MODELS = frozenset({"sarvam-105b", "sarvam-105b-conversations", "glm5.3"})  # no image input

# Models where reasoning_effort="medium" is documented to work (chat V2). Elsewhere it is not documented.
MEDIUM_EFFORT_MODELS = frozenset(
    {
        "sarvam-105b",
        "deepseekv4.1-flash-1017",
        "deepseekv4.1-flash-1017-interactive",
        "deepseekv4.1-flash-1214",
        "qwen38-27b",
    }
)

# `reasoning.effort` accepted on the Responses API, per model.
RESPONSES_EFFORTS: dict[str, frozenset[str]] = {
    "glm5.3": frozenset({"low", "high"}),
    "glm5.3-flash": frozenset({"low", "high"}),
    "gemma4": frozenset({"low", "high"}),
    "deepseekv4.1-flash-1017": frozenset({"none", "low", "medium", "high", "max"}),
    "deepseekv4.1-flash-1017-interactive": frozenset({"none", "low", "medium", "high", "max"}),
    "deepseekv4.1-flash-1214": frozenset({"none", "low", "medium", "high", "max"}),
}
