"""SarvamClient tests — auth header propagation, error mapping, observability."""

from __future__ import annotations

import httpx
import pytest

from sarvam_mcp import __version__
from sarvam_mcp.http import (
    SarvamAPIError,
    SarvamAuthError,
    SarvamClient,
    SarvamConnectionError,
    SarvamRateLimitError,
)
from sarvam_mcp.http.errors import SarvamBadRequestError


@pytest.fixture
async def client():
    c = SarvamClient("https://api.sarvam.ai")
    yield c
    await c.aclose()


async def test_auth_header_is_attached(client, httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        json={"translated_text": "ok"},
        headers={"x-request-id": "req_123"},
    )

    payload, metrics = await client.post_json("/translate", json_body={"input": "hi"})

    request = httpx_mock.get_request()
    assert request.headers["api-subscription-key"] == "sk_test_key_for_unit_tests_abcd"
    assert payload == {"translated_text": "ok"}
    assert metrics.request_id == "req_123"
    assert metrics.status_code == 200


async def test_empty_json_success_body_returns_none(client, httpx_mock):
    # DELETE /voices/delete/{id} answers 200 with a JSON Content-Type and no body.
    httpx_mock.add_response(
        method="DELETE",
        url="https://api.sarvam.ai/voices/delete/svc-1",
        status_code=200,
        content=b"",
        headers={"content-type": "application/json"},
    )

    payload, metrics = await client.delete_json("/voices/delete/svc-1")

    assert payload is None
    assert metrics.status_code == 200


async def test_user_agent_reports_package_version(client, httpx_mock):
    # The outbound User-Agent must track the installed package version so
    # Sarvam's server-side telemetry attributes traffic to the right release.
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        json={"translated_text": "ok"},
    )

    await client.post_json("/translate", json_body={"input": "hi"})

    request = httpx_mock.get_request()
    assert request.headers["user-agent"] == f"sarvam-mcp/{__version__}"


async def test_401_maps_to_auth_error(client, httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        status_code=401,
        json={"error": "invalid token"},
    )
    with pytest.raises(SarvamAuthError) as exc_info:
        await client.post_json("/translate", json_body={"input": "x"})
    assert exc_info.value.status_code == 401


@pytest.fixture
def sleeps(monkeypatch):
    """Record retry back-off delays instead of sleeping."""
    from sarvam_mcp.http import retry

    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(retry.asyncio, "sleep", fake_sleep)
    return delays


async def test_429_maps_to_rate_limit_with_retry_after(client, httpx_mock, sleeps):
    for _ in range(3):  # retried, then surfaced
        httpx_mock.add_response(
            method="POST",
            url="https://api.sarvam.ai/translate",
            status_code=429,
            headers={"retry-after": "12.5"},
            json={"error": {"message": "Rate limit exceeded", "code": "rate_limit_exceeded_error"}},
        )
    with pytest.raises(SarvamRateLimitError) as exc_info:
        await client.post_json("/translate", json_body={"input": "x"})
    assert exc_info.value.retry_after == 12.5
    assert exc_info.value.code == "rate_limit_exceeded_error"
    assert "per-minute limit" in str(exc_info.value)
    assert len(sleeps) == 2 and all(d >= 12.5 for d in sleeps)  # Retry-After honoured


async def test_429_retries_then_succeeds(client, httpx_mock, sleeps):
    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/translate", status_code=429,
        json={"error": {"message": "busy", "code": "model_rate_limit_exceeded_error"}},
    )
    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/translate", json={"translated_text": "ok"}
    )
    payload, _ = await client.post_json("/translate", json_body={"input": "x"})
    assert payload == {"translated_text": "ok"} and len(sleeps) == 1


async def test_429_retry_after_is_capped(client, httpx_mock, sleeps):
    from sarvam_mcp.http.retry import MAX_RETRY_AFTER_SECONDS

    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/translate", status_code=429,
        headers={"retry-after": "600"}, json={"error": {"message": "x"}},
    )
    httpx_mock.add_response(method="POST", url="https://api.sarvam.ai/translate", json={})
    await client.post_json("/translate", json_body={"input": "x"})
    assert sleeps == [MAX_RETRY_AFTER_SECONDS]


@pytest.mark.parametrize("payload", [
    {"error": {"message": "Seat budget used", "code": "seat_budget_exhausted_error"}},
    {"error": {"message": "Seat budget used"}, "code": "seat_budget_exhausted_error"},
])
async def test_seat_budget_429_is_not_retried(client, httpx_mock, sleeps, payload):
    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/translate", status_code=429,
        json=payload,
    )
    with pytest.raises(SarvamRateLimitError, match="Top up"):
        await client.post_json("/translate", json_body={"input": "x"})
    assert sleeps == [] and len(httpx_mock.get_requests()) == 1


async def test_403_with_invalid_key_code_is_auth_error(client, httpx_mock):
    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/translate", status_code=403,
        json={"error": {"message": "Invalid API key", "code": "invalid_api_key_error"}},
    )
    with pytest.raises(SarvamAuthError):
        await client.post_json("/translate", json_body={"input": "x"})


async def test_403_tier_limit_is_forbidden_not_auth(client, httpx_mock):
    from sarvam_mcp.http import SarvamForbiddenError

    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/voices/create", status_code=403,
        json={"error": {"message": "Saved-voice limit reached", "code": "TIER_LIMIT_REACHED"}},
    )
    with pytest.raises(SarvamForbiddenError) as exc_info:
        await client.post_json("/voices/create", json_body={})
    assert not isinstance(exc_info.value, SarvamAuthError)
    assert exc_info.value.code == "TIER_LIMIT_REACHED" and "TIER_LIMIT_REACHED" in str(exc_info.value)


async def test_retried_multipart_resends_whole_file(client, httpx_mock, sleeps, tmp_path):
    # httpx rewinds file objects when it renders a multipart body; guard that.
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF-audio-bytes")
    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/speech-to-text", status_code=503
    )
    httpx_mock.add_response(
        method="POST", url="https://api.sarvam.ai/speech-to-text", json={"transcript": "ok"}
    )
    with audio.open("rb") as fh:
        await client.post_multipart(
            "/speech-to-text", data={"model": "saaras:v4"}, files={"file": ("a.wav", fh, "audio/wav")}
        )
    first, second = httpx_mock.get_requests()
    assert b"RIFF-audio-bytes" in first.content and b"RIFF-audio-bytes" in second.content


async def test_400_maps_to_bad_request(client, httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        status_code=400,
        json={"message": "missing source_language_code"},
    )
    with pytest.raises(SarvamBadRequestError) as exc_info:
        await client.post_json("/translate", json_body={})
    assert "missing" in str(exc_info.value)


async def test_5xx_retries_then_succeeds(client, httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        status_code=503,
    )
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/translate",
        status_code=200,
        json={"translated_text": "ok"},
    )
    payload, _ = await client.post_json("/translate", json_body={"input": "x"})
    assert payload == {"translated_text": "ok"}
    assert len(httpx_mock.get_requests()) == 2


async def test_5xx_exhausts_retries(client, httpx_mock):
    # retry_async runs at most 3 attempts.
    for _ in range(3):
        httpx_mock.add_response(
            method="POST",
            url="https://api.sarvam.ai/translate",
            status_code=503,
        )
    with pytest.raises(SarvamAPIError) as exc_info:
        await client.post_json("/translate", json_body={"input": "x"})
    assert exc_info.value.status_code == 503


async def test_transport_error_maps_to_connection_error(client, httpx_mock):
    # A connection/DNS/timeout failure must surface as a typed error, not a
    # raw httpx exception leaking out of the client.
    for _ in range(3):  # retry_async runs at most 3 attempts.
        httpx_mock.add_exception(httpx.ConnectError("connection refused"))

    with pytest.raises(SarvamConnectionError) as exc_info:
        await client.post_json("/translate", json_body={"input": "x"})

    assert exc_info.value.status_code is None
    assert "ConnectError" in str(exc_info.value)
    # The originating httpx error is preserved on the chain.
    assert isinstance(exc_info.value.__cause__, httpx.ConnectError)
    assert len(httpx_mock.get_requests()) == 3


@pytest.mark.parametrize(
    "failure",
    [500, 502, 503, 504, httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError, httpx.WriteError],
)
async def test_generation_is_not_resent_if_it_may_have_been_processed(client, httpx_mock, sleeps, failure):
    if isinstance(failure, int):
        httpx_mock.add_response(status_code=failure)
    else:
        httpx_mock.add_exception(failure("dropped"))
    with pytest.raises(SarvamAPIError) as exc_info:
        await client.generate("/v2/chat/completions", json_body={})
    assert len(httpx_mock.get_requests()) == 1 and sleeps == []
    if not isinstance(failure, int):
        assert "may still have been processed" in str(exc_info.value)


@pytest.mark.parametrize("failure", [429, httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout])
async def test_generation_is_resent_if_it_was_not_processed(client, httpx_mock, sleeps, failure):
    if isinstance(failure, int):
        httpx_mock.add_response(status_code=failure)
    else:
        httpx_mock.add_exception(failure("not sent"))
    httpx_mock.add_response(json={"ok": True})
    payload, _ = await client.generate("/v2/chat/completions", json_body={})
    assert payload == {"ok": True} and len(httpx_mock.get_requests()) == 2


async def test_connection_error_is_a_sarvam_api_error(client, httpx_mock):
    # Subclass of SarvamAPIError so existing `except SarvamAPIError` handlers
    # keep catching network failures.
    for _ in range(3):
        httpx_mock.add_exception(httpx.ReadTimeout("timed out"))

    with pytest.raises(SarvamAPIError):
        await client.post_json("/translate", json_body={"input": "x"})


async def test_binary_response_returned_as_bytes(client, httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.sarvam.ai/text-to-speech",
        content=b"RIFF....fake-wav",
        headers={"content-type": "audio/wav"},
    )
    payload, _ = await client.post_json("/text-to-speech", json_body={"text": "hi"})
    assert isinstance(payload, bytes)
    assert payload.startswith(b"RIFF")
