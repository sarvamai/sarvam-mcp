"""Sarvam LLM chat completions — OpenAI-compatible."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp._annotations import READ_ONLY
from sarvam_mcp.http.errors import SarvamAPIError
from sarvam_mcp.observability import measure_tool
from sarvam_mcp.tools._chat_models import (
    NO_DEVELOPER_ROLE_CHAT,
    check_v2_sampling,
    fill_glm53_defaults,
)
from sarvam_mcp.tools._common import ChatModel, SarvamLLM, ready_ctx

CHAT_PATH = "/v2/chat/completions"
SARVAM_MODELS = frozenset(SarvamLLM.__args__)  # type: ignore[attr-defined]

ChatRole = Literal["system", "user", "assistant"]
# Accepted levels differ per model (e.g. glm5.3 rejects "none"); the API returns 400
# listing the valid values.
ReasoningEffort = Literal["none", "low", "medium", "high", "max"]


def assemble_chat_stream(raw: bytes | str) -> dict[str, Any]:
    """Fold a chat-completions SSE stream into the body a non-streaming call returns."""
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    content: list[str] = []
    tool_calls: dict[int, dict[str, Any]] = {}
    out: dict[str, Any] = {}
    role = "assistant"
    finish_reason = None
    # Not splitlines(): it also breaks on U+2028 and similar, which replies may contain unescaped.
    for line in text.split("\n"):
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        chunk = json.loads(data)
        if chunk.get("error"):
            # The 200 status is already sent when a stream fails part-way.
            error = chunk["error"]
            message = error.get("message") if isinstance(error, dict) else error
            raise SarvamAPIError(f"The model stream failed: {message}")
        out["model"] = chunk.get("model") or out.get("model")
        out["usage"] = chunk.get("usage") or out.get("usage")
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            role = delta.get("role") or role
            content.append(delta.get("content") or "")
            for call in delta.get("tool_calls") or []:
                slot = tool_calls.setdefault(
                    call.get("index", 0),
                    {"id": None, "type": "function", "function": {"name": "", "arguments": ""}},
                )
                slot["id"] = call.get("id") or slot["id"]
                fn = call.get("function") or {}
                slot["function"]["name"] += fn.get("name") or ""
                slot["function"]["arguments"] += fn.get("arguments") or ""
            finish_reason = choice.get("finish_reason") or finish_reason
    message = {
        "role": role,
        "content": "".join(content),
        "tool_calls": [tool_calls[i] for i in sorted(tool_calls)] or None,
    }
    out["choices"] = [{"message": message, "finish_reason": finish_reason}]
    return out


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="sarvam_tools_llm_complete",
        title="Generate Chat Completion",
        annotations=READ_ONLY,
        description=(
            "Runtime tool — calls Sarvam API now. For code-writing help, use sarvam_code_* tools.\n\n"
            "Generate chat completions with Sarvam's Indic-tuned LLM.\n\n"
            "Models:\n"
            "- `sarvam-105b` (default) — 128K context, best for complex reasoning, "
            "coding, long-context analysis, agentic tool use.\n"
            "- `sarvam-105b-conversations` — 32K context, post-trained for "
            "real-time dialogue and voice agents; more natural/colloquial Indic "
            "replies. Same price as sarvam-105b. Prefer this one for low-latency "
            "conversational loops (e.g. behind sarvam_tools_voice).\n"
            "- Open-weight models: `glm5.3`, `glm5.3-flash`, "
            "`gemma4`, `deepseekv4.1-flash-1017`, `deepseekv4.1-flash-1017-interactive`, "
            "`deepseekv4.1-flash-1214`, `qwen38-27b`.\n\n"
            "Calls /v2/chat/completions. For its full contract (logprobs, session affinity, "
            "image input, extra_body, per-model validation) use sarvam_tools_chat_v2_complete.\n\n"
            "Supports 23 Indic languages with native, romanized, and "
            "code-mixed styles. OpenAI-compatible message format, including "
            "function calling (`tools`/`tool_choice`) and structured output "
            "(`response_format`)."
        ),
    )
    async def sarvam_llm_complete(
        ctx: Context,
        messages: list[dict[str, Any]] = Field(
            description=(
                "OpenAI-style messages: [{'role': 'system'|'user'|'assistant', "
                "'content': '...'}, ...]"
            ),
        ),
        model: ChatModel = Field(
            default="sarvam-105b",
            description=(
                "`sarvam-105b` (flagship, 128K ctx), `sarvam-105b-conversations` "
                "(32K ctx, voice/chat-agent tuned), or an open-weight model (glm5.3, glm5.3-flash, gemma4, "
                "deepseekv4.1-flash-1017[-interactive], deepseekv4.1-flash-1214, "
                "qwen38-27b). IDs are case-sensitive."
            ),
        ),
        temperature: float | None = Field(
            default=None, ge=0.0, le=2.0,
            description=(
                "Omit to use the model's default (`default_parameters` in sarvam_tools_list_models). "
                "Prefer changing temperature or top_p, not both."
            ),
        ),
        top_p: float | None = Field(
            default=None, gt=0.0, le=1.0,
            description="Omit to use the API default (0.95). >0 and <=1.",
        ),
        max_tokens: int | None = Field(
            default=None, ge=1,
            description="Includes reasoning tokens. Defaults to 16384 on glm5.3; no cap elsewhere.",
        ),
        reasoning_effort: ReasoningEffort | None = Field(
            default=None,
            description=(
                "sarvam-105b reasons by default even if you don't ask for it, consuming "
                "a variable, often large chunk of max_tokens on hidden reasoning before "
                "any visible content is produced. 'low' reduces that overhead but does "
                "NOT eliminate it — a small max_tokens (e.g. 20-100) can still come back "
                "empty. If you set max_tokens, give it real headroom (300+); omitting "
                "max_tokens entirely is the safest way to always get visible content. "
                "Pass 'none' to switch reasoning off (glm5.3 and glm5.3-flash "
                "reject it). Omit this field to use the API's own default "
                "effort (high on glm5.3)."
            ),
        ),
        stream: bool = Field(
            default=False,
            description=(
                "The full reply is returned in one piece either way, so streaming has no benefit over "
                "MCP — keep False unless testing."
            ),
        ),
        stop: list[str] | None = Field(
            default=None, description="Up to 4 stop sequences.",
        ),
        frequency_penalty: float | None = Field(default=None, ge=-2.0, le=2.0),
        presence_penalty: float | None = Field(default=None, ge=-2.0, le=2.0),
        seed: int | None = Field(
            default=None, description="Beta: best-effort deterministic sampling.",
        ),
        n: int | None = Field(
            default=None, ge=1, le=1,
            description="Only 1 is supported — the API returns 400 for n > 1 (since 2026-11-07).",
        ),
        top_k: int | None = Field(
            default=None, ge=-1,
            description="-1 disables; >=1 enables top-k. Some models reject 0. Not supported on glm5.3.",
        ),
        repetition_penalty: float | None = Field(
            default=None, gt=0.0, le=2.0, description=(
                "Open-weight models only (>0 and <=2): on the Sarvam models, values above 1 make "
                "replies incoherent and run on to the token limit."
            ),
        ),
        parallel_tool_calls: bool | None = Field(
            default=None, description="False limits the model to one tool call per turn.",
        ),
        tools: list[dict[str, Any]] = Field(
            default_factory=list,
            description="OpenAI-style function-calling tool definitions.",
        ),
        tool_choice: str | dict[str, Any] | None = Field(
            default=None,
            description="'auto' | 'none' | 'required' | {'type': 'function', 'function': {'name': ...}}.",
        ),
        response_format: dict[str, Any] | None = Field(
            default=None,
            description=(
                "Structured output: {'type': 'json_object'} or "
                "{'type': 'json_schema', 'json_schema': {...}}."
            ),
        ),
    ) -> dict[str, Any]:
        sc = await ready_ctx(ctx)
        reasoning_effort, max_tokens = fill_glm53_defaults(model, reasoning_effort, max_tokens)
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            # temperature/top_p are only sent when set so the API's per-model defaults apply.
            "stream": stream,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if top_p is not None:
            body["top_p"] = top_p
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        if reasoning_effort is not None:
            body["reasoning_effort"] = reasoning_effort
        if stop is not None:
            body["stop"] = stop
        if frequency_penalty is not None:
            body["frequency_penalty"] = frequency_penalty
        if presence_penalty is not None:
            body["presence_penalty"] = presence_penalty
        if seed is not None:
            body["seed"] = seed
        if n is not None:
            body["n"] = n
        check_v2_sampling(model, top_k=top_k)
        if model in NO_DEVELOPER_ROLE_CHAT and any(
            isinstance(m, dict) and m.get("role") == "developer" for m in messages
        ):
            raise ValueError(
                f"{model} rejects the 'developer' role on Chat Completion V2 (400) — use 'system'."
            )
        if repetition_penalty is not None and model in SARVAM_MODELS:
            # Live-tested 2026-12-22: from 1.05 up both models leak markup and never stop.
            raise ValueError(
                f"repetition_penalty is not usable on {model}: it makes replies incoherent. "
                "Use frequency_penalty or presence_penalty instead."
            )
        if top_k is not None:
            body["top_k"] = top_k
        if repetition_penalty is not None:
            body["repetition_penalty"] = repetition_penalty
        if parallel_tool_calls is not None:
            body["parallel_tool_calls"] = parallel_tool_calls
        warnings: list[str] = []
        if model == "sarvam-105b-conversations" and reasoning_effort not in (None, "none"):
            # Docs: a level is accepted but ignored — the model runs with reasoning off only.
            warnings.append(
                "sarvam-105b-conversations runs with reasoning off only; the reasoning level is "
                "accepted but ignored."
            )
        if tools:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice
        if response_format is not None:
            body["response_format"] = response_format

        with measure_tool() as metrics:
            payload, call = await sc.client.generate(CHAT_PATH, json_body=body)
            metrics.merge(call)

        if stream:
            payload = assemble_chat_stream(payload)
        choice = (payload.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        finish_reason = choice.get("finish_reason")
        content = message.get("content") or ""

        result: dict[str, Any] = {
            "content": content,
            "role": message.get("role", "assistant"),
            "tool_calls": message.get("tool_calls"),
            "finish_reason": finish_reason,
            "usage": payload.get("usage"),
            "model": payload.get("model"),
            "observability": metrics.to_response_block(),
        }
        if warnings:
            result["warnings"] = warnings
        if finish_reason == "length":
            if not content:
                result["truncation_warning"] = (
                    "max_tokens was reached before any visible content was produced — "
                    "consumed entirely by the model's reasoning. Pass a lower "
                    "reasoning_effort ('low', or 'none' where supported) or raise max_tokens."
                )
            else:
                result["truncation_warning"] = (
                    "Output was truncated because max_tokens was reached. "
                    "Increase max_tokens for the full response."
                )
        return result
