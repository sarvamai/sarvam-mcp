"""Tiny retry helper for transient HTTP failures."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

T = TypeVar("T")

# Status codes worth retrying. 429 has its own dedicated handling.
RETRYABLE_STATUS = {500, 502, 503, 504}

IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})

# Failures where the request provably never left this process, so even a POST
# can be resent without risking a duplicate job or a double charge.
NOT_SENT_ERRORS: tuple[type[Exception], ...] = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay: float = 0.4,
    idempotent: bool = True,
) -> T:
    """Run ``fn`` with exponential backoff + jitter on transient failures.

    Idempotent requests retry on any ``httpx.TransportError`` and on
    ``RETRYABLE_STATUS``. Non-idempotent ones (POST) retry only on
    ``NOT_SENT_ERRORS``: a 5xx or read timeout may mean the work already ran.
    """
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return await fn()
        except httpx.HTTPStatusError as exc:
            if (
                not idempotent
                or exc.response.status_code not in RETRYABLE_STATUS
                or attempt == attempts - 1
            ):
                raise
            last_exc = exc
        except httpx.TransportError as exc:
            if attempt == attempts - 1 or (not idempotent and not isinstance(exc, NOT_SENT_ERRORS)):
                raise
            last_exc = exc
        delay = base_delay * (2**attempt) + random.uniform(0, 0.2)
        await asyncio.sleep(delay)

    # Unreachable: loop either returns or raises. Guard for type-checkers.
    assert last_exc is not None
    raise last_exc
