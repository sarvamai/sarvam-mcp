"""Per-request credentials for the hosted (Streamable HTTP) server.

Two ways in, both on every HTTP request, never stored process-wide:

(a) API key — ``api-subscription-key: sk_...`` or ``Authorization: Bearer sk_...``.
    Used as-is for that request's Sarvam API calls.
(b) Sarvam SSO — ``Authorization: Bearer <JWT>`` minted by the Sarvam auth service
    (the token the Voice Agents MCP server's OAuth flow issues). Verified the same
    way samvaad-mcp-server verifies it (ES256, JWKS, iss, aud). Sarvam model APIs
    only accept API keys, so a verified JWT must go through a ``TokenExchange`` to
    become an org-scoped key. No exchange service exists yet; see docs/remote-design.md.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import httpx
import jwt
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken, RemoteAuthProvider, TokenVerifier
from fastmcp.server.dependencies import get_access_token
from jwt import InvalidTokenError, PyJWKClient
from pydantic import AnyHttpUrl
from starlette.types import ASGIApp, Receive, Scope, Send

from sarvam_mcp.auth.api_key import StaticKeyProvider

logger = logging.getLogger("sarvam_mcp.auth.remote")

# Auth hosts per environment, from samvaad-mcp-server config/env_config.py.
SSO_AUTH_HOSTS = {
    "prod": "https://auth.sarvam.ai",
    "staging": "https://auth.azure-stage01.sarvam.ai",
    "qa": "https://auth.azure-qa01.sarvam.ai",
}
# Fixed by the org-service code in every environment (samvaad auth/principal.py).
DASHBOARD_AUDIENCE = "sarvam-internal"
_JWKS_PATH = "/api/v2/.well-known/jwks.json"

API_KEY_RE = re.compile(r"^sk_[A-Za-z0-9_\-]{8,256}$")
CREDENTIAL_CLAIM = "sarvam_credential"


def looks_like_api_key(token: str) -> bool:
    return bool(API_KEY_RE.match(token))


# ---- (b) SSO JWT verification ---------------------------------------------


@lru_cache(maxsize=8)
def _jwk_client(jwks_url: str) -> PyJWKClient:
    # Keyed on URL: every Sarvam env publishes the same kid with different keys.
    return PyJWKClient(jwks_url, cache_keys=False, lifespan=300)


class SarvamTokenVerifier(TokenVerifier):
    """Accepts a Sarvam API key or a verified Sarvam SSO JWT; anything else is a 401."""

    def __init__(
        self,
        *,
        env: str = "prod",
        jwks_url: str | None = None,
        base_url: AnyHttpUrl | str | None = None,
    ) -> None:
        super().__init__(base_url=base_url)
        if env not in SSO_AUTH_HOSTS:
            raise ValueError(f"unknown SARVAM_SSO_ENV {env!r}; known: {', '.join(SSO_AUTH_HOSTS)}")
        self.issuer = SSO_AUTH_HOSTS[env]
        self.jwks_url = jwks_url or f"{self.issuer}{_JWKS_PATH}"

    async def verify_token(self, token: str) -> AccessToken | None:
        if looks_like_api_key(token):
            # Format check only; api.sarvam.ai answers a bad key with 403 on first use.
            return AccessToken(
                token=token,
                client_id="api-key",
                scopes=[],
                claims={CREDENTIAL_CLAIM: "api_key"},
            )
        return await self._verify_sso_jwt(token)

    def _signing_key(self, token: str) -> Any:
        return _jwk_client(self.jwks_url).get_signing_key_from_jwt(token).key

    async def _verify_sso_jwt(self, token: str) -> AccessToken | None:
        try:
            if jwt.get_unverified_header(token).get("alg") != "ES256":
                return None
            key = await asyncio.to_thread(self._signing_key, token)
            claims = jwt.decode(
                token,
                key,
                algorithms=["ES256"],
                issuer=self.issuer,
                audience=DASHBOARD_AUDIENCE,
                options={"require": ["exp", "iss", "aud"]},
            )
        except (InvalidTokenError, ValueError, OSError) as exc:
            logger.warning("sso jwt rejected error_type=%s", type(exc).__name__)
            return None
        except Exception as exc:  # noqa: BLE001 - a JWKS failure must fail closed
            logger.warning("sso jwt verification error error_type=%s", type(exc).__name__)
            return None
        email = claims.get("email")
        if not isinstance(email, str) or "@" not in email:
            logger.warning("sso jwt rejected: no valid email")
            return None
        subject = claims.get("sub") or claims.get("sub_id")
        exp = claims.get("exp")
        return AccessToken(
            token=token,
            client_id=str(claims.get("client_id", "sarvam-sso")),
            scopes=[],
            expires_at=int(exp) if isinstance(exp, (int, float)) else None,
            subject=str(subject) if subject else None,
            claims={**claims, CREDENTIAL_CLAIM: "sso_jwt"},
        )


def build_auth_provider(
    *,
    public_url: str,
    authorization_server: str,
    env: str = "prod",
    jwks_url: str | None = None,
) -> RemoteAuthProvider:
    """Resource-server auth: RFC 9728 metadata naming the Sarvam sign-in server, plus 401 challenges."""
    verifier = SarvamTokenVerifier(env=env, jwks_url=jwks_url, base_url=public_url)
    return RemoteAuthProvider(
        token_verifier=verifier,
        authorization_servers=[AnyHttpUrl(authorization_server)],
        base_url=public_url,
        resource_name="Sarvam AI models",
    )


# ---- SSO JWT -> API key exchange (the missing piece) ------------------------


class TokenExchangeUnavailableError(ToolError):
    pass


@dataclass(frozen=True)
class ExchangedKey:
    api_key: str
    expires_in: int | None = None


class TokenExchange(Protocol):
    """Turns a verified SSO identity into a short-lived API key billed to the user's org."""

    async def api_key_for(self, token: AccessToken) -> ExchangedKey: ...


class UnconfiguredTokenExchange:
    """Default: there is no exchange service yet, so say so instead of guessing."""

    async def api_key_for(self, token: AccessToken) -> ExchangedKey:  # noqa: ARG002
        raise TokenExchangeUnavailableError(
            "You are signed in with Sarvam SSO, but this server cannot yet turn that sign-in "
            "into an API key for your org (token exchange is not deployed). Send your key in "
            "the `api-subscription-key` header instead: https://dashboard.sarvam.ai/key-management"
        )


TOKEN_EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:jwt"
API_KEY_TOKEN_TYPE = "urn:sarvam:params:oauth:token-type:api-subscription-key"


class HttpTokenExchange:
    """RFC 8693 client for the proposed exchange endpoint (contract in docs/remote-design.md).

    One POST per call and no retry: it mints a credential, so a resend could mint two.
    """

    def __init__(self, url: str, *, timeout: float = 10.0) -> None:
        self._url = url
        self._timeout = httpx.Timeout(timeout, connect=5.0)

    async def api_key_for(self, token: AccessToken) -> ExchangedKey:
        form = {
            "grant_type": TOKEN_EXCHANGE_GRANT,
            "subject_token": token.token,
            "subject_token_type": JWT_TOKEN_TYPE,
            "requested_token_type": API_KEY_TOKEN_TYPE,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(self._url, data=form)
        except httpx.HTTPError as exc:
            raise ToolError(f"Token exchange failed ({type(exc).__name__}).") from exc
        if not resp.is_success:
            raise ToolError(f"Token exchange refused the sign-in (HTTP {resp.status_code}).")
        body = resp.json()
        key = str(body.get("access_token") or "")
        if not looks_like_api_key(key):
            raise ToolError("Token exchange returned no usable API key.")
        expires = body.get("expires_in")
        return ExchangedKey(api_key=key, expires_in=int(expires) if isinstance(expires, int) else None)


_exchange: TokenExchange = UnconfiguredTokenExchange()


def configure_token_exchange(exchange: TokenExchange) -> None:
    """Startup-only configuration hook; the exchange object holds no caller state."""
    global _exchange
    _exchange = exchange


async def provider_for_current_request() -> StaticKeyProvider:
    """Build this request's key provider from its own verified credential."""
    token = get_access_token()
    if token is None:
        raise ToolError("Not authenticated: send `api-subscription-key: sk_...` or sign in with Sarvam.")
    kind = (token.claims or {}).get(CREDENTIAL_CLAIM)
    if kind == "api_key":
        return StaticKeyProvider(token.token)
    if kind == "sso_jwt":
        exchanged = await _exchange.api_key_for(token)
        return StaticKeyProvider(exchanged.api_key)
    raise ToolError("Unrecognised credential.")


# ---- header normalisation ---------------------------------------------------


class ApiKeyHeaderMiddleware:
    """Map ``api-subscription-key`` onto ``Authorization: Bearer`` so one auth gate handles both.

    An explicit Authorization header wins. Outermost, so it runs before the bearer check.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = list(scope.get("headers") or [])
            names = {k.lower() for k, _ in headers}
            if b"authorization" not in names:
                key = next((v for k, v in headers if k.lower() == b"api-subscription-key"), None)
                if key:
                    headers.append((b"authorization", b"Bearer " + key.strip()))
                    scope = {**scope, "headers": headers}
        await self.app(scope, receive, send)
