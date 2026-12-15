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


def test_concurrent_upgrade_is_serialized(monkeypatch):
    import threading

    entered = threading.Event()
    release = threading.Event()

    def fake_upgrade():
        entered.set()
        assert release.wait(timeout=10)
        return True, "done"

    monkeypatch.setattr(update, "_run_upgrade", fake_upgrade)
    results: list[tuple[bool, str]] = []
    worker = threading.Thread(target=lambda: results.append(update._run_upgrade_guarded()))
    worker.start()
    try:
        assert entered.wait(timeout=5)
        ok, output = update._run_upgrade_guarded()
        assert ok is False
        assert "already in progress" in output
    finally:
        release.set()
        worker.join(timeout=5)
    assert results == [(True, "done")]
    # Lock is free again after the worker finishes.
    assert update._run_upgrade_guarded()[0] is True


def test_windows_acl_failure_aborts_save_and_cleans_up(tmp_path, monkeypatch):
    import subprocess
    import sys

    monkeypatch.setattr(auth, "CREDENTIALS_PATH", tmp_path / ".sarvam" / "credentials")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("USERNAME", "someone")

    def boom(*a, **kw):
        raise subprocess.CalledProcessError(5, "icacls")

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(subprocess.CalledProcessError):
        auth._save_key("sk_valid-KEY_123")
    assert not auth.CREDENTIALS_PATH.exists()
    assert list(auth.CREDENTIALS_PATH.parent.glob(".credentials-*.tmp")) == []


def test_windows_acl_launch_failure_aborts_save(tmp_path, monkeypatch):
    import subprocess
    import sys

    monkeypatch.setattr(auth, "CREDENTIALS_PATH", tmp_path / ".sarvam" / "credentials")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("USERNAME", "someone")

    def boom(*a, **kw):
        raise OSError("icacls not found")

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(OSError, match="icacls not found"):
        auth._save_key("sk_valid-KEY_123")
    assert not auth.CREDENTIALS_PATH.exists()
    assert list(auth.CREDENTIALS_PATH.parent.glob(".credentials-*.tmp")) == []


async def test_set_api_key_save_failure_is_structured_and_not_applied(make_server, monkeypatch):
    adopted = []
    monkeypatch.setattr(auth, "set_auth", lambda provider: adopted.append(provider))

    def boom(_key):
        raise OSError("icacls timed out")

    monkeypatch.setattr(auth, "_save_key", boom)
    out = await call_tool(
        make_server(auth), "sarvam_tools_set_api_key", api_key="sk_valid-KEY_123"
    )
    assert out["status"] == "save_failed"
    assert "HAS NOT been applied" in out["message"] or "NOT been applied" in out["message"]
    assert adopted == []  # session key unchanged when the save fails


async def test_upgrade_in_progress_has_distinct_status(tmp_path, monkeypatch):
    monkeypatch.setattr(
        update,
        "_run_upgrade_guarded",
        lambda: (False, update.UPGRADE_IN_PROGRESS_MESSAGE),
    )

    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncIterator[ServerContext]:
        client = SarvamClient("https://api.sarvam.ai")
        try:
            yield ServerContext(
                config=Config(base_path=tmp_path),
                client=client,
                audio_sink=build_sink("files", tmp_path),
                update_info=UpdateInfo(current="0.3.2", latest="0.3.3", update_available=True),
            )
        finally:
            await client.aclose()

    server = FastMCP("test", lifespan=lifespan)
    update.register(server)
    async with Client(server) as client:
        result = await client.call_tool("sarvam_tools_upgrade", {"confirm_upgrade": True})
    assert result.data["status"] == "upgrade_in_progress"
    assert "Do not start another installer" in result.data["message"]
