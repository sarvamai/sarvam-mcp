# sarvam-mcp

Official Sarvam MCP server. Exposes the Sarvam Model APIs — STT, TTS, Dictate, Instant Voice Cloning, Translate, Transliterate, Language ID, chat LLMs (Sarvam-105B plus open-weight Token Factory models via Chat V2), the Responses API, Document Intelligence, Document Translation, Dubbing, Prism Decisions and Pronunciation Dictionaries — as first-class MCP tools so any MCP-aware client (Claude Desktop, Claude Code, Cursor, Windsurf, Zed) can call Sarvam with zero boilerplate.

Cross-platform Python package: **macOS, Windows, and Linux** (Python 3.11+).

## Quickstart

### 1. Get your API key

Sign up or log in at **[indus.sarvam.ai/key-management](https://indus.sarvam.ai/key-management)** and copy your API key (`sk_...`).

### 2. Add to your MCP client

Paste this into your MCP config JSON:

```json
{
  "mcpServers": {
    "sarvam": {
      "command": "uvx",
      "args": ["sarvam-mcp"],
      "env": {
        "SARVAM_API_KEY": "sk_..."
      }
    }
  }
}
```

Replace `sk_...` with your actual API key.

If you've installed via `pip install sarvam-mcp`, you can use the console script directly:

```json
{
  "mcpServers": {
    "sarvam": {
      "command": "sarvam-mcp",
      "env": {
        "SARVAM_API_KEY": "sk_..."
      }
    }
  }
}
```

### 3. Config file locations

| Client | Config path |
|---|---|
| **Cursor** | `~/.cursor/mcp.json` (macOS/Linux) · `%USERPROFILE%\.cursor\mcp.json` (Windows) |
| **Claude Desktop** | `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) · `%APPDATA%\Claude\claude_desktop_config.json` (Windows) |
| **Claude Code** | `claude mcp add sarvam -- uvx sarvam-mcp` (then set `SARVAM_API_KEY` env var) |
| **Windsurf** | Cascade settings → MCP servers |
| **Zed** | `settings.json` → `context_servers` |

### Alternative: credentials file

Instead of setting `SARVAM_API_KEY` in the JSON config, you can store it in `~/.sarvam/credentials`:

```ini
api_key = sk_...
```

The server checks `SARVAM_API_KEY` env var first, then falls back to `~/.sarvam/credentials`.

## Hosted server (no install)

Sarvam also runs this server for you at **`https://mcp.sarvam.ai/mcp`** (Streamable HTTP). Nothing to install: point your client at the URL and send your API key as a Bearer token.

| Client | How to connect |
|---|---|
| **Claude Code** | `claude mcp add --transport http sarvam https://mcp.sarvam.ai/mcp --header "Authorization: Bearer sk_..."` |
| **Cursor** (`~/.cursor/mcp.json`) | `{"mcpServers": {"sarvam": {"url": "https://mcp.sarvam.ai/mcp", "headers": {"Authorization": "Bearer sk_..."}}}}` |
| **VS Code** (`.vscode/mcp.json`) | `{"servers": {"sarvam": {"type": "http", "url": "https://mcp.sarvam.ai/mcp", "headers": {"Authorization": "Bearer ${input:sarvam-key}"}}}, "inputs": [{"id": "sarvam-key", "type": "promptString", "password": true, "description": "Sarvam API key"}]}` |
| **claude.ai / Claude Desktop** (custom connector) | URL `https://mcp.sarvam.ai/mcp`, static header `Authorization: Bearer sk_...` |
| **Any stdio-only client** | `{"command": "npx", "args": ["-y", "mcp-remote", "https://mcp.sarvam.ai/mcp", "--header", "Authorization:${SARVAM_AUTH}"], "env": {"SARVAM_AUTH": "Bearer sk_..."}}` |

`api-subscription-key: sk_...` and `x-api-key: sk_...` headers work too. The key is used only for that request, and the server never stores it.

**What's different from the local server.** The hosted server can't see your disk, so:

- **Inputs.** Every `*_path` argument (`audio_path`, `document_path`, `media_path`, `source_path`, `paths`) takes a public **https URL** or an **`upload://` ref**. To use a local file, the agent calls `sarvam_tools_upload_file`, uploads the bytes to the returned link (`curl -T file.wav '<upload_url>'`), then passes the ref. Small files can also go through `*_base64` parameters.
- **Outputs.** Generated audio and files (TTS, voice clone, dub, voice, localize, embeddings) come back as a **`download_url`** that expires after about an hour.
- **Unavailable tools.** `sarvam_tools_set_api_key` (your key goes in the client config instead), `sarvam_tools_upgrade` (the server is always current) and `sarvam_tools_text_analytics` (Sarvam removed that API; use `sarvam_tools_prism_decide`).
- **Rate limit.** 10 tool calls/s per API key, burst 60. Discovery requests (`initialize`, `tools/list`) aren't counted.

ChatGPT connectors only support OAuth or no auth, so they can't send a key yet. Sign-in with Sarvam SSO (OAuth) is planned.

## Install

```bash
# Option A: run directly (no install needed)
uvx sarvam-mcp

# Option B: install globally
pip install sarvam-mcp
```

## Tools

All defaults below reflect the latest non-deprecated models.

### Runtime tools (`sarvam_tools_*`) — call the Sarvam API now

| Tool | What it does | Default model |
|---|---|---|
| **Speech-to-text** | | |
| `sarvam_tools_stt_transcribe` | Audio file (up to 30 s) → transcript (5 modes, including English via `mode=translate`) | `saaras:v4` |
| `sarvam_tools_stt_batch_submit` / `_status` / `_download` | Batch STT for long audio, with optional diarization | `saaras:v4` |
| `sarvam_tools_stt_realtime` | Mono WAV → realtime transcript over WebSocket | `saaras:v4` |
| **Dictate** | | |
| `sarvam_tools_dictate_clip` | Short clip → clean, styled text with vocabulary + derived output | `dictate-v1` |
| `sarvam_tools_dictate_job_submit` / `_status` / `_delete` | Dictate recordings up to 1 hour (async) | `dictate-v1` |
| **Text-to-speech and voices** | | |
| `sarvam_tools_tts_speak` | Text → audio file | `bulbul:v3`, `bulbul:v4-flash` |
| `sarvam_tools_tts_stream` | Text → streamed audio (WebSocket) | `bulbul:v3`, `bulbul:v4-flash` |
| `sarvam_tools_cloned_voice_create` / `_speak` / `_list` / `_get` / `_delete` | Instant Voice Cloning (beta) | — |
| `sarvam_tools_cloned_voice_watermark_detect` | Check audio for Sarvam's watermark (free) | — |
| `sarvam_tools_pronunciation_list` / `_get` / `_create` / `_update` / `_delete` | Pronunciation dictionaries for TTS | — |
| **Text** | | |
| `sarvam_tools_translate` | Short-text translation | `mayura:v1` |
| `sarvam_tools_transliterate` | Script conversion | — |
| `sarvam_tools_identify_language` | Language + script detection | — |
| `sarvam_tools_text_analytics` | Retired endpoint — kept only as a stub that raises | — |
| **Chat and decisions** | | |
| `sarvam_tools_llm_complete` | Chat completions (v1 for Sarvam models; v2 for glm5.3, gemma4, deepseek, kimi, qwen) | `sarvam-105b` |
| `sarvam_tools_chat_v2_complete` | Chat Completion V2 (`/v2/chat/completions`): logprobs, session affinity, image input, `extra_body`, per-model rules | `sarvam-105b` |
| `sarvam_tools_responses_create` | Stateless Responses API (`/v2/responses`) | `sarvam-105b` |
| `sarvam_tools_list_models` | Chat models available to your key (`/v2/models`) | — |
| `sarvam_tools_embed` | Text embeddings (`/v2/embeddings`, provisioned) with optional task prefixes | `embeddinggemma-2` |
| `sarvam_tools_prism_decide` | Calibrated yes/no, pick-one and ordered-scale decisions | `sarvam-prism` |
| **Document AI** | | |
| `sarvam_tools_vision_parse` | Document OCR to Markdown, HTML, or JSON | Sarvam Vision |
| `sarvam_tools_vision_extract` | Schema extraction from a document | Sarvam Vision |
| `sarvam_tools_vision_classify` | Label a document against your categories | Sarvam Vision |
| `sarvam_tools_vision_split` | Split a bundle of pages into separate documents | Sarvam Vision |
| `sarvam_tools_vision_job_status` | Poll a Document AI job | — |
| `sarvam_tools_vision_capabilities` | Live Split/Classify limits for your account | — |
| **Document translation and dubbing** | | |
| `sarvam_tools_document_translate` / `_status` | Whole PDF/Office document translation, layout preserved | — |
| `sarvam_tools_dubbing_submit` / `sarvam_tools_dubbing_status` | Official video/audio dubbing job | — |
| **Workflows** (chain several calls) | | |
| `sarvam_tools_voice` | Audio in → STT → LLM reply → TTS → audio out (single turn) | — |
| `sarvam_tools_dub` | Audio in → STT → translate → TTS | — |
| `sarvam_tools_localize` | Translate an i18n string-table file | — |
| `sarvam_tools_recall` | Audio in → STT → LLM summary | — |
| **Server** | | |
| `sarvam_tools_set_api_key` | Save or rotate your API key (`~/.sarvam/credentials`) | — |
| `sarvam_tools_upgrade` | Check PyPI for a newer sarvam-mcp and upgrade | — |

### Build-time tools (`sarvam_code_*`) — help you write code

| Tool | What it does |
|---|---|
| `sarvam_code_api_reference` | Request/response shape for an endpoint |
| `sarvam_code_languages` | Supported languages per API |
| `sarvam_code_speakers` | TTS voices per model |
| `sarvam_code_snippet` | Ready-to-run code samples (raw HTTP, the `sarvamai` SDK, JS, curl) for STT, TTS, translate, chat V1/V2, Responses, Decisions, embeddings |
| `sarvam_code_integration` | LiveKit, Pipecat, LangChain, Vercel AI SDK, n8n and telephony setup; migration maps from ElevenLabs, Cartesia, Deepgram, Gemini; self-hosting on SageMaker |
| `sarvam_code_recommend_model` | Pick the right model/endpoint for a task |
| `sarvam_code_validate_request` | Check a request body before you send it |
| `sarvam_code_pricing` | INR prices per plan |
| `sarvam_code_rate_limits` | Rate limits per plan, per API |

Voice Agents (agents, deployments, campaigns, analytics) are **not** in this server — Sarvam hosts a separate Voice Agents MCP at `https://mcp.sarvam.ai/voice-agents` (OAuth).

**Provisioned Throughput models** (`deepseekv4-pro`, `kimi-k3.1-pro`, `clef`, `embeddinggemma-2`) are not self-serve: contact Sarvam support ([support@sarvam.ai](mailto:support@sarvam.ai), [docs](https://docs.sarvam.ai/api/getting-started/help)) with the model you need and your expected volume. Without access `deepseekv4-pro` returns 400 and the others 404; `sarvam_tools_list_models` shows which your key can use. The MCP turns those errors into this guidance. Exhausted credits surface as a quota error (HTTP 402).

## Configuration

| Env var | Default | Description |
|---|---|---|
| `SARVAM_API_KEY` | — | Required. API key from indus.sarvam.ai. |
| `SARVAM_API_BASE_URL` | `https://api.sarvam.ai` | Override for testing/staging. |
| `SARVAM_MCP_BASE_PATH` | `~/Desktop` | Where audio/document files land. |
| `SARVAM_AUDIO_OUTPUT_MODE` | `files` | `files` \| `resources` \| `both`. |

### Running the HTTP (hosted) server yourself

```bash
sarvam-mcp --transport http --port 8000 --public-url https://mcp.example.com
# or: docker build -t sarvam-mcp-server . && docker run -p 8000:8000 -e SARVAM_MCP_SIGNING_SECRET=$(openssl rand -hex 32) sarvam-mcp-server
```

Endpoints: `POST /mcp` (MCP, stateless Streamable HTTP), `GET /health`, `GET /files/<token>/<name>` (signed downloads), `PUT /uploads/<token>` (signed uploads).

| Env var | Default | Purpose |
|---|---|---|
| `SARVAM_MCP_TRANSPORT` | `stdio` | `http` runs the hosted server (same as `--transport http`) |
| `SARVAM_MCP_PUBLIC_URL` | `http://localhost:<port>` | Public base URL used in upload/download links |
| `SARVAM_MCP_SIGNING_SECRET` | random per process | HMAC key for links. **Set it, and share it across replicas** |
| `SARVAM_MCP_STORE_DIR` | `$TMPDIR/sarvam-mcp-store` | Uploads + outputs. Must be a **shared volume** when running several replicas |
| `SARVAM_MCP_FILE_TTL_SECONDS` | `3600` | Lifetime of links and stored files |
| `SARVAM_MCP_MAX_UPLOAD_BYTES` | `104857600` | Upload / URL-fetch size cap |
| `SARVAM_MCP_RATE_LIMIT_RPS` / `_BURST` | `10` / `60` | Tool calls per API key (`0` disables) |
| `SARVAM_MCP_ALLOWED_ORIGINS` | the public URL's origin | Browser `Origin`s allowed (others get 403) |
| `SARVAM_MCP_ALLOW_QUERY_API_KEY` | `false` | Accept `?api_key=` for header-less clients (query strings show up in access logs) |
| `SARVAM_MCP_ALLOW_PRIVATE_URLS` | `false` | Let tools fetch private/loopback URLs. Local testing only |

In HTTP mode the server ignores `SARVAM_API_KEY` and `~/.sarvam/credentials`. Each request must carry its caller's key.

## Two namespaces

The server exposes tools across two namespaces:

- **`sarvam_tools_*`** — *runtime* tools. Call Sarvam APIs to do things (transcribe, speak, translate, etc.).
- **`sarvam_code_*`** — *builder* tools. Help you write code that uses Sarvam: docs, endpoint shapes, language lists, code snippets, starter projects.

## Development

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
pytest -q
mcp dev src/sarvam_mcp/server.py
```
