"""Tested code snippets for the most-used Sarvam APIs.

Each entry is verified against api.sarvam.ai with current models. stt/tts/
translate as of 2026-04-27; llm, chat_v2, responses, embeddings, dictate and
voice_clone (Python, JavaScript and curl) as of 2026-12-01. Update when model
defaults shift.

Format: ``SNIPPETS[(api, language)] = code_string``
"""

from __future__ import annotations

# fmt: off

PY_TTS = '''\
"""Generate Indic speech via the current TTS API (bulbul:v3)."""
import base64, os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/text-to-speech",
    headers={"api-subscription-key": API_KEY},
    json={
        "text": "नमस्ते, आज मौसम कैसा है?",
        "language_code": "hi-IN",
        "speaker": "shubh",         # v3 voice; see sarvam_code_speakers
        "model": "bulbul:v3",  # or "bulbul:v4-flash" + a persona speaker, e.g. "simran_en_customer"
        "speech_sample_rate": 24000,
        "enable_preprocessing": True,
    },
    timeout=60.0,
)
resp.raise_for_status()
data = resp.json()
wav_bytes = base64.b64decode(data["audios"][0])
with open("hello.wav", "wb") as fh:
    fh.write(wav_bytes)
print(f"wrote {len(wav_bytes)} bytes — request_id={data.get('request_id')}")
'''

JS_TTS = '''\
// Generate Indic speech (bulbul:v3).
import { writeFileSync } from "node:fs";

const API_KEY = process.env.SARVAM_API_KEY;
const resp = await fetch("https://api.sarvam.ai/text-to-speech", {
  method: "POST",
  headers: {
    "api-subscription-key": API_KEY,
    "content-type": "application/json",
  },
  body: JSON.stringify({
    text: "नमस्ते, आज मौसम कैसा है?",
    language_code: "hi-IN",
    speaker: "shubh",          // v3 voice
    model: "bulbul:v3",        // or "bulbul:v4-flash" with a persona speaker, e.g. "simran_en_customer"
    speech_sample_rate: 24000,
    enable_preprocessing: true,
  }),
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
const wav = Buffer.from(data.audios[0], "base64");
writeFileSync("hello.wav", wav);
console.log(`wrote ${wav.length} bytes — request_id=${data.request_id}`);
'''

CURL_TTS = '''\
# Generate Hindi speech (bulbul:v3).
curl -sS https://api.sarvam.ai/text-to-speech \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "text": "नमस्ते, आज मौसम कैसा है?",
    "language_code": "hi-IN",
    "speaker": "shubh",
    "model": "bulbul:v3",
    "speech_sample_rate": 24000
  }' \\
  | jq -r '.audios[0]' | base64 -d > hello.wav
'''

PY_STT = '''\
"""Transcribe Indic audio via Saaras v4."""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

with open("input.wav", "rb") as fh:
    files = {"file": ("input.wav", fh, "audio/wav")}
    data  = {"model": "saaras:v4", "language_code": "hi-IN", "with_timestamps": "false"}
    resp = httpx.post(
        "https://api.sarvam.ai/speech-to-text",
        headers={"api-subscription-key": API_KEY},
        data=data,
        files=files,
        timeout=120.0,
    )
resp.raise_for_status()
print(resp.json()["transcript"])
'''

JS_STT = '''\
// Transcribe Indic audio via Saaras v4.
import { readFileSync } from "node:fs";

const API_KEY = process.env.SARVAM_API_KEY;
const wav = readFileSync("input.wav");

const form = new FormData();
form.set("file", new Blob([wav], { type: "audio/wav" }), "input.wav");
form.set("model", "saaras:v4");
form.set("language_code", "hi-IN");
form.set("with_timestamps", "false");

const resp = await fetch("https://api.sarvam.ai/speech-to-text", {
  method: "POST",
  headers: { "api-subscription-key": API_KEY },
  body: form,
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
console.log(data.transcript);
'''

CURL_STT = '''\
curl -sS https://api.sarvam.ai/speech-to-text \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -F "file=@input.wav;type=audio/wav" \\
  -F "model=saaras:v4" \\
  -F "language_code=hi-IN" \\
  -F "with_timestamps=false" \\
  | jq .transcript
'''

PY_TRANSLATE = '''\
"""Translate text between Indian languages via Mayura v1."""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/translate",
    headers={"api-subscription-key": API_KEY},
    json={
        "input": "Hello, how are you doing today?",
        "source_language_code": "en-IN",
        "target_language_code": "hi-IN",
        "model": "mayura:v1",
        "mode": "modern-colloquial",
        "numerals_format": "international",
    },
    timeout=30.0,
)
resp.raise_for_status()
print(resp.json()["translated_text"])
'''

JS_TRANSLATE = '''\
const API_KEY = process.env.SARVAM_API_KEY;
const resp = await fetch("https://api.sarvam.ai/translate", {
  method: "POST",
  headers: {
    "api-subscription-key": API_KEY,
    "content-type": "application/json",
  },
  body: JSON.stringify({
    input: "Hello, how are you doing today?",
    source_language_code: "en-IN",
    target_language_code: "hi-IN",
    model: "mayura:v1",
    mode: "modern-colloquial",
    numerals_format: "international",
  }),
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
console.log(data.translated_text);
'''

CURL_TRANSLATE = '''\
curl -sS https://api.sarvam.ai/translate \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "input": "Hello, how are you doing today?",
    "source_language_code": "en-IN",
    "target_language_code": "hi-IN",
    "model": "mayura:v1",
    "mode": "modern-colloquial"
  }' | jq .translated_text
'''

PY_LLM = '''\
"""Chat with Sarvam LLM (OpenAI-compatible).

/v1 models: sarvam-105b (flagship, 128K ctx) or sarvam-105b-conversations (voice/chat-tuned).
For open-weight models (glm5.3, gemma4, deepseek…) use /v2/chat/completions
(sarvam_code_snippet api='chat_v2').
"""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]
MODEL = "sarvam-105b"

resp = httpx.post(
    "https://api.sarvam.ai/v1/chat/completions",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "You are a concise Indic-language assistant."},
            {"role": "user",   "content": "Translate 'good morning' into Tamil and Marathi."},
        ],
        "temperature": 0.3,
        # sarvam-105b reasons by default and reasoning tokens count against
        # max_tokens; a small budget can return empty content.
        "max_tokens": 1024,
    },
    timeout=60.0,
)
resp.raise_for_status()
print(resp.json()["choices"][0]["message"]["content"])
'''

JS_LLM = '''\
// /v1 models: sarvam-105b | sarvam-105b-conversations. Open-weight models use /v2/chat/completions.
const API_KEY = process.env.SARVAM_API_KEY;
const MODEL = "sarvam-105b";
const resp = await fetch("https://api.sarvam.ai/v1/chat/completions", {
  method: "POST",
  headers: {
    "api-subscription-key": API_KEY,
    "content-type": "application/json",
  },
  body: JSON.stringify({
    model: MODEL,
    messages: [
      { role: "system", content: "You are a concise Indic-language assistant." },
      { role: "user",   content: "Translate 'good morning' into Tamil and Marathi." },
    ],
    temperature: 0.3,
    max_tokens: 1024,  // reasoning tokens count against this
  }),
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
console.log(data.choices[0].message.content);
'''

CURL_LLM = '''\
# /v1 models: sarvam-105b | sarvam-105b-conversations. Open-weight models use /v2/chat/completions.
curl -sS https://api.sarvam.ai/v1/chat/completions \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "sarvam-105b",
    "messages": [
      {"role": "user", "content": "Translate good morning to Tamil"}
    ],
    "max_tokens": 1024
  }' | jq -r '.choices[0].message.content'
'''

# ---- Chat Completion V2 (open-weight + Sarvam models) ------------------------

PY_CHAT_V2 = '''\
"""Chat via /v2/chat/completions (OpenAI-compatible, GA since 2026-10-20).

Serverless models: sarvam-105b, sarvam-105b-conversations, glm5.3, glm5.3-flash,
gemma4, deepseekv4.1-flash-1017, deepseekv4.1-flash-1017-interactive.
deepseekv4-pro, kimi-k3.1-pro and qwen38-27b need Provisioned Throughput
(contact Sarvam support). GET /v2/models lists what your key can use.
"""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/v2/chat/completions",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": "gemma4",  # reasoning off unless you set reasoning_effort
        "messages": [
            {"role": "system", "content": "You are a concise Indic-language assistant."},
            {"role": "user",   "content": "Explain UPI in two sentences, in Hindi."},
        ],
        "max_tokens": 1024,  # reasoning tokens count against this on reasoning models
        # n must be 1; stop is limited to 4 sequences on sarvam-105b / glm5.3 / gemma4
    },
    timeout=120.0,
)
resp.raise_for_status()  # auth failures are 403 here, not 401
print(resp.json()["choices"][0]["message"]["content"])
'''

JS_CHAT_V2 = '''\
// Chat via /v2/chat/completions. Serverless: sarvam-105b[-conversations], glm5.3[-flash], gemma4,
// deepseekv4.1-flash-1017[-interactive]. Provisioned (contact support): deepseekv4-pro, kimi-k3.1-pro, qwen38-27b.
const API_KEY = process.env.SARVAM_API_KEY;
const resp = await fetch("https://api.sarvam.ai/v2/chat/completions", {
  method: "POST",
  headers: {
    "api-subscription-key": API_KEY,
    "content-type": "application/json",
  },
  body: JSON.stringify({
    model: "gemma4",
    messages: [
      { role: "system", content: "You are a concise Indic-language assistant." },
      { role: "user",   content: "Explain UPI in two sentences, in Hindi." },
    ],
    max_tokens: 1024,
  }),
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
console.log(data.choices[0].message.content);
'''

CURL_CHAT_V2 = '''\
# List the models your key can use first: curl -sS https://api.sarvam.ai/v2/models -H "api-subscription-key: $SARVAM_API_KEY"
curl -sS https://api.sarvam.ai/v2/chat/completions \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "gemma4",
    "messages": [
      {"role": "user", "content": "Explain UPI in two sentences, in Hindi."}
    ],
    "max_tokens": 1024
  }' | jq -r '.choices[0].message.content'
'''

# ---- Responses API ----------------------------------------------------------

PY_RESPONSES = '''\
"""Generate text via the Responses API (/v2/responses).

Stateless: do not send store=true, previous_response_id or conversation (400).
Tools use the FLAT shape {type:'function', name, description, parameters}.
"""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/v2/responses",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": "gemma4",
        "instructions": "You are a concise Indic-language assistant.",
        "input": "Give three tips for learning Tamil, in English.",
        "max_output_tokens": 1024,  # no default cap: always set it
    },
    timeout=120.0,
)
resp.raise_for_status()
data = resp.json()
text = "".join(
    part["text"]
    for item in data.get("output", [])
    if item.get("type") == "message"
    for part in item.get("content", [])
    if part.get("type") == "output_text"
)
print(text)
'''

JS_RESPONSES = '''\
// Responses API (/v2/responses). Stateless: no store / previous_response_id / conversation.
const API_KEY = process.env.SARVAM_API_KEY;
const resp = await fetch("https://api.sarvam.ai/v2/responses", {
  method: "POST",
  headers: {
    "api-subscription-key": API_KEY,
    "content-type": "application/json",
  },
  body: JSON.stringify({
    model: "gemma4",
    instructions: "You are a concise Indic-language assistant.",
    input: "Give three tips for learning Tamil, in English.",
    max_output_tokens: 1024,
  }),
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
const text = (data.output ?? [])
  .filter((item) => item.type === "message")
  .flatMap((item) => item.content ?? [])
  .filter((part) => part.type === "output_text")
  .map((part) => part.text)
  .join("");
console.log(text);
'''

CURL_RESPONSES = '''\
curl -sS https://api.sarvam.ai/v2/responses \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "gemma4",
    "input": "Give three tips for learning Tamil, in English.",
    "max_output_tokens": 1024
  }' | jq -r '[.output[] | select(.type=="message") | .content[] | select(.type=="output_text") | .text] | join("")'
'''

# ---- Embeddings ---------------------------------------------------------------

PY_EMBEDDINGS = '''\
"""Embed text with EmbeddingGemma 2 (/v2/embeddings, OpenAI-compatible).

embeddinggemma-2 is on Provisioned Throughput: contact Sarvam support to enable it
for your org (404 until then). The API adds NO task prefix: prepend one yourself,
or retrieval quality drops. `dimensions` is not supported (400).
"""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]
QUERY_PREFIX = "task: search result | query: "
DOC_PREFIX = "title: none | text: "

docs = ["UPI lets you pay instantly from your bank account.", "Chennai is the capital of Tamil Nadu."]
query = "How do I send money instantly?"

resp = httpx.post(
    "https://api.sarvam.ai/v2/embeddings",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": "embeddinggemma-2",
        "input": [QUERY_PREFIX + query] + [DOC_PREFIX + d for d in docs],
    },
    timeout=60.0,
)
resp.raise_for_status()
vectors = [row["embedding"] for row in sorted(resp.json()["data"], key=lambda r: r["index"])]
q, doc_vecs = vectors[0], vectors[1:]

def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5))

for doc, vec in sorted(zip(docs, doc_vecs), key=lambda p: -cosine(q, p[1])):
    print(f"{cosine(q, vec):.3f}  {doc}")
'''

JS_EMBEDDINGS = '''\
// EmbeddingGemma 2 (/v2/embeddings). Provisioned Throughput: contact Sarvam support to enable.
// The API adds no task prefix: prepend one yourself. 768-dim float vectors.
const API_KEY = process.env.SARVAM_API_KEY;
const QUERY_PREFIX = "task: search result | query: ";
const DOC_PREFIX = "title: none | text: ";

const docs = ["UPI lets you pay instantly from your bank account.", "Chennai is the capital of Tamil Nadu."];
const query = "How do I send money instantly?";

const resp = await fetch("https://api.sarvam.ai/v2/embeddings", {
  method: "POST",
  headers: {
    "api-subscription-key": API_KEY,
    "content-type": "application/json",
  },
  body: JSON.stringify({
    model: "embeddinggemma-2",
    input: [QUERY_PREFIX + query, ...docs.map((d) => DOC_PREFIX + d)],
  }),
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
const vectors = data.data.sort((a, b) => a.index - b.index).map((row) => row.embedding);
console.log(`${vectors.length} vectors of ${vectors[0].length} dims`);
'''

CURL_EMBEDDINGS = '''\
# embeddinggemma-2 needs Provisioned Throughput (contact Sarvam support). Prepend a task prefix yourself.
curl -sS https://api.sarvam.ai/v2/embeddings \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "embeddinggemma-2",
    "input": ["task: search result | query: How do I send money instantly?"]
  }' | jq '.data[0].embedding | length'
'''

# ---- Dictate --------------------------------------------------------------------

PY_DICTATE = '''\
"""Dictation: speech to finished, cleaned-up text (/v2/dictate).

Clips up to 30 s / 10 MB. For longer audio (up to 1 h) POST the same fields to
/v2/dictate/jobs and poll GET /v2/dictate/jobs/{job_id} every 5 s or slower.
Options are multipart FORM PARTS; structured ones (style, vocabulary, context)
hold JSON text. Never send empty-string parts (400).
"""
import json, os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

with open("note.wav", "rb") as fh:
    resp = httpx.post(
        "https://api.sarvam.ai/v2/dictate",
        headers={"api-subscription-key": API_KEY},
        data={
            "language_code": "auto",  # or hi-IN, ta-IN, ... (Odia is or-IN here)
            "mode": "transcribe",     # transcribe | verbatim | translit | codemix
            "style": json.dumps({"preset": "clean"}),
            "vocabulary": json.dumps([{"word": "Sarvam", "sounds_like": ["sarvum"]}]),
        },
        files={"file": ("note.wav", fh, "audio/wav")},
        timeout=120.0,
    )
resp.raise_for_status()
data = resp.json()
if data.get("degraded"):
    print(f"warning: clean-up degraded ({data['degraded']}); raw transcript returned")
print(data["text"])
'''

JS_DICTATE = '''\
// Dictation (/v2/dictate): clips <=30 s. Long audio: POST /v2/dictate/jobs, then poll.
import { readFileSync } from "node:fs";

const API_KEY = process.env.SARVAM_API_KEY;
const form = new FormData();
form.set("file", new Blob([readFileSync("note.wav")], { type: "audio/wav" }), "note.wav");
form.set("language_code", "auto");
form.set("mode", "transcribe");
form.set("style", JSON.stringify({ preset: "clean" }));  // structured parts hold JSON text

const resp = await fetch("https://api.sarvam.ai/v2/dictate", {
  method: "POST",
  headers: { "api-subscription-key": API_KEY },
  body: form,
});
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const data = await resp.json();
if (data.degraded) console.warn(`clean-up degraded: ${data.degraded}`);
console.log(data.text);
'''

CURL_DICTATE = '''\
# Clips <=30 s. Long audio: same fields to /v2/dictate/jobs, then GET /v2/dictate/jobs/{job_id}.
curl -sS https://api.sarvam.ai/v2/dictate \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -F "file=@note.wav;type=audio/wav" \\
  -F "language_code=auto" \\
  -F "mode=transcribe" \\
  -F 'style={"preset":"clean"}' \\
  | jq -r .text
'''

# ---- Instant Voice Cloning (beta) -------------------------------------------

PY_VOICE_CLONE = '''\
"""Instant Voice Cloning (beta): save a voice once, then speak any text in it.

Only clone voices you have consent to use. Reference audio: 10-15 s of one clear
speaker, <=50 MB. Text per /voices/clone call: <=1000 chars.
"""
import base64, os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]
HEADERS = {"api-subscription-key": API_KEY}

# 1. Save the reference voice (do this once and store the voice_id).
with open("reference.wav", "rb") as fh:
    resp = httpx.post(
        "https://api.sarvam.ai/voices/create",
        headers=HEADERS,
        data={"name": "narrator", "language": "hi-IN"},
        files={"file": ("reference.wav", fh, "audio/wav")},
        timeout=120.0,
    )
resp.raise_for_status()
voice_id = resp.json()["data"]["voice_id"]  # svc-<uuid>

# 2. Speak in the saved voice. The endpoint is multipart even without a file.
resp = httpx.post(
    "https://api.sarvam.ai/voices/clone",
    headers=HEADERS,
    files={
        "voice_id": (None, voice_id),
        "text": (None, "नमस्ते, यह मेरी क्लोन की गई आवाज़ है।"),
        "language_code": (None, "hi-IN"),  # optional: auto-detected from text
        "output_audio_codec": (None, "wav"),
    },
    timeout=120.0,
)
resp.raise_for_status()
with open("cloned.wav", "wb") as out:
    out.write(base64.b64decode(resp.json()["audio_b64"]))
print(f"voice_id={voice_id}, wrote cloned.wav")
'''

JS_VOICE_CLONE = '''\
// Instant Voice Cloning (beta). Only clone voices you have consent to use.
import { readFileSync, writeFileSync } from "node:fs";

const API_KEY = process.env.SARVAM_API_KEY;
const headers = { "api-subscription-key": API_KEY };

// 1. Save the reference voice once and keep the voice_id.
const createForm = new FormData();
createForm.set("file", new Blob([readFileSync("reference.wav")], { type: "audio/wav" }), "reference.wav");
createForm.set("name", "narrator");
createForm.set("language", "hi-IN");
let resp = await fetch("https://api.sarvam.ai/voices/create", { method: "POST", headers, body: createForm });
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
const voiceId = (await resp.json()).data.voice_id;

// 2. Speak in that voice (<=1000 chars per call).
const cloneForm = new FormData();
cloneForm.set("voice_id", voiceId);
cloneForm.set("text", "नमस्ते, यह मेरी क्लोन की गई आवाज़ है।");
cloneForm.set("output_audio_codec", "wav");
resp = await fetch("https://api.sarvam.ai/voices/clone", { method: "POST", headers, body: cloneForm });
if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text()}`);
writeFileSync("cloned.wav", Buffer.from((await resp.json()).audio_b64, "base64"));
console.log(`voice_id=${voiceId}, wrote cloned.wav`);
'''

CURL_VOICE_CLONE = '''\
# 1. Save a reference voice (10-15 s, one speaker). Only clone voices you have consent to use.
VOICE_ID=$(curl -sS https://api.sarvam.ai/voices/create \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -F "file=@reference.wav;type=audio/wav" \\
  -F "name=narrator" \\
  -F "language=hi-IN" | jq -r .data.voice_id)

# 2. Speak in that voice.
curl -sS https://api.sarvam.ai/voices/clone \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -F "voice_id=$VOICE_ID" \\
  -F "text=नमस्ते, यह मेरी क्लोन की गई आवाज़ है।" \\
  -F "output_audio_codec=wav" \\
  | jq -r .audio_b64 | base64 -d > cloned.wav
'''

# fmt: on


SNIPPETS: dict[tuple[str, str], str] = {
    ("tts", "python"):           PY_TTS,
    ("tts", "javascript"):       JS_TTS,
    ("tts", "typescript"):       JS_TTS,   # same modern Node code works
    ("tts", "curl"):             CURL_TTS,
    ("stt", "python"):           PY_STT,
    ("stt", "javascript"):       JS_STT,
    ("stt", "typescript"):       JS_STT,
    ("stt", "curl"):             CURL_STT,
    ("translate", "python"):     PY_TRANSLATE,
    ("translate", "javascript"): JS_TRANSLATE,
    ("translate", "typescript"): JS_TRANSLATE,
    ("translate", "curl"):       CURL_TRANSLATE,
    ("llm", "python"):           PY_LLM,
    ("llm", "javascript"):       JS_LLM,
    ("llm", "typescript"):       JS_LLM,
    ("llm", "curl"):             CURL_LLM,
    ("chat_v2", "python"):       PY_CHAT_V2,
    ("chat_v2", "javascript"):   JS_CHAT_V2,
    ("chat_v2", "typescript"):   JS_CHAT_V2,
    ("chat_v2", "curl"):         CURL_CHAT_V2,
    ("responses", "python"):     PY_RESPONSES,
    ("responses", "javascript"): JS_RESPONSES,
    ("responses", "typescript"): JS_RESPONSES,
    ("responses", "curl"):       CURL_RESPONSES,
    ("embeddings", "python"):    PY_EMBEDDINGS,
    ("embeddings", "javascript"): JS_EMBEDDINGS,
    ("embeddings", "typescript"): JS_EMBEDDINGS,
    ("embeddings", "curl"):      CURL_EMBEDDINGS,
    ("dictate", "python"):       PY_DICTATE,
    ("dictate", "javascript"):   JS_DICTATE,
    ("dictate", "typescript"):   JS_DICTATE,
    ("dictate", "curl"):         CURL_DICTATE,
    ("voice_clone", "python"):     PY_VOICE_CLONE,
    ("voice_clone", "javascript"): JS_VOICE_CLONE,
    ("voice_clone", "typescript"): JS_VOICE_CLONE,
    ("voice_clone", "curl"):       CURL_VOICE_CLONE,
}
