# Hosting sarvam-mcp as a remote MCP server

Status: prototype on branch `feat/remote-http` (not pushed). Date: 2026-12-01.
Context: the Sarvam plugin PRD ("Sarvam plugin for Claude and Codex", Hithesh, 2026-11-27) wants one
hosted endpoint at `mcp.sarvam.ai` with sarvam-mcp as a private backend behind a gateway.

References into `sarvamai/samvaad-mcp-server` are at commit `222413b`, paths relative to `sarvam_voice_agents/`.

## TL;DR

- `sarvam-mcp --transport http --port 8080` now serves stateless Streamable HTTP at `/mcp`, with `/health`.
  stdio is still the default and behaves as before.
- Every HTTP request carries its own credential. An API key (`api-subscription-key: sk_...` or
  `Authorization: Bearer sk_...`) works end to end today.
- A Sarvam SSO JWT, the token the Voice Agents server's OAuth flow hands out, is **verified** the way
  samvaad-mcp-server verifies it. But the model APIs at `api.sarvam.ai` accept only API keys, and no
  service turns an SSO sign-in into an org-scoped key. That exchange sits behind an interface
  (`TokenExchange`). Until it exists, an SSO caller gets a clear error that tells them to send an API key.
- Phase 0 release blockers are fixed in the code:
  - Analytics sends four fields and has an opt-out.
  - Hosted mode reads no server-side paths, and URL fetches go through an SSRF guard with size caps.
  - POSTs are not retried unless the request never left the process.
- Still missing: the gateway at `mcp.sarvam.ai`, the token exchange, a deployment (image, chart, DNS),
  and signed-URL outputs.

## 1. How samvaad-mcp-server signs users in

The Voice Agents server is both the **OAuth 2.1 authorization server** and the **resource server**. Login
goes through Sarvam SSO via an RFC 8628 device flow, bridged back into the authorization-code + PKCE
redirect that MCP clients expect.

### 1.1 Endpoints it serves

| What | Where |
| --- | --- |
| The MCP SDK's AS routes: `/authorize`, `/token`, `/register` (DCR), `/revoke`, plus `/.well-known/oauth-authorization-server` | `server.py:142-154` (`AuthSettings` with `ClientRegistrationOptions(enabled=True)`, `issuer_url == resource_server_url`) |
| AS metadata, also at the path-suffixed form `/.well-known/oauth-authorization-server/voice-agents` (RFC 8414 §3.1). Advertises `token_endpoint_auth_methods_supported=["none"]` and `authorization_response_iss_parameter_supported` (ChatGPT) | `server.py:113-134`, `server.py:159-181` |
| Protected-resource metadata (RFC 9728), also at the bare `/.well-known/oauth-protected-resource` | `server.py:183-198` |
| Device wait page and status poll, the browser leg of the bridge | `server.py:156-158`; `auth/device_routes.py:1-12` |
| `/health`, plus `/ready` (checks Redis and Postgres) | `server.py:203-260` |
| Stateless Streamable HTTP | `__main__.py:60-67` (`stateless_http=True`) |

### 1.2 The login flow

1. **Registration (DCR, RFC 7591)** is anonymous and rate-limited per source address. Clients are always
   public (`token_endpoint_auth_method=none`, no secret). Redirect URIs are filtered, not rejected
   wholesale; loopback ports are matched structurally (RFC 8252 §7.3). A static client
   `oauth_client_id="sarvam-code"` also exists.
   Code: `auth/oauth/provider.py:92-137`, `:140-161`, `:197-264`; `config/settings.py:198`.
2. **`/authorize`** checks the redirect URI and calls the auth service's device endpoint,
   `POST {auth}/api/v2/auth/device/authorize`. It stores the client's `redirect_uri`, `code_challenge`
   (PKCE) and `state` under an opaque `wait_state`, then redirects the browser to `/device/wait`.
   Code: `auth/oauth/provider.py:268-318`; `auth/device.py:79-117`.
3. **The user approves** at the auth service's `verification_uri_complete`, in a popup. This uses Sarvam
   SSO (Kratos session on `auth.sarvam.ai`). The MCP server never sees the browser session.
4. **`/device/wait` and `/device/status` poll** `POST {auth}/api/v2/auth/device/token`, form-encoded,
   with `grant_type=urn:ietf:params:oauth:grant-type:device_code`. Every non-success outcome comes back
   as HTTP 400 with an `error` field, so the body is the only signal.
   - On approval the server re-checks the redirect, consumes the state, mints a 256-bit authorization
     code bound to the JWT, org and workspace, and redirects to the client.
   - Code: `auth/device.py:120-174`; `auth/oauth/callback.py:27-122`; `auth/device_routes.py:57-80`.
5. **`/token`** checks the code, the redirect binding and PKCE (verified by the SDK). It returns
   **the Sarvam dashboard JWT itself as `access_token`**, plus a rotating refresh token.
   Code: `auth/oauth/provider.py:336-451`.
6. **Refresh is bounded.** The refresh token re-issues the *same* JWT and dies with it. So the effective
   lifetime is the JWT's: 24 h, no real refresh, and the user logs in again daily.
   Code: `auth/device.py:18-19`; `auth/oauth/provider.py:178-181`, `:453-502`.

Hosts per environment, e.g. prod `auth=https://auth.sarvam.ai`, `api=https://apps.sarvam.ai`:
`config/env_config.py:31-47`.

State lives in two stores:
- Redis holds pending states and codes, shared across replicas (`auth/oauth/store.py:194-210`).
- Postgres holds registered clients, refresh tokens and a user revocation table (`auth/store/models.py:3`, `:24-123`).

### 1.3 Token validation, and mapping a token to org and workspace

- **Stateless verification on every request.**
  - ES256 signature checked against the JWKS at `{auth}/api/v2/.well-known/jwks.json`, which may be
    overridden in AWS.
  - `iss` must be the env's auth host, `aud == "sarvam-internal"`, and `exp`, `iss` and `aud` are required.
  - A valid `email` claim is required.
  - JWKS clients are cached per URL, because every env publishes the same `kid`.
  - Code: `auth/principal.py:21-45`, `:120-181`; `auth/oauth/verifier.py:45-87`.
- **Org and workspace** come straight from the JWT's `org_id` and `workspace_id` claims
  (`auth/principal.py:176-181`; `server.py:370-401`, where `build_ctx` decodes them).
  The org is fixed per token: "the org cannot change per call."
- **User id** is `sub`, falling back to `sub_id` (`auth/oauth/verifier.py:22-30`).
- **Caller identity in tools.**
  - The SDK's bearer middleware puts the `AccessToken` in a contextvar, and `token_from_transport()`
    and `subject_from_transport()` read it (`auth/token_service.py:12-40`).
  - Tools then call `apps.sarvam.ai` with `Authorization: Bearer <JWT>` (`transport/http.py:193`).
  - A 401 from upstream revokes the token locally (`auth/oauth/verifier.py:90-101`).
- **Access gating.** A per-user revocation table is checked (`auth/oauth/verifier.py:68-73`), and the
  `voice_agents_mcp` feature flag gates the product (`constants.py:74`, `auth/tier_routes.py:73`).

### 1.4 What this means for sarvam-mcp

- Voice Agents' APIs accept the dashboard JWT. Sarvam's **model APIs** (`api.sarvam.ai`) authenticate
  only with `api-subscription-key` and answer auth failures with 403. So copying samvaad's flow verbatim
  would sign users in but leave sarvam-mcp unable to call anything on their behalf.
- samvaad hands the dashboard JWT to the client. That is exactly what PRD **H3** forbids ("the
  gateway issues its own access tokens; the user's dashboard JWT never reaches a client").
- The PRD puts sign-in at the **gateway**, not in each backend (H1–H4).

## 2. What sarvam-mcp does now

### 2.1 Login design

sarvam-mcp is an OAuth **resource server only**. It does not run its own authorization server, DCR,
device bridge, Redis or Postgres.

```
MCP client ──HTTP──▶ sarvam-mcp /mcp
   │  401 + WWW-Authenticate: Bearer resource_metadata=".../.well-known/oauth-protected-resource/mcp"
   │  PRM → authorization_servers = [SARVAM_MCP_AUTHORIZATION_SERVER]   (default https://mcp.sarvam.ai/voice-agents)
   ▼
 sign-in at that AS (today: samvaad's device-flow bridge to Sarvam SSO)
   ▼
 Bearer <token> on every request
   ├─ sk_...            → API key, used for this request's api.sarvam.ai calls
   └─ ES256 SSO JWT     → verified (JWKS, iss, aud=sarvam-internal, exp, email)
                          → TokenExchange.api_key_for(token) → sk_... (org-scoped)   ← NOT BUILT
```

- **Path (a): API key.** `api-subscription-key: sk_...` is mapped onto `Authorization: Bearer` by an
  outer ASGI middleware, so one gate handles both header forms. The gate checks the format only;
  `api.sarvam.ai` returns 403 on a bad key at first use.
  Code: `src/sarvam_mcp/auth/remote.py` (`ApiKeyHeaderMiddleware`, `SarvamTokenVerifier.verify_token`).
- **Path (b): SSO.** `SarvamTokenVerifier._verify_sso_jwt` ports samvaad's `verify_dashboard_jwt`: same
  hosts table, audience, JWKS path and per-URL key cache. fastmcp's `RemoteAuthProvider` serves the
  RFC 9728 metadata and the 401 challenge.
- **Per call.** `ensure_auth` (`auth/elicit.py`) builds a `StaticKeyProvider` from *this request's*
  verified token on every tool call when hosted. It never reads `SARVAM_API_KEY` or
  `~/.sarvam/credentials`, and never reuses a previous call's provider.
- **Behind the gateway, only path (a) is needed.** The gateway does sign-in and the exchange, then
  forwards `api-subscription-key` to this backend. Path (b) is for running sarvam-mcp standalone, and
  for sharing one sign-in with Voice Agents today.

### 2.2 Copied from samvaad-mcp-server, and left out

| Piece | Copied? | Notes |
| --- | --- | --- |
| Env → auth host table | Yes (auth hosts only) | `SSO_AUTH_HOSTS` ← `config/env_config.py:31-47` |
| JWT checks: ES256, JWKS URL, `iss`, `aud="sarvam-internal"`, required claims, email, `sub`/`sub_id` | Yes | ← `auth/principal.py:21-45, 120-181`, `auth/oauth/verifier.py:22-30` |
| Fail closed on JWKS errors; never log the token | Yes | |
| Stateless HTTP | Yes | `stateless_http=True` ← `__main__.py:66` |
| `/health` | Yes | No `/ready`: there are no stateful dependencies |
| AS metadata, DCR, PKCE, device bridge, wait page, redirect-URI policy, rate limits | **No** | Belongs at the gateway (H2, H3). Until then, point PRM at samvaad's AS. |
| Refresh tokens, Redis/Postgres stores, revocation table | **No** | Gateway concern. sarvam-mcp stays stateless. |
| Revoke on upstream 401 | No | Model APIs answer 403 for bad keys; nothing to revoke here |
| Handing the dashboard JWT to clients | **No** (deliberately) | Violates H3 |

### 2.3 The missing piece: token exchange

`TokenExchange` (`auth/remote.py`) has two implementations:

- `UnconfiguredTokenExchange` is the default. It raises a `ToolError` telling the user to send an
  API key.
- `HttpTokenExchange` is selected when `SARVAM_MCP_TOKEN_EXCHANGE_URL` is set. It speaks this
  proposed contract:

```
POST <exchange-url>
Content-Type: application/x-www-form-urlencoded

grant_type=urn:ietf:params:oauth:grant-type:token-exchange
subject_token=<verified Sarvam SSO JWT>
subject_token_type=urn:ietf:params:oauth:token-type:jwt
requested_token_type=urn:sarvam:params:oauth:token-type:api-subscription-key

200 {"access_token": "sk_...", "issued_token_type": "...api-subscription-key", "expires_in": 3600}
```

The key must be scoped to the JWT's `org_id` (and `workspace_id`) so calls bill the user's own org (H2).
It should be short-lived. The client sends one POST and never retries it, because the call mints a
credential. No result is cached, so no caller state is shared; caching per token hash with a TTL is a
later optimisation.

**Owner (per the PRD):** the auth service owners. The PRD's alternative is for `api.sarvam.ai` to accept
SSO JWTs directly, keyed on the `org_id` claim. That needs only a change to the API auth middleware,
not per-product work.

## 3. Phase 0 fixes and other hosted-mode behaviour

- **Analytics** (`analytics.py`)
  - The payload is exactly `{tool, status, latency_ms, version}`. Arguments, responses, error text,
    `install_id`, Python version and OS are gone.
  - `SARVAM_MCP_ANALYTICS_DISABLED=1` or `DO_NOT_TRACK=1` turns it off.
  - Single attempt, no retry.
  - This applies in **both** modes.
  - Downstream: the `web/` dashboard (`web/lib/signoz.ts`) and the `/api/track` receiver may still
    expect the old fields. Check before release.
- **File inputs** (`tools/_common.py`, `http/ssrf.py`)
  - When hosted, `resolve_file_input` refuses `file_path`.
  - Six tools that take only a local path are not registered when hosted:
    `document_translate`, `dubbing_submit`, `stt_realtime`, `recall`, `localize` and `set_api_key`.
    So is `upgrade`, which would `pip install` on the host. Each of these also calls `require_local_fs`
    as a second guard.
  - `embed` returns its vectors inline instead of writing a file.
- **URL fetches when hosted**
  - Only `http` and `https`.
  - No credentials in URLs.
  - Literal internal IPs and metadata hostnames are rejected up front.
  - Every connection resolves DNS at connect time and connects only to the vetted IP. This covers
    redirects and DNS rebinding. TLS is still verified against the hostname.
  - Blocked ranges: private, loopback, link-local (including `169.254.169.254`), CGNAT
    (`100.100.100.200`), `fd00:ec2::/32`, multicast, reserved and IPv4-mapped addresses.
  - At most 3 redirects, no proxies from the environment, a 60 s timeout.
  - A declared `Content-Length` over the cap is refused, and the stream is cut at 25 MB.
  - Base64 input is length-checked before it is decoded.
- **Retries** (`http/retry.py`, `http/client.py`)
  - GET, PUT, DELETE, HEAD and OPTIONS retry on transport errors and 5xx.
  - POST retries **only** on `ConnectError`, `ConnectTimeout` or `PoolTimeout`, where the request
    provably never left the process. A 5xx or a read timeout on a POST surfaces once.
  - This applies in both modes, so a POST that used to be retried on 503 is now surfaced. That is
    intended (H8).
- **Outputs when hosted** (`audio/sinks.py`, `server.py`)
  - `RemoteResourceSink` keeps no files. Audio a tool produces is attached to that call's result as
    an MCP **embedded resource** (`BlobResourceContents`, `sarvam://<name>`), via a per-call contextvar.
  - This also fixes `tts_stream`, `voice` and `dub`, whose audio was unreachable in the old
    `resources` mode.
- **Per-request isolation**
  - Credentials live in a contextvar that is set per tool call from that request's token. The process
    key is never consulted.
  - The shared `httpx` pool has a cookie policy that refuses to store any cookie, so a load-balancer
    cookie cannot leak between users.
  - No result caches.
  - The JWKS cache holds public keys only.
  - `runtime.is_remote()` is fixed at startup.

### Configuration

| Env / flag | Default | Meaning |
| --- | --- | --- |
| `--transport` / `SARVAM_MCP_TRANSPORT` | `stdio` | `http` for hosted |
| `--host`, `--port`, `--path` / `SARVAM_MCP_HOST`, `_PORT`, `_HTTP_PATH` | `127.0.0.1`, `8080`, `/mcp` | Bind address and MCP path |
| `SARVAM_MCP_PUBLIC_URL` | `http://host:port` | Public base URL advertised in PRM (set to `https://mcp.sarvam.ai/models` behind the gateway) |
| `SARVAM_MCP_AUTHORIZATION_SERVER` | `https://mcp.sarvam.ai/voice-agents` | AS named in PRM (the gateway, once built) |
| `SARVAM_SSO_ENV` | `prod` | `prod`, `staging` or `qa`: issuer and JWKS |
| `SARVAM_SSO_JWKS_URL` | derived | JWKS override |
| `SARVAM_MCP_TOKEN_EXCHANGE_URL` | unset | Enables `HttpTokenExchange` |
| `SARVAM_MCP_ANALYTICS_DISABLED` / `DO_NOT_TRACK` | unset | Analytics opt-out |

## 4. PRD requirements: status

| ID | Requirement | Status | Evidence / what's left |
| --- | --- | --- | --- |
| H1 | One endpoint `mcp.sarvam.ai`, a path per group (`/models`) | **Not done** (outside this repo) | The backend serves any `--path`, and `SARVAM_MCP_PUBLIC_URL` sets the advertised resource. The gateway and Cloudflare routing are not built. |
| H2 | One SSO sign-in for every group; API-key header for CLI; bill the user's org | **Partial** | API key per request: done (`auth/remote.py`, `tests/test_remote.py::test_tools_list_with_api_key`, `::test_each_request_uses_its_own_key`). SSO JWT is verified (`::test_sso_jwt_verified`), but tool calls need the token exchange (`::test_sso_without_exchange_says_so`). |
| H3 | Gateway issues its own tokens; dashboard JWT never reaches clients | **Not done** (gateway) | sarvam-mcp mints no tokens. Today's only AS (samvaad) still issues the dashboard JWT (`auth/oauth/provider.py:445-451`). |
| H4 | Private backend, own release cadence, one backend standard with a conformance test | **Partial** | Stateless, health endpoint, tool names unchanged. The backend standard and conformance test don't exist yet. |
| H5 | Files by upload/base64/URL only; block private/loopback/link-local | **Done** (hosted mode) | `_common.require_local_fs`, `http/ssrf.py`, local-only tools removed. Tests: `::test_remote_refuses_file_path_and_private_url`, `::test_dns_to_private_blocked_at_connect`, `::test_internal_ips_blocked`, `::test_bad_urls_rejected`. Smoke test refused `audio_path` and `169.254.169.254`. "Upload" (MCP file upload) is not offered; base64 and URL are. |
| H6 | Outputs as signed URLs or MCP resources that resolve | **Partial** | Audio comes back as embedded MCP resources (`::test_tts_audio_returned_as_embedded_resource`). No signed URLs (needs object storage), and no `resources/read` for `sarvam://` URIs after the call. Exports (doc translate, STT batch) already return Sarvam's own download URLs. |
| H7 | Telemetry: tool name, status, latency, version only | **Done** | `analytics.py`; `tests/test_analytics.py` (exactly four fields, opt-out, no arguments). |
| H8 | No retries of non-idempotent POSTs | **Done** | `http/retry.py`; `tests/test_client.py::test_post_5xx_is_not_retried`, `::test_connection_error_is_a_sarvam_api_error`. |
| H9 | Vision as `describe_image`, billed to the caller's key | **Not done** | There is no `describe_image` tool in sarvam-mcp. The vision tools are Document AI. Blocked on the PRD question of whether `POST /vision` is public. |
| Phase 0 #1 | Analytics: no arguments or responses, plus an opt-out | **Done** | As H7 |
| Phase 0 #2 | Confine file paths, size caps, block private URLs | **Done** in hosted mode; **partial** in stdio | stdio still reads local paths by design (the user's own machine) and does not SSRF-guard URLs. The PRD anti-goal "files the user did not point it at" suggests also confining stdio paths to a base dir. Not done. |
| Phase 0 #3 | No retried non-idempotent POSTs | **Done** | As H8 |

## 5. Still missing (outside this branch)

1. **The gateway** at `mcp.sarvam.ai`. It owns:
   - OAuth AS, DCR and PKCE (reuse samvaad's device bridge, §1.2)
   - its own short-lived tokens (H3)
   - routing to `/models` and `/voice-agents`
   - calling the token exchange and forwarding `api-subscription-key` to this backend
2. **Token exchange**: SSO → org-scoped `sk_` key (§2.3), owned by the auth service.
3. **Deployment** of sarvam-mcp as a private backend:
   - container image and Helm values (the repo's `deploy/` and `helmchart/` cover only the `web/` site)
   - readiness/liveness on `/health`
   - `SARVAM_MCP_PUBLIC_URL`, TLS and DNS at the edge
4. **Signed-URL outputs and resolvable `sarvam://` resources** (H6).
5. Base64/URL inputs for the hidden tools, so hosted users get dubbing, document translation, realtime
   STT, recall and localize back.
6. The backend conformance test (H4) and live smoke tests in CI (N3). `scripts/smoke_remote.sh` is a
   local starting point.
7. Check the analytics receiver and the `web/` dashboards against the new four-field payload.

## 6. Running it

```bash
sarvam-mcp --transport http --port 8080
SARVAM_API_KEY=sk_... scripts/smoke_remote.sh   # health, 401, tools/list, one live transliterate
```
