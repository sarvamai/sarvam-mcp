"""Realtime STT sender/receiver task-coordination regressions."""

from __future__ import annotations

import asyncio
import json
import wave
from contextlib import asynccontextmanager

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.http import SarvamClient
from sarvam_mcp.tools import stt
from tests.tools.conftest import call_tool


def _make_wav(tmp_path):
    wav_path = tmp_path / "tone.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * 1600)
    return str(wav_path)


def _install_ws(monkeypatch, ws):
    @asynccontextmanager
    async def fake_stream_ws(self, url, *, scope=None):
        yield ws

    monkeypatch.setattr(SarvamClient, "stream_ws", fake_stream_ws)


class BlockedRecvFailingSendWS:
    """Sender raises immediately; recv stays pending until cancelled."""

    def __init__(self):
        self.close_calls = 0
        self.recv_started = asyncio.Event()

    async def send(self, data):
        raise RuntimeError("send failed")

    async def recv(self):
        self.recv_started.set()
        await asyncio.Event().wait()

    async def close(self):
        self.close_calls += 1
        raise RuntimeError("close exploded")


async def test_sender_failure_propagates_before_recv_watchdog(make_server, monkeypatch, tmp_path):
    ws = BlockedRecvFailingSendWS()
    _install_ws(monkeypatch, ws)
    server = make_server(stt)

    task = asyncio.create_task(call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)))
    done, _ = await asyncio.wait({task}, timeout=1.0)
    try:
        assert task in done, "sender failure did not reach the caller before the watchdog"
        with pytest.raises(ToolError, match="send failed"):
            task.result()
        await ws.recv_started.wait()
        assert ws.close_calls == 0
    finally:
        if not task.done():
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task


class ConcurrentFailureWS:
    """Sender and receiver fail via a deterministic barrier."""

    def __init__(self):
        self.send_failed = asyncio.Event()

    async def send(self, data):
        self.send_failed.set()
        raise RuntimeError("send failed")

    async def recv(self):
        await self.send_failed.wait()
        raise RuntimeError("recv failed")


async def test_concurrent_sender_and_receiver_failures_preserve_meaningful_error(
    make_server, monkeypatch, tmp_path
):
    _install_ws(monkeypatch, ConcurrentFailureWS())
    server = make_server(stt)
    with pytest.raises(ToolError, match="send failed|recv failed"):
        await asyncio.wait_for(
            call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)),
            timeout=1.0,
        )


class BlockingTasksWS:
    """Both directions stay active until cancelled."""

    def __init__(self):
        self.sender_started = asyncio.Event()
        self.receiver_started = asyncio.Event()
        self.sender_cancelled = asyncio.Event()
        self.receiver_cancelled = asyncio.Event()

    async def send(self, data):
        self.sender_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.sender_cancelled.set()
            raise

    async def recv(self):
        self.receiver_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.receiver_cancelled.set()
            raise


async def test_mcp_cancellation_preserves_cancellation_and_cleans_tasks(make_server, monkeypatch, tmp_path):
    ws = BlockingTasksWS()
    _install_ws(monkeypatch, ws)
    server = make_server(stt)

    task = asyncio.create_task(call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)))
    await ws.sender_started.wait()
    await ws.receiver_started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert ws.sender_cancelled.is_set()
    assert ws.receiver_cancelled.is_set()


class EarlySessionEndWS:
    """Receiver terminates before the sender finishes; sender must be cancelled."""

    def __init__(self):
        self.sender_started = asyncio.Event()
        self.sender_cancelled = asyncio.Event()

    async def send(self, data):
        self.sender_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.sender_cancelled.set()
            raise

    async def recv(self):
        await self.sender_started.wait()
        return json.dumps({"event": "session.end"})


async def test_receiver_termination_cancels_sender(make_server, monkeypatch, tmp_path):
    ws = EarlySessionEndWS()
    _install_ws(monkeypatch, ws)
    server = make_server(stt)
    out = await asyncio.wait_for(
        call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)),
        timeout=1.0,
    )
    assert out["transcript"] == ""
    assert ws.sender_cancelled.is_set()


class SuccessfulSenderWS:
    """Sender completes normally; receiver waits for it before streaming finals."""

    def __init__(self):
        self.sent = []
        self.send_done = asyncio.Event()
        self.frames = [
            json.dumps({"event": "transcript.final", "text": "hello"}),
            json.dumps({"event": "session.end"}),
        ]

    async def send(self, data):
        self.sent.append(json.loads(data)["event"])
        if data == json.dumps({"event": "end"}):
            self.send_done.set()

    async def recv(self):
        await self.send_done.wait()
        return self.frames.pop(0)


async def test_sender_success_does_not_end_transcription(make_server, monkeypatch, tmp_path):
    ws = SuccessfulSenderWS()
    _install_ws(monkeypatch, ws)
    server = make_server(stt)
    out = await asyncio.wait_for(
        call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)),
        timeout=1.0,
    )
    assert ws.sent[-2:] == ["flush", "end"]
    assert out["transcript"] == "hello"


class ServerErrorWS:
    """Server emits a fatal error while the sender is still active."""

    def __init__(self):
        self.sender_started = asyncio.Event()
        self.sender_cancelled = asyncio.Event()

    async def send(self, data):
        self.sender_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.sender_cancelled.set()
            raise

    async def recv(self):
        await self.sender_started.wait()
        return json.dumps({"event": "error", "is_fatal": True, "message": "bad model"})


async def test_server_error_during_audio_transmission(make_server, monkeypatch, tmp_path):
    ws = ServerErrorWS()
    _install_ws(monkeypatch, ws)
    server = make_server(stt)
    with pytest.raises(ToolError, match="Realtime STT error: bad model"):
        await asyncio.wait_for(
            call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)),
            timeout=1.0,
        )
    assert ws.sender_cancelled.is_set()


class SessionEndWithSenderFailureWS:
    """Sender failure and session.end become ready together."""

    def __init__(self):
        self.sender_failed = asyncio.Event()

    async def send(self, data):
        self.sender_failed.set()
        raise RuntimeError("send failed")

    async def recv(self):
        await self.sender_failed.wait()
        await asyncio.sleep(0)  # let failure_task become ready in the same turn
        return json.dumps({"event": "session.end"})


async def test_sender_failure_not_masked_by_simultaneous_session_end(make_server, monkeypatch, tmp_path):
    _install_ws(monkeypatch, SessionEndWithSenderFailureWS())
    server = make_server(stt)
    with pytest.raises(ToolError, match="send failed"):
        await asyncio.wait_for(
            call_tool(server, "sarvam_tools_stt_realtime", audio_path=_make_wav(tmp_path)),
            timeout=1.0,
        )
