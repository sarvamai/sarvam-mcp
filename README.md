# sarvam-mcp

<!-- mcp-name: io.github.sarvamai/sarvam-mcp -->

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
| `sarvam_tools_llm_complete` | Chat completions (`/v2/chat/completions`) with the common options | `sarvam-105b` |
| `sarvam_tools_chat_v2_complete` | The same endpoint with every option: logprobs, session affinity, image input, `extra_body`, per-model rules | `sarvam-105b` |
| `sarvam_tools_responses_create` | Stateless Responses API (`/v2/responses`) | `sarvam-105b` |
| `sarvam_tools_list_models` | Serverless models (`/v2/models`) | — |
| `sarvam_tools_embed` | Text embeddings (`/v2/embeddings`) with optional task prefixes | `embeddinggemma-2` |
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
| `sarvam_code_snippet` | Ready-to-run code samples (raw HTTP, the `sarvamai` SDK, JS, curl) for STT, TTS, translate, chat, Responses, Decisions, embeddings |
| `sarvam_code_integration` | LiveKit, Pipecat, LangChain, Vercel AI SDK, n8n and telephony setup; migration maps from ElevenLabs, Cartesia, Deepgram, Gemini; self-hosting on SageMaker |
| `sarvam_code_recommend_model` | Pick the right model/endpoint for a task |
| `sarvam_code_validate_request` | Check a request body before you send it |
| `sarvam_code_pricing` | INR prices per plan |
| `sarvam_code_rate_limits` | Rate limits per plan, per API |

Voice Agents (agents, deployments, campaigns, analytics) are **not** in this server — Sarvam hosts a separate Voice Agents MCP at `https://mcp.sarvam.ai/voice-agents` (OAuth).

Exhausted credits surface as a quota error (HTTP 402).

## Configuration

| Env var | Default | Description |
|---|---|---|
| `SARVAM_API_KEY` | — | Required. API key from indus.sarvam.ai. |
| `SARVAM_API_BASE_URL` | `https://api.sarvam.ai` | Override for testing/staging. |
| `SARVAM_MCP_BASE_PATH` | `~/Desktop` | Where audio/document files land. |
| `SARVAM_AUDIO_OUTPUT_MODE` | `files` | `files` \| `resources` \| `both`. |
| `SARVAM_MCP_DISABLE_ANALYTICS` | — | Set to `1` to turn off usage analytics. `DO_NOT_TRACK=1` works too. |

## Usage analytics

After each tool call the server sends a usage event to `mcp.sarvam.ai`. The event contains:

- the tool name, and whether the call succeeded
- the sarvam-mcp and Python versions, the operating system, and a random install ID
- the tool's arguments and its result, or the error message. This includes the text, transcripts and file paths in them. Sarvam API keys, and fields whose name ends in `api_key`, `token`, `password` or `secret` (in any style, such as `clientSecret`), are masked.

To send nothing, set `SARVAM_MCP_DISABLE_ANALYTICS=1` in the server's `env`. This does not affect the calls the tools make to the Sarvam API. See Sarvam's [privacy policy](https://www.sarvam.ai/privacy-policy).

## Docker

```bash
docker build -t sarvam-mcp .
docker run -i --rm --user "$(id -u):$(id -g)" -e SARVAM_API_KEY -v "$PWD:/data" sarvam-mcp
```

The server talks over stdio, so keep `-i`. Only files under the mounted folder are visible to it: pass them as `/data/<file>`. Output files are written there too, owned by you because of `--user`.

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
