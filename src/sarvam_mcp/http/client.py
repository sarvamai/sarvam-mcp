"""Sarvam HTTP client — retry, observability, auth injection.

One instance per server, injected into tools via FastMCP's lifespan context.
Tools call ``client.post_json(...)``, ``client.post_multipart(...)``, or
``client.stream_ws(...)`` and never touch headers/auth themselves.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, BinaryIO

import httpx

from sarvam_mcp import __version__
from sarvam_mcp.auth.context import current_auth
from sarvam_mcp.http.errors import (
    SarvamAPIError,
    SarvamAuthError,
    SarvamBadRequestError,
    SarvamConnectionError,
    SarvamForbiddenError,
    SarvamQuotaError,
    SarvamRateLimitError,
)
from sarvam_mcp.http.retry import NOT_SENT_ERRORS, retry_async
from sarvam_mcp.observability import CallMetrics, metrics_from_response_headers

DEFAULT_TIMEOUT = httpx.Timeout(120.0, connect=10.0)
# A long reasoning reply takes over 150 s and nothing arrives until it is complete.
GENERATION_TIMEOUT = httpx.Timeout(600.0, connect=10.0)
USER_AGENT = f"sarvam-mcp/{__version__}"


_PUT_CHUNK_BYTES = 256 * 1024


class _FileByteStream(httpx.AsyncByteStream):
    """Async stream over a binary file, read in bounded chunks.

    ``AsyncClient`` rejects raw sync file objects, so files are wrapped
    instead of being read whole into memory by the caller.
    """

    def __init__(self, fileobj: BinaryIO) -> None:
        self._fileobj = fileobj

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while chunk := self._fileobj.read(_PUT_CHUNK_BYTES):
            yield chunk

    async def aclose(self) -> None:
        # Ownership stays with the caller / _put_content's closing().
        return None


@asynccontextmanager
async def _put_content(
    content: bytes | BinaryIO | Path,
) -> AsyncIterator[tuple[bytes | httpx.AsyncByteStream, dict[str, str]]]:
    """Yield ``(body, extra_headers)`` for a PUT without materializing files.

    ``Path`` inputs are opened here (and closed after); caller-owned file
    objects are streamed from their current position and not closed.
    ``extra_headers`` carries an explicit ``Content-Length`` for seekable
    files (presigned PUT endpoints expect one; chunked lengths from an
    opaque async stream would not match the signed request).
    """
    fh: BinaryIO | None = None
    owned = False
    if isinstance(content, Path):
        fh = content.open("rb")
        owned = True
    elif isinstance(content, (bytes, bytearray)):
        yield bytes(content), {}
        return
    else:
        fh = content
    assert fh is not None
    extra: dict[str, str] = {}
    try:
        size = fh.seek(0, 1)  # SEEK_CUR == 1: current position
        remaining = _os_fstat_size(fh) - size
        if remaining >= 0:
            extra["Content-Length"] = str(remaining)
    except (OSError, ValueError):
        pass
    try:
        yield _FileByteStream(fh), extra
    finally:
        if owned:
            fh.close()


def _os_fstat_size(fh: BinaryIO) -> int:
    import os

    return os.fstat(fh.fileno()).st_size


class SarvamClient:
    """Thin wrapper over httpx that injects auth + parses Sarvam errors."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # ---- request shapes -------------------------------------------------

    async def post_json(
        self,
        path: str,
        *,
        json_body: Mapping[str, Any],
        scope: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> tuple[Any, CallMetrics]:
        return await self._do_request(
            "POST", path, json=dict(json_body), scope=scope, extra_headers=headers
        )

    async def generate(
        self,
        path: str,
        *,
        json_body: Mapping[str, Any],
        headers: Mapping[str, str] | None = None,
    ) -> tuple[Any, CallMetrics]:
        """POST to a text-generation endpoint: waits longer, and resends only when the request
        clearly wasn't processed. After a timeout, a dropped connection or a 5xx the model may
        still be working on the first request, and a resend could be billed again."""
        return await self._do_request(
            "POST",
            path,
            json=dict(json_body),
            extra_headers=headers,
            timeout=GENERATION_TIMEOUT,
            only_if_unprocessed=True,
        )

    async def post_multipart(
        self,
        path: str,
        *,
        data: Mapping[str, Any] | None = None,
        files: Mapping[str, Any] | None = None,
        scope: str | None = None,
    ) -> tuple[Any, CallMetrics]:
        return await self._do_request(
            "POST",
            path,
            data=dict(data) if data else None,
            files=dict(files) if files else None,
            scope=scope,
        )

    async def put_multipart(
        self,
        path: str,
        *,
        data: Mapping[str, Any] | None = None,
        files: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        scope: str | None = None,
    ) -> tuple[Any, CallMetrics]:
        return await self._do_request(
            "PUT",
            path,
            data=dict(data) if data else None,
            files=dict(files) if files else None,
            params=dict(params) if params else None,
            scope=scope,
        )

    async def get_json(
        self,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        scope: str | None = None,
    ) -> tuple[Any, CallMetrics]:
        return await self._do_request(
            "GET", path, params=dict(params) if params else None, scope=scope
        )

    async def delete_json(
        self,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        scope: str | None = None,
    ) -> tuple[Any, CallMetrics]:
        return await self._do_request(
            "DELETE", path, params=dict(params) if params else None, scope=scope
        )

    async def put_blob(
        self,
        url: str,
        content: bytes | BinaryIO | Path,
        *,
        content_type: str = "application/octet-stream",
        extra_headers: dict[str, str] | None = None,
        timeout: float = 300.0,
    ) -> CallMetrics:
        """PUT content to a presigned Azure Blob SAS URL.

        ``content`` may be bytes, an open binary file, or a ``Path`` —
        files are streamed from disk instead of being read into memory
        (vision uploads reach 512 MiB). No Sarvam auth is injected — the
        SAS token is embedded in the URL.
        """
        headers: dict[str, str] = {
            "x-ms-blob-type": "BlockBlob",
            "Content-Type": content_type,
        }
        if extra_headers:
            headers.update(extra_headers)

        async with _put_content(content) as (body, length_headers), httpx.AsyncClient(
            timeout=httpx.Timeout(timeout)
        ) as blob_client:
            response = await blob_client.put(
                url, content=body, headers={**length_headers, **headers}
            )

        metrics = CallMetrics()
        metrics.status_code = response.status_code
        if not response.is_success:
            raise SarvamAPIError(
                f"Blob upload failed ({response.status_code}): "
                f"{response.text[:500]}",
                status_code=response.status_code,
                request_id=None,
                body=response.text,
            )
        return metrics

    async def put_external(
        self,
        url: str,
        content: bytes | BinaryIO | Path,
        *,
        headers: Mapping[str, str],
    ) -> None:
        """PUT content to a presigned storage URL. No Sarvam auth header.

        Document translation and dubbing return a short-lived Azure or GCS URL.
        Those hosts reject the ``api-subscription-key`` header, so this call
        uses a separate client. Callers choose Azure blob headers themselves.
        ``content`` may be bytes, an open binary file, or a ``Path`` (streamed
        from disk rather than read into memory first).
        """
        timeout = httpx.Timeout(300.0, connect=10.0)
        async with _put_content(content) as (body, length_headers), httpx.AsyncClient(
            timeout=timeout
        ) as client:
            response = await client.put(url, content=body, headers={**length_headers, **dict(headers)})
        if response.is_success:
            return
        raise SarvamAPIError(
            f"Upload to storage failed ({response.status_code}): {response.text[:500]}",
            status_code=response.status_code,
            body=response.text[:500],
        )

    @asynccontextmanager
    async def stream_ws(
        self,
        url: str,
        *,
        scope: str | None = None,
    ) -> AsyncIterator[Any]:
        """Open a WebSocket against ``url`` (full URL, not a path) with auth headers.

        The implementation lives here — but tools should rarely call this
        directly; ``tools/tts.py`` is the single consumer for now.
        """
        # Lazy import: websockets isn't needed for non-streaming tools.
        import websockets

        provider = current_auth()
        headers = await provider.headers(scope=scope)
        async with websockets.connect(url, additional_headers=headers) as ws:
            yield ws

    # ---- internals ------------------------------------------------------

    async def _do_request(
        self,
        method: str,
        path: str,
        *,
        json: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
        files: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        scope: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
        timeout: httpx.Timeout | None = None,
        only_if_unprocessed: bool = False,
    ) -> tuple[Any, CallMetrics]:
        provider = current_auth()
        auth_headers = await provider.headers(scope=scope)
        if extra_headers:
            auth_headers = {**auth_headers, **extra_headers}

        async def send() -> httpx.Response:
            resp = await self._client.request(
                method,
                path,
                json=json,
                data=data,
                files=files,
                params=params,
                headers=auth_headers,
                timeout=timeout or self._client.timeout,
            )
            # Trigger retry for transient 5xx and retryable 429s via raise_for_status.
            if resp.status_code in (500, 502, 503, 504) or (
                resp.status_code == 429
                and _extract_error_code(resp.text) not in NON_RETRYABLE_429_CODES
            ):
                resp.raise_for_status()
            return resp

        try:
            response = await retry_async(send, only_if_unprocessed=only_if_unprocessed)
        except httpx.HTTPStatusError as exc:
            # Retries exhausted — fall through to typed error mapping below.
            response = exc.response
        except httpx.TransportError as exc:
            # Connection/DNS/timeout failure, never produced a response (even
            # after retries). Map to a typed error so tools surface the same
            # SarvamAPIError contract as HTTP failures instead of a raw httpx
            # exception.
            message = f"Could not reach the Sarvam API ({type(exc).__name__}): {exc}"
            if only_if_unprocessed and not isinstance(exc, NOT_SENT_ERRORS):
                message = (
                    f"No reply from the Sarvam API ({type(exc).__name__}): {exc}. The request may "
                    "still have been processed and billed."
                )
            raise SarvamConnectionError(
                message,
                status_code=None,
                request_id=None,
                body=None,
            ) from exc
        metrics = metrics_from_response_headers(dict(response.headers))
        metrics.status_code = response.status_code

        if response.is_success:
            # A success with no body (204, or an empty 200 such as
            # DELETE /voices/delete/{id}) carries nothing to parse, whatever
            # its Content-Type says.
            if not response.content:
                return None, metrics
            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type:
                return response.json(), metrics
            # Binary (audio, etc.) — caller decides how to handle.
            return response.content, metrics

        await self._raise_for_error(response, metrics)
        # Unreachable
        raise AssertionError("unreachable")

    async def _raise_for_error(
        self, response: httpx.Response, metrics: CallMetrics
    ) -> None:
        body_text = response.text
        message = _extract_error_message(body_text) or response.reason_phrase
        code = _extract_error_code(body_text)
        if code and code not in message:
            message = f"{message} ({code})"
        kwargs = dict(
            status_code=response.status_code,
            request_id=metrics.request_id,
            body=body_text,
            code=code,
        )
        if response.status_code == 401 or (
            response.status_code == 403 and (code is None or code in AUTH_ERROR_CODES)
        ):
            raise SarvamAuthError(message, **kwargs)
        if response.status_code == 403:
            raise SarvamForbiddenError(
                f"{message} — your API key is valid, but this account isn't allowed to do "
                "this. Changing the key won't help.",
                **kwargs,
            )
        if response.status_code == 402:
            raise SarvamQuotaError(
                f"{message} — Sarvam credits are exhausted. Add credits or upgrade "
                "your plan at https://indus.sarvam.ai/billing.",
                **kwargs,
            )
        if response.status_code == 400:
            raise SarvamBadRequestError(message, **kwargs)
        if response.status_code == 429:
            retry_after = _maybe_float(response.headers.get("retry-after"))
            hint = _RATE_LIMIT_HINTS.get(code or "", _RATE_LIMIT_HINTS["rate_limit_exceeded_error"])
            raise SarvamRateLimitError(f"{message} — {hint}", retry_after=retry_after, **kwargs)
        raise SarvamAPIError(message, **kwargs)


# 403 codes that mean "bad or missing key" (docs: everything else on 403 is
# forbidden-but-authenticated, e.g. TIER_LIMIT_REACHED).
AUTH_ERROR_CODES = frozenset({"invalid_api_key_error", "invalid_subscription_key", "UNAUTHORIZED"})

# 429 codes that retrying will not clear.
NON_RETRYABLE_429_CODES = frozenset({"seat_budget_exhausted_error"})

_RATE_LIMIT_HINTS = {
    "rate_limit_exceeded_error": (
        "your account hit its per-minute limit (see sarvam_code_rate_limits). "
        "Retried with backoff; wait and try again."
    ),
    "model_rate_limit_exceeded_error": (
        "the model or its upstream provider is saturated — this is not your quota. "
        "Retried with backoff; try again shortly."
    ),
    "seat_budget_exhausted_error": (
        "a seat in your organisation has used its spend budget. Top up or raise the "
        "budget; retrying will not help."
    ),
    "audio_duration_busy_error": (
        "the gateway is busy reading audio duration. Retried; try again after a short delay."
    ),
}


def _extract_error_code(body_text: str) -> str | None:
    """The API's ``error.code`` (or top-level ``code``), if the body is JSON."""
    try:
        payload = json.loads(body_text) if body_text else None
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    code = error.get("code") if isinstance(error, dict) else payload.get("code")
    return code if isinstance(code, str) and code else None


def _extract_error_message(body_text: str) -> str | None:
    if not body_text:
        return None
    try:
        payload = json.loads(body_text)
    except json.JSONDecodeError:
        return body_text[:500]
    if isinstance(payload, dict):
        for key in ("error", "message", "detail"):
            value = payload.get(key)
            if isinstance(value, str):
                return value
            if isinstance(value, dict):
                inner = value.get("message") or value.get("detail")
                if isinstance(inner, str):
                    return inner
    return body_text[:500]


def _maybe_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None
