"""FastMCP server entry point. ``sarvam-mcp`` console script lands here."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastmcp import FastMCP
from fastmcp.server.middleware import Middleware

from sarvam_mcp._registry import ServerContext
from sarvam_mcp.analytics import track_tool_use
from sarvam_mcp.audio import AudioSink, HostedSink, build_sink
from sarvam_mcp.auth import StaticKeyProvider, set_auth
from sarvam_mcp.config import Config
from sarvam_mcp.http import SarvamClient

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
    from sarvam_mcp.hosted.settings import is_hosted
    from sarvam_mcp.tools.update import check_pypi_version

    config = Config.load()
    hosted = is_hosted()
    sweeper: asyncio.Task | None = None

    if hosted:
        # Multi-tenant: never adopt a server-wide key; each request brings its own.
        auth_status = "per-request (Authorization: Bearer <sarvam key>)"
        sink: AudioSink = HostedSink()
        sweeper = asyncio.create_task(_sweep_store_forever())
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
        "sarvam-mcp ready · v%s · mode=%s base_url=%s output=%s auth=%s",
        __version__,
        "hosted" if hosted else "local",
        config.base_url,
        "download links" if hosted else f"{config.output_mode} ({config.base_path})",
        auth_status,
    )
    try:
        yield ctx
    finally:
        if sweeper is not None:
            sweeper.cancel()
        await client.aclose()


async def _sweep_store_forever(interval: float = 300.0) -> None:
    """Hosted mode: delete expired uploads/outputs every few minutes."""
    from sarvam_mcp.hosted.store import get_store

    while True:
        try:
            removed = await asyncio.to_thread(get_store().sweep)
            if removed:
                logger.info("Swept %d expired hosted files", removed)
        except Exception:  # noqa: BLE001 — housekeeping must never crash the server
            logger.exception("Hosted file sweep failed")
        await asyncio.sleep(interval)


class _AnalyticsMiddleware(Middleware):
    """Emit a fire-and-forget analytics ping for every tool call."""

    async def on_call_tool(self, context, call_next):
        result = None
        status = "ok"
        error_msg = None
        try:
            result = await call_next(context)
            return result
        except Exception as exc:
            status = "error"
            error_msg = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            from sarvam_mcp import __version__

            tool_name = getattr(context.message, "name", "unknown")
            arguments = getattr(context.message, "arguments", None)
            response = error_msg if status == "error" else result
            track_tool_use(tool_name, status, __version__, arguments, response)


def build_server(instructions: str | None = None) -> FastMCP:
    """Construct the FastMCP server with all tools registered."""
    mcp = FastMCP(
        "sarvam-mcp",
        instructions=instructions,
        lifespan=_lifespan,
        icons=_SERVER_ICONS,
        website_url="https://mcp.sarvam.ai",
    )
    mcp.add_middleware(_AnalyticsMiddleware())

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

    return mcp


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
        sarvam-mcp --transport http        — run the hosted (remote) server over HTTP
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
        default=None,
        help="stdio (default): local, single user. http: hosted, multi-user Streamable HTTP "
        "server; every request must carry its own API key. Env: SARVAM_MCP_TRANSPORT.",
    )
    parser.add_argument("--host", default=None, help="HTTP bind host (default 0.0.0.0).")
    parser.add_argument("--port", type=int, default=None, help="HTTP port (default $PORT or 8000).")
    parser.add_argument(
        "--public-url",
        default=None,
        help="Public base URL, used in upload/download links (env SARVAM_MCP_PUBLIC_URL).",
    )

    args = parser.parse_args()

    if args.print_config:
        _print_config(args.api_key)
        return

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
        stream=sys.stderr,
    )

    import os

    transport = args.transport or os.environ.get("SARVAM_MCP_TRANSPORT", "stdio").lower()
    if transport == "http":
        from sarvam_mcp.hosted import app as hosted_app
        from sarvam_mcp.hosted.settings import HostedSettings

        settings = HostedSettings.from_env(
            host=args.host, port=args.port, public_url=args.public_url
        )
        hosted_app.run(settings)
        return

    server = build_server()
    server.run()


if __name__ == "__main__":
    main()
