"""Regression tests for interrupted output writes (#171, item 4)."""

from __future__ import annotations

import errno
import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastmcp.exceptions import ToolError

from sarvam_mcp.audio import FileSink
from sarvam_mcp.tools import embeddings
from sarvam_mcp.workflows import localize
from tests.tools.conftest import call_tool


@pytest.fixture
def interrupted_write(monkeypatch):
    """Simulate a genuine partial write, followed by ENOSPC."""

    def install(target: Path, *, binary: bool = False):
        method = "write_bytes" if binary else "write_text"
        original = getattr(Path, method)

        def fail(path, data, *args, **kwargs):
            if path == target or path.name.startswith(".sarvam-output-"):
                original(path, data[:1], *args, **kwargs)
                raise OSError(errno.ENOSPC, "simulated output interruption")
            return original(path, data, *args, **kwargs)

        monkeypatch.setattr(Path, method, fail)
        fdopen = os.fdopen

        @contextmanager
        def fail_fdopen(fd, mode, *args, **kwargs):
            with fdopen(fd, mode, *args, **kwargs) as stream:
                if mode == ("wb" if binary else "w"):

                    class FailedWriter:
                        def write(self, data):
                            stream.write(data[:1])
                            stream.flush()
                            raise OSError(errno.ENOSPC, "simulated output interruption")

                    yield FailedWriter()
                else:
                    yield stream

        monkeypatch.setattr(os, "fdopen", fail_fdopen)

    return install


@pytest.mark.parametrize("existing", [True, False])
async def test_audio_write_failure_preserves_destination(tmp_path, interrupted_write, existing):
    target = tmp_path / "audio.wav"
    if existing:
        target.write_bytes(b"previous good audio")
    interrupted_write(target, binary=True)
    with pytest.raises(OSError, match="simulated output interruption"):
        await FileSink(tmp_path).store(b"new audio", filename=target.name, mime_type="audio/wav")
    if existing:
        assert target.read_bytes() == b"previous good audio"
        assert list(tmp_path.iterdir()) == [target]
    else:
        assert not target.exists()
        assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("suffix,source", [(".json", '{"n": 1}'), (".txt", "# comment\n")])
async def test_localize_write_failure_preserves_destination(
    make_server, tmp_path, interrupted_write, suffix, source
):
    src = tmp_path / ("source" + suffix)
    src.write_text(source)
    target = tmp_path / ("translated" + suffix)
    target.write_text("previous good output")
    interrupted_write(target)
    with pytest.raises(ToolError, match="simulated output interruption"):
        await call_tool(
            make_server(localize),
            "sarvam_tools_localize",
            source_path=str(src),
            target_language_code="hi-IN",
            output_path=str(target),
        )
    assert target.read_text() == "previous good output"
    assert sorted(tmp_path.iterdir()) == sorted([src, target])


async def test_embedding_write_failure_preserves_destination(
    make_server, httpx_mock, tmp_path, monkeypatch, interrupted_write
):
    monkeypatch.setattr(embeddings, "uuid", SimpleNamespace(uuid4=lambda: SimpleNamespace(hex="deadbeef")))
    target = tmp_path / "sarvam-embeddings-deadbeef.json"
    target.write_text('{"previous": true}')
    interrupted_write(target)
    httpx_mock.add_response(
        url="https://api.sarvam.ai/v2/embeddings",
        json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]},
    )
    with pytest.raises(ToolError, match="simulated output interruption"):
        await call_tool(make_server(embeddings), "sarvam_tools_embed", input="hello")
    assert target.read_text() == '{"previous": true}'
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("data", [b"new contents", "नमस्ते\n"])
def test_successful_replace_and_replace_failure(tmp_path, monkeypatch, data):
    from sarvam_mcp._output import atomic_write

    target = tmp_path / "out"
    target.write_bytes(b"old contents")
    target.chmod(0o640)
    atomic_write(target, data)
    if isinstance(data, bytes):
        assert target.read_bytes() == data
    else:
        assert target.read_text() == data
    if os.name != "nt":
        assert target.stat().st_mode & 0o777 == 0o640
    previous = target.read_bytes()

    def reject_replace(path, other):
        assert Path(other) == target
        assert target.read_bytes() == previous
        raise OSError(errno.EACCES, "simulated replace failure")

    monkeypatch.setattr(Path, "replace", reject_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        atomic_write(target, b"would overwrite")
    assert target.read_bytes() == previous
    assert list(tmp_path.iterdir()) == [target]


def test_new_output_is_complete_and_temp_is_removed(tmp_path):
    from sarvam_mcp._output import atomic_write

    target = tmp_path / "new"
    atomic_write(target, b"complete")
    assert target.read_bytes() == b"complete"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks may require privileges")
def test_write_through_existing_symlink(tmp_path):
    from sarvam_mcp._output import atomic_write

    target = tmp_path / "out"
    target.write_bytes(b"old")
    link = tmp_path / "link"
    link.symlink_to(target)
    atomic_write(link, b"new")
    assert link.is_symlink()
    assert target.read_bytes() == b"new"
    assert set(tmp_path.iterdir()) == {link, target}
