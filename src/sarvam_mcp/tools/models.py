"""Model discovery — ``GET /v2/models`` and ``GET /v2/models/{model_id}``.

Only serverless models (``access: standard``), which work with any key, are returned.
"""

from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp._annotations import READ_ONLY
from sarvam_mcp.observability import measure_tool
from sarvam_mcp.tools._chat_models import SERVERLESS_MODELS
from sarvam_mcp.tools._common import ready_ctx

MODELS_PATH = "/v2/models"


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="sarvam_tools_list_models",
        title="List Models",
        annotations=READ_ONLY,
        description=(
            "Runtime tool — calls Sarvam API now. For code-writing help, use sarvam_code_* tools.\n\n"
            "List the serverless Sarvam and Token Factory models, which work with any API key "
            "(GET /v2/models), or inspect one with `model_id` (GET /v2/models/{model_id}). "
            "IDs are case-sensitive."
        ),
    )
    async def sarvam_list_models(
        ctx: Context,
        model_id: str | None = Field(
            default=None, description="Return just this model (case-sensitive id)."
        ),
    ) -> dict[str, Any]:
        sc = await ready_ctx(ctx)
        with measure_tool() as metrics:
            if model_id:
                payload, call = await sc.client.get_json(f"{MODELS_PATH}/{model_id}")
                metrics.merge(call)
                if isinstance(payload, dict) and payload.get("access", "standard") != "standard":
                    raise ValueError(
                        f"{model_id} is not a serverless model. Call this tool without model_id "
                        "to list the models every API key can use."
                    )
                return {
                    "model": payload,
                    "observability": metrics.to_response_block(),
                }
            payload, call = await sc.client.get_json(MODELS_PATH)
            metrics.merge(call)
        body = payload if isinstance(payload, dict) else {}
        models = [
            m
            for m in body.get("data") or []
            if not isinstance(m, dict) or m.get("access", "standard") == "standard"
        ]
        return {
            "count": len(models),
            "models": models,
            "serverless_models_documented": sorted(SERVERLESS_MODELS),
            "observability": metrics.to_response_block(),
        }
