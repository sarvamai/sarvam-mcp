"""Upgrade must not freeze the event loop; malformed keys must not be saved.

- `_run_upgrade` blocks in subprocess.run for up to 120s. Called inline it
  stalls every other tool call; it must run off-loop (asyncio.to_thread).
- The credentials file is line-based: a key containing '\\n' would inject
  a second `api_key=` line (later lines win on read).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from fastmcp import Client, FastMCP

from sarvam_mcp._registry import ServerContext
from sarvam_mcp.audio import build_sink
from sarvam_mcp.config import Config
from sarvam_mcp.http import SarvamClient
from sarvam_mcp.tools import auth, update
from sarvam_mcp.tools.update import UpdateInfo
from tests.tools.conftest import call_tool


@pytest.fixture
def creds_path(tmp_path, monkeypatch):
    path = tmp_path / ".sarvam" / "credentials"
    monkeypatch.setattr(auth, "CREDENTIALS_PATH", path)
    return path


def test_save_key_rejects_newline_injection(creds_path):
    with pytest.raises(ValueError, match="no whitespace"):
        auth._save_key("sk_abc\napi_key = sk_evil")
    assert not creds_path.exists()


def test_save_key_rejects_tab_and_space(creds_path):
    for bad in ("sk_ab\tcd", "sk_ab cd"):
        with pytest.raises(ValueError):
            auth._save_key(bad)
    assert not creds_path.exists()


async def test_set_api_key_tool_rejects_newline_key(make_server, creds_path):
    out = await call_tool(
        make_server(auth),
        "sarvam_tools_set_api_key",
        api_key="sk_abc\napi_key = sk_evil",
    )
    assert out["status"] == "invalid"
    assert not creds_path.exists()


async def test_set_api_key_tool_accepts_normal_key(make_server, creds_path):
    out = await call_tool(
        make_server(auth),
        "sarvam_tools_set_api_key",
        api_key="sk_valid-KEY_123",
    )
    assert out["status"] == "saved"
    assert "api_key = sk_valid-KEY_123" in creds_path.read_text(encoding="utf-8")


async def test_upgrade_does_not_block_event_loop(tmp_path, monkeypatch):
    def slow_upgrade():
        time.sleep(0.6)
        return True, "done"

    monkeypatch.setattr(update, "_run_upgrade", slow_upgrade)

    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncIterator[ServerContext]:
        client = SarvamClient("https://api.sarvam.ai")
        try:
            yield ServerContext(
                config=Config(base_path=tmp_path),
                client=client,
                audio_sink=build_sink("files", tmp_path),
                update_info=UpdateInfo(
                    current="0.3.2", latest="0.3.3", update_available=True
                ),
            )
        finally:
            await client.aclose()

    server = FastMCP("test", lifespan=lifespan)
    update.register(server)

    ticks = 0
    stopped = False

    async def ticker():
        nonlocal ticks
        while not stopped:
            ticks += 1
            await asyncio.sleep(0.05)

    async with Client(server) as client:
        tick_task = asyncio.create_task(ticker())
        try:
            result = await client.call_tool(
                "sarvam_tools_upgrade", {"confirm_upgrade": True}
            )
        finally:
            stopped = True
            await tick_task

    assert result.data["status"] == "upgraded"
    # 0.6s of subprocess work at a 50ms tick should advance ~12 ticks;
    # a blocked loop would advance 0-1.
    assert ticks >= 8, f"event loop stalled during upgrade (only {ticks} ticks)"
