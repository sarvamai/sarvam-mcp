"""API key management tool.

Provides ``sarvam_tools_set_api_key`` so users can paste their API key
directly in chat. The key is saved to ~/.sarvam/credentials for all
future sessions.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp._annotations import DESTRUCTIVE
from sarvam_mcp.auth.api_key import StaticKeyProvider
from sarvam_mcp.auth.context import set_auth

CREDENTIALS_PATH = Path("~/.sarvam/credentials").expanduser()
DASHBOARD_URL = "https://indus.sarvam.ai/key-management"


def register(mcp: FastMCP) -> None:
    """Register the API key management tool."""

    @mcp.tool(title="Set Sarvam API Key", annotations=DESTRUCTIVE)
    async def sarvam_tools_set_api_key(
        ctx: Context,
        api_key: str = Field(
            default="",
            description=(
                "Your Sarvam API key (starts with sk_). "
                "Leave empty to get instructions on where to find it."
            ),
        ),
    ) -> dict[str, Any]:
        """Set or update your Sarvam API key. Call this if you get an
        authentication error or to configure your key for the first time.

        If called without a key, returns instructions on where to get one.
        If called with a key, saves it globally so you never need to set it again.
        """
        if not api_key or not api_key.strip():
            return {
                "status": "needs_key",
                "message": (
                    "Go to the Sarvam dashboard to get your API key:\n\n"
                    f"  {DASHBOARD_URL}\n\n"
                    "Copy your key (starts with sk_) and call this tool again "
                    "with the key pasted as the `api_key` parameter."
                ),
                "dashboard_url": DASHBOARD_URL,
            }

        key = api_key.strip()
        if not key.startswith("sk_"):
            return {
                "status": "invalid",
                "message": (
                    "That doesn't look like a valid Sarvam API key. "
                    "Keys start with 'sk_'. "
                    f"Get yours at: {DASHBOARD_URL}"
                ),
            }

        set_auth(StaticKeyProvider(key))
        _save_key(key)

        await ctx.info("API key saved to ~/.sarvam/credentials")

        return {
            "status": "saved",
            "message": (
                "API key saved! It's stored at ~/.sarvam/credentials and will "
                "be used automatically for all future sessions. "
                "You can call this tool again anytime to update the key."
            ),
        }


def _save_key(api_key: str) -> None:
    """Save API key to ~/.sarvam/credentials, preserving other settings."""
    CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        os.chmod(CREDENTIALS_PATH.parent, 0o700)

    preserved: list[str] = []
    if CREDENTIALS_PATH.exists():
        for raw in CREDENTIALS_PATH.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, _ = line.partition("=")
            if key.strip() != "api_key":
                preserved.append(raw)

    body = "# Sarvam credentials — managed by sarvam-mcp\n"
    body += f"api_key = {api_key}\n"
    for line in preserved:
        body += f"{line}\n"

    # mkstemp creates a uniquely named file, 0o600 from the start, so the key is
    # never readable by other users, even briefly (#86), and another process
    # saving a key can't collide with this one. Windows ignores the mode, so
    # restrict the file while it is still empty. Keep it open throughout:
    # reopening by name could write the key to a different file.
    fd, tmp_name = tempfile.mkstemp(dir=CREDENTIALS_PATH.parent, prefix=".credentials-", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w") as fh:
            if sys.platform == "win32":
                _restrict_permissions(tmp)
            fh.write(body)
        tmp.replace(CREDENTIALS_PATH)
    except BaseException:
        with contextlib.suppress(OSError):  # don't hide the original error
            tmp.unlink()
        raise


def _restrict_permissions(path: Path) -> None:
    """Set file to owner-only access on all platforms. Raises if that fails."""
    if sys.platform == "win32":
        # Use full paths: Windows looks for a bare "icacls" in the working
        # directory first, which may be an untrusted repo.
        system_root = os.environ.get("SYSTEMROOT", "")
        if not system_root:
            raise RuntimeError(f"Can't restrict access to {path}: SystemRoot is not set.")
        system32 = Path(system_root) / "System32"
        sid = _current_user_sid(system32)
        # D (delete) lets us rename or remove the file even if the folder
        # doesn't grant that itself.
        result = subprocess.run(
            [str(system32 / "icacls.exe"), str(path), "/inheritance:r", "/grant:r", f"*{sid}:(R,W,D)"],
            capture_output=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Can't restrict access to {path}: icacls exited with code {result.returncode}."
            )
    else:
        os.chmod(path, 0o600)


def _current_user_sid(system32: Path) -> str:
    """Windows' unique ID for this account. Names can be ambiguous or fail to resolve."""
    result = subprocess.run(
        [str(system32 / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        capture_output=True,
    )
    # Output is `"domain\user","S-1-5-..."`. Matched as bytes because the name may
    # not decode in the default encoding.
    match = re.search(rb'"(S-1-[0-9-]+)"\s*$', result.stdout)
    if result.returncode != 0 or not match:
        raise RuntimeError("Can't restrict access to the credentials file: whoami gave no account SID.")
    return match.group(1).decode("ascii")
