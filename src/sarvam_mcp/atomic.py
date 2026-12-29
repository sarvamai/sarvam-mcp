"""Atomic file writes.

Writing straight to the destination truncates any previous good file, so a crash,
a cancellation or a full disk mid-write leaves a corrupt file in its place. These
helpers write to a temporary file in the same directory and ``os.replace`` it in,
which is atomic on POSIX and on Windows.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` so readers only ever see the old or the new file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Text counterpart of :func:`atomic_write_bytes`."""
    atomic_write_bytes(path, text.encode(encoding))
