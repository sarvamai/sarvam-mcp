"""Response checks shared by the translation tool and composite workflows."""

from json import JSONDecodeError
from typing import Any

from pydantic import BaseModel, StrictStr, ValidationError

from sarvam_mcp.http.client import SarvamClient
from sarvam_mcp.http.errors import SarvamContractError
from sarvam_mcp.observability import ToolMetrics


class TranslationResponse(BaseModel):
    translated_text: StrictStr
    source_language_code: StrictStr | None = None


async def post_translation(
    client: SarvamClient, body: dict[str, Any], metrics: ToolMetrics | None
) -> TranslationResponse:
    try:
        payload, call = await client.post_json("/translate", json_body=body)
    except (JSONDecodeError, UnicodeDecodeError):
        raise SarvamContractError("/translate: invalid JSON response") from None

    if metrics is not None:
        metrics.merge(call)
    try:
        return TranslationResponse.model_validate(payload)
    except ValidationError as exc:
        # Do not echo the input text or the raw validation error to the agent.
        location = exc.errors(include_input=False)[0]["loc"]
        field = location[0] if location else "response"
        raise SarvamContractError(
            f"/translate: invalid {field}",
            status_code=call.status_code,
            request_id=call.request_id,
        ) from None
