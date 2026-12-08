"""ASGI app for the hosted (remote) Sarvam MCP server.

Routes:

* ``POST/GET  {mcp_path}``          — MCP Streamable HTTP endpoint (stateless)
* ``GET       /health``             — liveness/readiness probe
* ``GET       /files/<token>/<name>`` — download a generated output (signed, expiring)
* ``PUT/POST  /uploads/<token>``    — upload bytes into a slot from sarvam_tools_upload_file

Run with ``sarvam-mcp --transport http`` or any ASGI server via
``uvicorn sarvam_mcp.hosted.app:create_app --factory``.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from fastmcp.server.middleware import MiddlewareContext
from fastmcp.server.middleware.rate_limiting import RateLimitError, RateLimitingMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from sarvam_mcp.hosted.settings import HostedSettings, enable_hosted, hosted_settings

logger = logging.getLogger("sarvam_mcp.hosted")

INSTRUCTIONS = """\
This is the hosted Sarvam AI MCP server (Indic speech, translation, LLM, Document AI, dubbing).

Tool families: `sarvam_tools_*` call the Sarvam API now (to *use* Sarvam); `sarvam_code_*` return \
docs/snippets (to help *write code* that uses Sarvam).

The server runs remotely and CANNOT read or write files on the user's machine:
- Any `*_path` / `paths` argument takes an `upload://…` ref or a public https URL, never a local path.
- To use a local file: call `sarvam_tools_upload_file`, PUT the bytes to its `upload_url` (e.g. with \
the returned curl command), then pass its `file_ref`.
- Small files can also go through `*_base64` parameters where a tool offers them.
- Generated audio/files come back as short-lived `download_url` links (about 1 hour). Give the link \
to the user or download it (e.g. `curl -o out.wav '<download_url>'`).
"""


def _rate_limit_client_id(context: MiddlewareContext) -> str:
    """Rate-limit per API key (hashed), falling back to client IP."""
    from fastmcp.server.dependencies import get_http_request

    from sarvam_mcp.hosted.auth import api_key_from_request
    from sarvam_mcp.hosted.store import owner_hash

    try:
        request = get_http_request()
    except RuntimeError:
        return "global"
    key = api_key_from_request(request)
    if key:
        return "key:" + owner_hash(key)[:16]
    client = request.client.host if request.client else "unknown"
    return "ip:" + client


class ToolCallRateLimit(RateLimitingMiddleware):
    """Per-API-key token bucket on ``tools/call`` only.

    Protocol chatter (initialize, tools/list, pings) is free: counting it made a
    burst of new sessions exhaust the bucket on handshakes alone, so every
    session then failed.
    """

    async def on_request(self, context: MiddlewareContext, call_next):  # noqa: ANN001, ANN201
        if context.method != "tools/call":
            return await call_next(context)
        try:
            return await super().on_request(context, call_next)
        except RateLimitError as exc:
            raise RateLimitError(
                "Rate limit exceeded on the hosted Sarvam MCP server for this API key "
                f"({self.max_requests_per_second:g} tool calls/s, burst {self.burst_capacity}). "
                "Wait a few seconds and retry, or run calls sequentially."
            ) from exc


def build_hosted_server(settings: HostedSettings):  # noqa: ANN201 — FastMCP
    import os

    from sarvam_mcp.hosted import tools as hosted_tools
    from sarvam_mcp.hosted.store import get_store
    from sarvam_mcp.server import build_server

    enable_hosted(settings)
    mcp = build_server(instructions=INSTRUCTIONS)

    # Local-machine tools make no sense (or are unsafe) on a shared server:
    # set_api_key would write one user's key to the server's disk for everyone,
    # and upgrade would pip-install into the server's environment.
    # text_analytics is a stub for an API Sarvam removed; it only ever errors, so
    # on a fresh surface it just wastes the agent's context.
    mcp.disable(
        names={"sarvam_tools_set_api_key", "sarvam_tools_upgrade", "sarvam_tools_text_analytics"}
    )
    hosted_tools.register(mcp)

    rps = float(os.environ.get("SARVAM_MCP_RATE_LIMIT_RPS", "10"))
    burst = int(os.environ.get("SARVAM_MCP_RATE_LIMIT_BURST", "60"))
    if rps > 0:
        mcp.add_middleware(
            ToolCallRateLimit(
                max_requests_per_second=rps,
                burst_capacity=burst,
                get_client_id=_rate_limit_client_id,
            )
        )

    store = get_store()

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> Response:
        from sarvam_mcp import __version__

        return JSONResponse({"status": "ok", "version": __version__})

    @mcp.custom_route("/files/{token}/{name}", methods=["GET"])
    async def download(request: Request) -> Response:
        file_id = store.verify("download", request.path_params["token"])
        f = store.get(file_id) if file_id else None
        if f is None or f.kind != "output" or not f.path.is_file():
            return JSONResponse({"error": "Link not found or expired."}, status_code=404)
        return FileResponse(
            f.path,
            media_type=f.mime_type,
            filename=f.filename,
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )

    @mcp.custom_route("/uploads/{token}", methods=["PUT", "POST"])
    async def upload(request: Request) -> Response:
        file_id = store.verify("upload", request.path_params["token"])
        if file_id is None:
            return JSONResponse({"error": "Upload link not found or expired."}, status_code=404)
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > store.settings.max_upload_bytes:
            return JSONResponse(
                {"error": f"File exceeds the {store.settings.max_upload_bytes} byte limit."},
                status_code=413,
            )
        try:
            size = await store.receive_upload(file_id, request.stream())
        except FileNotFoundError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except FileExistsError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=413)
        return JSONResponse({"status": "uploaded", "file_ref": f"upload://{file_id}", "size": size})

    return mcp


def create_app(settings: HostedSettings | None = None):  # noqa: ANN201 — Starlette app
    """ASGI factory: the hosted MCP server as a Starlette app."""
    settings = settings or HostedSettings.from_env()
    mcp = build_hosted_server(settings)

    origins = list(settings.allowed_origins)
    if not origins:
        p = urlparse(settings.public_url)
        origins = [f"{p.scheme}://{p.netloc}"]

    return mcp.http_app(
        path=settings.mcp_path,
        # Stateless: any replica can serve any request; no sticky sessions.
        stateless_http=True,
        # MCP spec: servers MUST validate Origin (DNS rebinding). Host checks
        # are left to the ingress (k8s probes arrive with the pod IP as Host).
        host_origin_protection=True,
        allowed_hosts=list(settings.allowed_hosts) or ["*"],
        allowed_origins=origins,
        # Base64 inputs are capped at 25 MB decoded (~34 MB encoded).
        max_request_body_size=40 * 1024 * 1024,
    )


def run(settings: HostedSettings) -> None:
    import uvicorn

    app = create_app(settings)
    logger.info(
        "Hosted Sarvam MCP listening on %s:%s · MCP endpoint %s%s",
        settings.host,
        settings.port,
        settings.public_url,
        settings.mcp_path,
    )
    uvicorn.run(app, host=settings.host, port=settings.port, proxy_headers=True, forwarded_allow_ips="*")


__all__ = ["build_hosted_server", "create_app", "hosted_settings", "run"]
