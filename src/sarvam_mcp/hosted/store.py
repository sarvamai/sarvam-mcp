"""Short-lived file store for hosted mode: user uploads + generated outputs.

Files live under ``store_dir/<file_id>/<filename>`` with a ``meta.json``
sidecar. Links are capability URLs: ``<file_id>.<expiry>.<hmac>``, so anyone
holding a link can use it until it expires, and nobody can forge one.

* **Download links** (``GET /files/<token>/<filename>``) are handed back by
  tools that produce audio/JSON, so the user can open them in a browser.
* **Upload links** (``PUT /uploads/<token>``) are minted by
  ``sarvam_tools_upload_file``. The resulting ``upload://<file_id>`` ref only
  resolves for the same API key that created it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from sarvam_mcp.hosted.settings import HostedSettings

UPLOAD_SCHEME = "upload://"
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def owner_hash(api_key: str) -> str:
    """Stable, non-reversible owner id for an API key (never store the key)."""
    return hashlib.sha256(api_key.encode()).hexdigest()


def safe_filename(name: str | None, default: str = "file.bin") -> str:
    """Strip any directory part and odd characters; keep the extension."""
    base = Path(name or "").name.strip()
    base = _SAFE_NAME_RE.sub("_", base).strip("._")
    return base[:120] or default


@dataclass(frozen=True)
class StoredFile:
    file_id: str
    path: Path
    filename: str
    mime_type: str
    kind: str  # "upload" | "output"
    owner: str
    expires_at: float
    uploaded: bool


class FileStore:
    """Directory-backed store with HMAC-signed, expiring links."""

    def __init__(self, settings: HostedSettings) -> None:
        self.settings = settings
        self.root = settings.store_dir
        self.root.mkdir(parents=True, exist_ok=True)

    # ---- signing ---------------------------------------------------------

    def _sig(self, purpose: str, file_id: str, exp: int) -> str:
        msg = f"{purpose}:{file_id}:{exp}".encode()
        digest = hmac.new(self.settings.signing_secret, msg, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest[:18]).decode().rstrip("=")

    def sign(self, purpose: str, file_id: str, exp: int) -> str:
        return f"{file_id}.{exp}.{self._sig(purpose, file_id, exp)}"

    def verify(self, purpose: str, token: str) -> str | None:
        """Return the file id if ``token`` is valid and unexpired, else None."""
        parts = token.split(".")
        if len(parts) != 3:
            return None
        file_id, exp_raw, sig = parts
        if not _ID_RE.match(file_id) or not exp_raw.isdigit():
            return None
        exp = int(exp_raw)
        if exp < time.time():
            return None
        if not hmac.compare_digest(sig, self._sig(purpose, file_id, exp)):
            return None
        return file_id

    # ---- metadata --------------------------------------------------------

    def _dir(self, file_id: str) -> Path:
        if not _ID_RE.match(file_id):
            raise ValueError("Invalid file id.")
        return self.root / file_id

    def _write_meta(self, file_id: str, meta: dict) -> None:
        d = self._dir(file_id)
        tmp = d / "meta.json.tmp"
        tmp.write_text(json.dumps(meta))
        tmp.replace(d / "meta.json")

    def get(self, file_id: str) -> StoredFile | None:
        try:
            d = self._dir(file_id)
            meta = json.loads((d / "meta.json").read_text())
        except (ValueError, OSError, json.JSONDecodeError):
            return None
        if meta["expires_at"] < time.time():
            return None
        return StoredFile(
            file_id=file_id,
            path=d / meta["filename"],
            filename=meta["filename"],
            mime_type=meta["mime_type"],
            kind=meta["kind"],
            owner=meta["owner"],
            expires_at=meta["expires_at"],
            uploaded=meta.get("uploaded", False),
        )

    # ---- outputs ---------------------------------------------------------

    def put_output(self, data: bytes, *, filename: str, mime_type: str, owner: str) -> StoredFile:
        file_id = secrets.token_urlsafe(18)
        name = safe_filename(filename)
        d = self._dir(file_id)
        d.mkdir(parents=True)
        (d / name).write_bytes(data)
        expires_at = time.time() + self.settings.file_ttl_seconds
        meta = {
            "filename": name,
            "mime_type": mime_type,
            "kind": "output",
            "owner": owner,
            "expires_at": expires_at,
            "uploaded": True,
            "size": len(data),
        }
        self._write_meta(file_id, meta)
        return self.get(file_id)  # type: ignore[return-value]

    def download_url(self, f: StoredFile) -> str:
        token = self.sign("download", f.file_id, int(f.expires_at))
        return f"{self.settings.public_url}/files/{token}/{quote(f.filename)}"

    # ---- uploads ---------------------------------------------------------

    def create_upload(self, *, filename: str, mime_type: str, owner: str) -> tuple[StoredFile, str]:
        """Reserve an upload slot. Returns (slot, signed upload URL)."""
        file_id = secrets.token_urlsafe(18)
        name = safe_filename(filename)
        self._dir(file_id).mkdir(parents=True)
        expires_at = time.time() + self.settings.file_ttl_seconds
        self._write_meta(
            file_id,
            {
                "filename": name,
                "mime_type": mime_type,
                "kind": "upload",
                "owner": owner,
                "expires_at": expires_at,
                "uploaded": False,
            },
        )
        f = self.get(file_id)
        assert f is not None
        token = self.sign("upload", file_id, int(expires_at))
        return f, f"{self.settings.public_url}/uploads/{token}"

    def mark_uploaded(self, file_id: str, size: int) -> None:
        meta = json.loads((self._dir(file_id) / "meta.json").read_text())
        meta["uploaded"] = True
        meta["size"] = size
        self._write_meta(file_id, meta)

    async def receive_upload(self, file_id: str, chunks) -> int:  # noqa: ANN001 — async iterator of bytes
        """Write an upload body into its slot. Single use; enforces the size cap."""
        f = self.get(file_id)
        if f is None or f.kind != "upload":
            raise FileNotFoundError("Upload slot not found or expired.")
        if f.uploaded:
            raise FileExistsError("This upload link was already used.")
        limit = self.settings.max_upload_bytes
        tmp = f.path.with_suffix(f.path.suffix + ".part")
        total = 0
        try:
            with tmp.open("wb") as fh:
                async for chunk in chunks:
                    total += len(chunk)
                    if total > limit:
                        raise ValueError(f"Upload exceeds the {limit} byte limit.")
                    fh.write(chunk)
            if total == 0:
                raise ValueError("Upload body was empty.")
            tmp.replace(f.path)
        finally:
            tmp.unlink(missing_ok=True)
        self.mark_uploaded(file_id, total)
        return total

    def resolve_upload_ref(self, ref: str, owner: str) -> StoredFile:
        """``upload://<id>`` → stored file, checking ownership + that bytes arrived."""
        file_id = ref[len(UPLOAD_SCHEME) :].strip("/")
        f = self.get(file_id) if _ID_RE.match(file_id) else None
        if f is None or f.kind != "upload" or not hmac.compare_digest(f.owner, owner):
            raise FileNotFoundError(
                f"{ref} not found or expired. Create a new one with sarvam_tools_upload_file."
            )
        if not f.uploaded:
            raise FileNotFoundError(
                f"Nothing has been uploaded to {ref} yet. PUT the file bytes to the upload_url "
                "returned by sarvam_tools_upload_file first."
            )
        return f

    # ---- housekeeping ----------------------------------------------------

    def sweep(self) -> int:
        """Delete expired entries. Returns how many were removed."""
        removed = 0
        now = time.time()
        for d in self.root.iterdir():
            if not d.is_dir():
                continue
            try:
                meta = json.loads((d / "meta.json").read_text())
                expired = meta["expires_at"] < now
            except (OSError, ValueError, KeyError):
                # Half-written slot: drop it once it is older than one TTL.
                expired = d.stat().st_mtime + self.settings.file_ttl_seconds < now
            if expired:
                shutil.rmtree(d, ignore_errors=True)
                removed += 1
        return removed


_store: FileStore | None = None


def get_store() -> FileStore:
    global _store
    if _store is None:
        from sarvam_mcp.hosted.settings import hosted_settings

        _store = FileStore(hosted_settings())
    return _store


def reset_store() -> None:
    """For tests."""
    global _store
    _store = None
