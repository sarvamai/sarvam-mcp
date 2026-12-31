"""Typed errors raised by SarvamClient. Tools surface these to the agent."""

from __future__ import annotations


class SarvamAPIError(Exception):
    """Base for all errors returned by the Sarvam API."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
        body: str | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.body = body
        self.code = code  # the API's `error.code`, e.g. "rate_limit_exceeded_error"


class SarvamAuthError(SarvamAPIError):
    """401/403 — bad or missing credentials."""


class SarvamForbiddenError(SarvamAPIError):
    """403 with a non-auth ``error.code`` (e.g. ``TIER_LIMIT_REACHED``): the key is valid
    but the account is not allowed to do this. Rotating the key will not help."""


class SarvamRateLimitError(SarvamAPIError):
    """429 after retries — rate limit, model capacity, seat budget or a busy gateway
    (see ``code``). ``retry_after`` is set if the API returned it."""

    def __init__(self, *args, retry_after: float | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.retry_after = retry_after


class SarvamQuotaError(SarvamAPIError):
    """402 ``insufficient_quota_error`` — credits exhausted.

    Distinct from 429 (rate limit): retrying will not help until credits are
    topped up or the plan is upgraded.
    """


class SarvamBadRequestError(SarvamAPIError):
    """400 — caller-side validation problem."""


class SarvamConnectionError(SarvamAPIError):
    """Network-level failure (DNS, connection refused, timeout) — the request
    never produced an HTTP response, even after retries. ``status_code`` is
    ``None`` since no response was received."""


class SarvamContractError(SarvamAPIError):
    """A successful HTTP response did not match the expected API schema."""
