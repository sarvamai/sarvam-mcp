"""Stored error bodies are capped, and the vision job id is reported early (#171)."""

from __future__ import annotations

import pytest

from sarvam_mcp.http import SarvamAPIError, SarvamClient
from sarvam_mcp.http.client import MAX_ERROR_BODY_CHARS
from sarvam_mcp.tools import vision

LONG_BODY = "x" * 5000


@pytest.fixture
async def client():
    c = SarvamClient("https://api.sarvam.ai")
    yield c
    await c.aclose()


async def test_blob_upload_error_body_is_capped(client, httpx_mock):
    httpx_mock.add_response(
        method="PUT",
        url="https://blob.example.test/upload?sig=1",
        status_code=403,
        text=LONG_BODY,
    )

    with pytest.raises(SarvamAPIError) as exc_info:
        await client.put_blob("https://blob.example.test/upload?sig=1", b"data")

    assert len(exc_info.value.body or "") == MAX_ERROR_BODY_CHARS


async def test_request_error_body_is_capped(client, httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        status_code=400,
        text=LONG_BODY,
    )

    with pytest.raises(SarvamAPIError) as exc_info:
        await client.post_json("/translate", json_body={"input": "x"})

    assert len(exc_info.value.body or "") == MAX_ERROR_BODY_CHARS


class _FakeCtx:
    def __init__(self) -> None:
        self.info_calls: list[str] = []

    async def info(self, message: str) -> None:
        self.info_calls.append(message)

    async def report_progress(self, *_args, **_kwargs) -> None:
        return None


async def test_poll_job_reports_the_job_id_before_polling(monkeypatch):
    class _FakeClient:
        async def get_json(self, _path):
            return {"status": "completed"}, None

    class _Metrics:
        def merge(self, _call):
            return None

    ctx = _FakeCtx()
    status = await vision._poll_job(ctx, type("SC", (), {"client": _FakeClient()})(), "job_xyz", _Metrics())

    assert status == {"status": "completed"}
    assert any("job_xyz" in message for message in ctx.info_calls)
