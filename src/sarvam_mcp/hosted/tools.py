"""Tools that only exist on the hosted server."""

from __future__ import annotations

import mimetypes
from typing import Any

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp.hosted.store import get_store, owner_hash, safe_filename
from sarvam_mcp.tools._common import ready_ctx


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="sarvam_tools_upload_file",
        description=(
            "Hosted server only. Get a one-time upload link for a file on the user's machine "
            "(audio, PDF/image, JSON string table…), because the hosted server cannot read "
            "local paths.\n\n"
            "Steps: (1) call this with the file's name; (2) upload the bytes with the returned "
            "`curl` command (or any HTTP PUT to `upload_url`); (3) pass the returned `file_ref` "
            "(`upload://…`) as the path argument of another tool, e.g. `audio_path`, "
            "`document_path`, `media_path`, `source_path` or an entry in `paths`.\n\n"
            "The ref only works with the same API key and expires after `expires_in_seconds`. "
            "If the file is already at a public https URL, skip this and pass the URL instead."
        ),
    )
    async def sarvam_tools_upload_file(
        ctx: Context,
        filename: str = Field(
            description="Name of the file including extension, e.g. 'meeting.wav' or 'report.pdf'."
        ),
        mime_type: str | None = Field(
            default=None, description="Optional MIME type. Guessed from the extension if omitted."
        ),
    ) -> dict[str, Any]:
        await ready_ctx(ctx)  # requires an API key; binds the upload to it
        from sarvam_mcp.hosted.auth import current_request_api_key

        store = get_store()
        name = safe_filename(filename)
        mime = mime_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        slot, upload_url = store.create_upload(
            filename=name, mime_type=mime, owner=owner_hash(current_request_api_key() or "")
        )
        return {
            "file_ref": f"upload://{slot.file_id}",
            "upload_url": upload_url,
            "method": "PUT",
            "curl": f"curl -sS -X PUT --upload-file '<path/to/{name}>' '{upload_url}'",
            "max_bytes": store.settings.max_upload_bytes,
            "expires_in_seconds": store.settings.file_ttl_seconds,
            "next_step": (
                "Upload the file to upload_url, then pass file_ref as the file/path argument of "
                "the tool you want to run."
            ),
        }
