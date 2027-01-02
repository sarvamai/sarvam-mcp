"""Presigned PUTs stream files from disk instead of read_bytes() into RAM.

Vision's large-file path only runs above 90 MiB (up to 512 MiB documented);
dubbing uploads whole videos. `put_blob`/`put_external` accept a Path or an
open binary file and must send identical bytes without the caller loading
the file first.
"""

from __future__ import annotations

import pytest

from sarvam_mcp.http import SarvamClient


@pytest.fixture
async def client():
    c = SarvamClient("https://api.sarvam.ai")
    yield c
    await c.aclose()


async def test_put_external_streams_path(client, httpx_mock, tmp_path):
    payload = tmp_path / "big.bin"
    payload.write_bytes(b"streamed-bytes" * 1000)
    httpx_mock.add_response(method="PUT", url="https://blob.test/x", status_code=201)

    await client.put_external(
        "https://blob.test/x", payload, headers={"Content-Type": "application/octet-stream"}
    )

    request = httpx_mock.get_request()
    assert request.content == b"streamed-bytes" * 1000
    # Path inputs are opened/closed by the client; the file is untouched.
    assert payload.read_bytes() == b"streamed-bytes" * 1000


async def test_put_external_accepts_caller_owned_file_object(client, httpx_mock, tmp_path):
    payload = tmp_path / "big.bin"
    payload.write_bytes(b"caller-owned")
    httpx_mock.add_response(method="PUT", url="https://blob.test/x", status_code=201)

    with payload.open("rb") as fh:
        await client.put_external(
            "https://blob.test/x", fh, headers={"Content-Type": "application/octet-stream"}
        )
        # Caller keeps ownership: the client must not close the handle.
        assert not fh.closed

    assert httpx_mock.get_request().content == b"caller-owned"


async def test_put_blob_streams_path(client, httpx_mock, tmp_path):
    payload = tmp_path / "a.wav"
    payload.write_bytes(b"RIFF-streamed")
    httpx_mock.add_response(method="PUT", url="https://blob.test/x", status_code=201)

    metrics = await client.put_blob("https://blob.test/x", payload)

    assert metrics.status_code == 201
    assert httpx_mock.get_request().content == b"RIFF-streamed"


async def test_put_external_bytes_still_work(client, httpx_mock):
    httpx_mock.add_response(method="PUT", url="https://blob.test/x", status_code=201)
    await client.put_external("https://blob.test/x", b"raw-bytes", headers={})
    assert httpx_mock.get_request().content == b"raw-bytes"
