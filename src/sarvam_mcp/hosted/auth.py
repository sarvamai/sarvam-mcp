"""Per-request API key extraction for hosted mode.

Clients send their own Sarvam key on every HTTP request, in order of preference:

1. ``Authorization: Bearer sk_...``   (Claude Code, Cursor, VS Code, mcp-remote)
2. ``api-subscription-key: sk_...``    (same header the Sarvam REST API uses)
3. ``x-api-key: sk_...``
4. ``?api_key=sk_...`` on the MCP URL   (only if SARVAM_MCP_ALLOW_QUERY_API_KEY=true;
   for clients that cannot set headers)

The server never stores the key; it is forwarded to api.sarvam.ai for that
request only.
"""

from __future__ import annotations

from starlette.requests import Request

from sarvam_mcp.hosted.settings import hosted_settings

KEY_HEADERS = ("api-subscription-key", "x-api-key")


def api_key_from_request(request: Request) -> str | None:
    """Return the caller's Sarvam API key from an HTTP request, or None."""
    auth = request.headers.get("authorization", "")
    scheme, _, value = auth.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    for name in KEY_HEADERS:
        value = request.headers.get(name, "").strip()
        if value:
            return value
    if hosted_settings().allow_query_api_key:
        value = request.query_params.get("api_key", "").strip()
        if value:
            return value
    return None


def current_request_api_key() -> str | None:
    """The API key on the HTTP request behind the current tool call, if any."""
    from fastmcp.server.dependencies import get_http_request

    try:
        request = get_http_request()
    except RuntimeError:
        return None
    return api_key_from_request(request)


MISSING_KEY_MESSAGE = (
    "No Sarvam API key on this request. The hosted Sarvam MCP server needs your key on "
    "every request: add the header `Authorization: Bearer sk_...` to this server's MCP "
    "config (e.g. `claude mcp add --transport http sarvam https://mcp.sarvam.ai/mcp "
    '--header "Authorization: Bearer sk_..."`). Get a key at '
    "https://indus.sarvam.ai/key-management"
)
