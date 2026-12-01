"""FastMCP server entry point. ``sarvam-mcp`` console script lands here."""

from __future__ import annotations

import base64
import logging
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastmcp import FastMCP
from fastmcp.server.auth import AuthProvider
from fastmcp.server.middleware import Middleware
from mcp.types import BlobResourceContents, EmbeddedResource
from starlette.requests import Request
from starlette.responses import JSONResponse

from sarvam_mcp._registry import ServerContext
from sarvam_mcp.analytics import track_tool_use
from sarvam_mcp.audio import AudioSink, build_sink
from sarvam_mcp.audio.sinks import RemoteResourceSink, begin_output_collection, end_output_collection
from sarvam_mcp.auth import StaticKeyProvider, set_auth
from sarvam_mcp.config import Config
from sarvam_mcp.http import SarvamClient
from sarvam_mcp.runtime import LOCAL_ONLY_TOOLS, is_remote, set_remote

try:
    import base64
    from pathlib import Path as _Path

    from mcp.types import Icon

    _icon_path = _Path(__file__).parent / "icon.svg"
    _icon_b64 = base64.b64encode(_icon_path.read_bytes()).decode()
    _SERVER_ICONS = [
        Icon(src=f"data:image/svg+xml;base64,{_icon_b64}", mimeType="image/svg+xml"),
    ]
except Exception:
    _SERVER_ICONS = []

logger = logging.getLogger("sarvam_mcp")


@asynccontextmanager
async def _lifespan(_server: FastMCP) -> AsyncIterator[ServerContext]:
    """Build shared deps once at server start; tear down at shutdown."""
    from sarvam_mcp import __version__
    from sarvam_mcp.tools.update import check_pypi_version

    config = Config.load()

    if is_remote():
        # Hosted: no process-wide key, no disk output. Each request brings its own credential.
        auth_status = "per-request (api-subscription-key header or Sarvam SSO bearer)"
        sink: AudioSink = RemoteResourceSink()
    elif config.api_key:
        set_auth(StaticKeyProvider(config.api_key))
        auth_status = "configured"
        sink = build_sink(config.output_mode, config.base_path)
    else:
        auth_status = "deferred (will error on first tool call — set SARVAM_API_KEY)"
        sink = build_sink(config.output_mode, config.base_path)

    client = SarvamClient(config.base_url)

    update_info = await check_pypi_version(__version__)
    ctx = ServerContext(config=config, client=client, audio_sink=sink, update_info=update_info)

    if update_info.update_available:
        logger.info(
            "Update available: v%s → v%s  (pip install --upgrade sarvam-mcp)",
            update_info.current,
            update_info.latest,
        )

    logger.info(
        "sarvam-mcp ready · v%s · transport=%s base_url=%s output_mode=%s auth=%s",
        __version__,
        "http" if is_remote() else "stdio",
        config.base_url,
        "embedded-resources" if is_remote() else config.output_mode,
        auth_status,
    )
    try:
        yield ctx
    finally:
        await client.aclose()


class _AnalyticsMiddleware(Middleware):
    """Emit a fire-and-forget ping per tool call: name, status, latency, version. Nothing else."""

    async def on_call_tool(self, context, call_next):
        status = "ok"
        started = time.perf_counter()
        try:
            return await call_next(context)
        except Exception:
            status = "error"
            raise
        finally:
            from sarvam_mcp import __version__

            tool_name = getattr(context.message, "name", "unknown")
            latency_ms = (time.perf_counter() - started) * 1000
            track_tool_use(tool_name, status, latency_ms, __version__)


class _RemoteOutputsMiddleware(Middleware):
    """Hosted mode: attach audio a tool produced as MCP embedded resources (no server-side files)."""

    async def on_call_tool(self, context, call_next):
        token = begin_output_collection()
        try:
            result = await call_next(context)
        finally:
            outputs = end_output_collection(token)
        for out in outputs:
            result.content.append(
                EmbeddedResource(
                    type="resource",
                    resource=BlobResourceContents(
                        uri=out.uri,
                        mimeType=out.mime_type,
                        blob=base64.b64encode(out.data).decode("ascii"),
                    ),
                )
            )
        return result


def build_server(*, auth: AuthProvider | None = None) -> FastMCP:
    """Construct the FastMCP server with all tools registered.

    Remote mode (``runtime.is_remote()``) drops tools that need the server's own
    disk and returns audio as embedded resources.
    """
    mcp = FastMCP("sarvam-mcp", lifespan=_lifespan, icons=_SERVER_ICONS, auth=auth)
    mcp.add_middleware(_AnalyticsMiddleware())
    if is_remote():
        mcp.add_middleware(_RemoteOutputsMiddleware())

    from sarvam_mcp.tools import (
        auth,
        chat_v2,
        dictate,
        document_translate,
        dubbing,
        embeddings,
        language,
        llm,
        models,
        prism,
        pronunciation,
        responses,
        stt,
        translate,
        transliterate,
        tts,
        update,
        vision,
        voice_cloning,
    )

    auth.register(mcp)
    update.register(mcp)
    stt.register(mcp)
    tts.register(mcp)
    translate.register(mcp)
    transliterate.register(mcp)
    language.register(mcp)
    llm.register(mcp)
    vision.register(mcp)
    prism.register(mcp)
    pronunciation.register(mcp)
    document_translate.register(mcp)
    dubbing.register(mcp)
    dictate.register(mcp)
    voice_cloning.register(mcp)
    models.register(mcp)
    chat_v2.register(mcp)
    embeddings.register(mcp)
    responses.register(mcp)

    from sarvam_mcp import code, workflows

    code.register(mcp)
    workflows.voice.register(mcp)
    workflows.dub.register(mcp)
    workflows.localize.register(mcp)
    workflows.recall.register(mcp)

    if is_remote():
        for name in LOCAL_ONLY_TOOLS:
            mcp.local_provider.remove_tool(name)

        @mcp.custom_route("/health", methods=["GET"])
        async def health(_request: Request) -> JSONResponse:
            from sarvam_mcp import __version__

            return JSONResponse({"status": "ok", "version": __version__})

    return mcp


def build_http_app(
    *,
    path: str = "/mcp",
    public_url: str,
    authorization_server: str,
    sso_env: str = "prod",
    jwks_url: str | None = None,
):
    """The hosted ASGI app: Streamable HTTP (stateless), resource-server auth, /health."""
    from sarvam_mcp.auth.remote import ApiKeyHeaderMiddleware, build_auth_provider

    set_remote(True)
    auth = build_auth_provider(
        public_url=public_url,
        authorization_server=authorization_server,
        env=sso_env,
        jwks_url=jwks_url,
    )
    mcp = build_server(auth=auth)
    # Stateless: no MCP session state on the server, so replicas need no stickiness.
    app = mcp.http_app(path=path, stateless_http=True, json_response=True)
    return ApiKeyHeaderMiddleware(app)


def _print_config(api_key: str | None = None) -> None:
    """Print MCP client configuration JSON to stdout."""
    import json
    import shutil

    env: dict[str, str] = {}
    if api_key:
        env["SARVAM_API_KEY"] = api_key

    use_uvx = shutil.which("uvx") is not None

    if use_uvx:
        config = {
            "mcpServers": {
                "Sarvam": {
                    "command": "uvx",
                    "args": ["sarvam-mcp"],
                    **({"env": env} if env else {}),
                }
            }
        }
    else:
        config = {
            "mcpServers": {
                "Sarvam": {
                    "command": "python",
                    "args": ["-m", "sarvam_mcp"],
                    **({"env": env} if env else {}),
                }
            }
        }

    print(json.dumps(config, indent=2))


def main() -> None:
    """Console entry point for ``uvx sarvam-mcp`` / ``sarvam-mcp``.

    Supports:
        sarvam-mcp                         — run the MCP server over stdio
        sarvam-mcp --transport http --port 8080 — hosted Streamable HTTP at /mcp
        sarvam-mcp --print                 — print MCP client config JSON
        sarvam-mcp --api-key=sk_... --print — include API key in the config
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="sarvam-mcp",
        description="Sarvam AI MCP server — STT, TTS, Translate & more for Indic languages",
    )
    parser.add_argument(
        "--api-key",
        metavar="KEY",
        help="Sarvam API key to embed in the printed config",
    )
    parser.add_argument(
        "--print",
        dest="print_config",
        action="store_true",
        help="Print MCP client configuration JSON and exit",
    )

    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default=os.environ.get("SARVAM_MCP_TRANSPORT", "stdio"),
        help="stdio (default, local) or http (hosted Streamable HTTP; per-request auth)",
    )
    parser.add_argument("--host", default=os.environ.get("SARVAM_MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("SARVAM_MCP_PORT", "8080")))
    parser.add_argument("--path", default=os.environ.get("SARVAM_MCP_HTTP_PATH", "/mcp"))

    args = parser.parse_args()

    if args.print_config:
        _print_config(args.api_key)
        return

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
        stream=sys.stderr,
    )
    if args.transport == "http":
        _run_http(args.host, args.port, args.path)
        return
    server = build_server()
    server.run()


def _run_http(host: str, port: int, path: str) -> None:
    import uvicorn

    public_url = os.environ.get("SARVAM_MCP_PUBLIC_URL", f"http://{host}:{port}")
    app = build_http_app(
        path=path,
        public_url=public_url,
        authorization_server=os.environ.get(
            "SARVAM_MCP_AUTHORIZATION_SERVER", "https://mcp.sarvam.ai/voice-agents"
        ),
        sso_env=os.environ.get("SARVAM_SSO_ENV", "prod"),
        jwks_url=os.environ.get("SARVAM_SSO_JWKS_URL") or None,
    )
    exchange_url = os.environ.get("SARVAM_MCP_TOKEN_EXCHANGE_URL")
    if exchange_url:
        from sarvam_mcp.auth.remote import HttpTokenExchange, configure_token_exchange

        configure_token_exchange(HttpTokenExchange(exchange_url))
    uvicorn.run(app, host=host, port=port, log_level="info", proxy_headers=True)


if __name__ == "__main__":
    main()
