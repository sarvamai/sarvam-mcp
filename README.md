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

For detailed step-by-step instructions per environment — Cursor (one-click install), VS Code, Claude Code, Claude Desktop, Windsurf, Zed, Codex CLI, Gemini CLI, Cline, Continue, LM Studio — plus verification and troubleshooting, see **[docs/INSTALLATION.md](docs/INSTALLATION.md)**.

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
