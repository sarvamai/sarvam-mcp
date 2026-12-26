"""Regression tests for rewinding seekable multipart uploads on retry."""

from __future__ import annotations

import io
from unittest.mock import patch

import httpx

from sarvam_mcp.http.client import SarvamClient


async def test_post_multipart_rewinds_seekable_file_on_retry():
    seen_bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(request.read())
        if len(seen_bodies) == 1:
            return httpx.Response(503, json={"error": {"message": "temporary outage"}})
        return httpx.Response(200, json={"transcript": "ok"})

    client = SarvamClient("https://api.sarvam.ai")
    client._client = httpx.AsyncClient(
        base_url="https://api.sarvam.ai",
        transport=httpx.MockTransport(handler),
    )

    try:
        buf = io.BytesIO(b"RIFF-test-audio-bytes")
        with patch("sarvam_mcp.http.retry.asyncio.sleep", return_value=None):
            body, _ = await client.post_multipart(
                "/speech-to-text",
                files={"file": ("clip.wav", buf, "audio/wav")},
            )
    finally:
        await client.aclose()

    assert body == {"transcript": "ok"}
    assert len(seen_bodies) == 2
    assert b"RIFF-test-audio-bytes" in seen_bodies[0]
    assert b"RIFF-test-audio-bytes" in seen_bodies[1]
