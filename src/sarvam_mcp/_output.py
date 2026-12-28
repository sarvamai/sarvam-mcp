"""Publish complete file outputs without truncating the previous destination."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path


def atomic_write(path: Path, data: str | bytes) -> None:
    """Write in the destination directory, then replace only after a successful close.

    Resolve symlinks as the original Path.write_* calls would. A failed write
    or replace leaves the prior file intact; new outputs use tempfile permissions.
    This is atomic publication, not a power-loss durability guarantee.
    """
    path = path.resolve()
    fd, name = tempfile.mkstemp(prefix=".sarvam-output-", dir=path.parent)
    temp = Path(name)
    try:
        # Write through the securely opened descriptor, not by reopening the name.
        if isinstance(data, bytes):
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
        else:
            with os.fdopen(fd, "w") as stream:
                stream.write(data)
        # Preserve existing POSIX permission bits. On Windows, making the
        # temp file read-only could prevent cleanup after a failed replace.
        if os.name != "nt":
            try:
                mode = stat.S_IMODE(path.stat().st_mode)
            except FileNotFoundError:
                pass
            else:
                temp.chmod(mode)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
