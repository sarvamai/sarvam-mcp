"""Tiny retry helper for transient HTTP failures."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

T = TypeVar("T")

# Status codes worth retrying (docs.sarvam.ai errors page: retry 429, 500, 502, 503).
# The client only raises a 429 into this loop when its error.code is retryable —
# `seat_budget_exhausted_error` needs a top-up, not another attempt.
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

# The request never reached the API, so sending it again can't run it twice.
NOT_SENT_ERRORS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)

# Upper bound on a server-supplied Retry-After, so one tool call can't stall for minutes.
MAX_RETRY_AFTER_SECONDS = 20.0


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay: float = 0.4,
    only_if_unprocessed: bool = False,
) -> T:
    """Run ``fn`` with exponential backoff + jitter on transient failures.

    Retries on:
    - ``httpx.TransportError`` (connection-level)
    - ``httpx.HTTPStatusError`` with status in ``RETRYABLE_STATUS``

    With ``only_if_unprocessed``, retries only on ``NOT_SENT_ERRORS`` and 429, where the
    request clearly wasn't processed.

    A numeric ``Retry-After`` header (capped at ``MAX_RETRY_AFTER_SECONDS``) is
    honoured when it asks for a longer wait than the backoff.

    Anything else propagates immediately.
    """
    last_exc: Exception | None = None
    for attempt in range(attempts):
        retry_after: float | None = None
        try:
            return await fn()
        except httpx.HTTPStatusError as exc:
            retryable = {429} if only_if_unprocessed else RETRYABLE_STATUS
            if exc.response.status_code not in retryable or attempt == attempts - 1:
                raise
            last_exc = exc
            retry_after = _retry_after_seconds(exc.response.headers.get("retry-after"))
        except httpx.TransportError as exc:
            if attempt == attempts - 1 or (
                only_if_unprocessed and not isinstance(exc, NOT_SENT_ERRORS)
            ):
                raise
            last_exc = exc
        delay = base_delay * (2**attempt) + random.uniform(0, 0.2)
        if retry_after is not None:
            delay = max(delay, min(retry_after, MAX_RETRY_AFTER_SECONDS))
        await asyncio.sleep(delay)

    # Unreachable: loop either returns or raises. Guard for type-checkers.
    assert last_exc is not None
    raise last_exc


def _retry_after_seconds(raw: str | None) -> float | None:
    """Seconds from a numeric Retry-After header; None if absent or an HTTP date."""
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None
