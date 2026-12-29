"""Outputs are written atomically, so a failure leaves the previous file intact (issue #171 item 4)."""

import os
from pathlib import Path

import pytest

from sarvam_mcp.atomic import atomic_write_bytes, atomic_write_text
from sarvam_mcp.audio.sinks import FileSink


def test_atomic_write_replaces_the_file(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    target.write_text("old", encoding="utf-8")

    atomic_write_text(target, "new")

    assert target.read_text(encoding="utf-8") == "new"


def test_a_failed_write_keeps_the_previous_file(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "out.json"
    target.write_text("old", encoding="utf-8")

    def boom(_src, _dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)

    with pytest.raises(OSError):
        atomic_write_text(target, "new")

    assert target.read_text(encoding="utf-8") == "old"
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "out.json"]
    assert leftovers == []


def test_atomic_write_creates_missing_parent(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "dir" / "out.bin"

    atomic_write_bytes(target, b"\x00\x01")

    assert target.read_bytes() == b"\x00\x01"


async def test_file_sink_writes_atomically(tmp_path: Path, monkeypatch) -> None:
    sink = FileSink(tmp_path)
    await sink.store(b"first", filename="a.bin", mime_type="application/octet-stream")

    def boom(_src, _dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)

    with pytest.raises(OSError):
        await sink.store(b"second", filename="a.bin", mime_type="application/octet-stream")

    assert (tmp_path / "a.bin").read_bytes() == b"first"
