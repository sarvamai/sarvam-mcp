"""Code snippets for the most-used Sarvam APIs.

Raw-HTTP snippets were verified against api.sarvam.ai on 2026-04-27; request shapes were
re-checked against docs.sarvam.ai on 2026-12-02 (new: Chat V2, Responses, Decisions,
embeddings, and `python-sdk` variants built from the docs' own `sarvamai` examples).
Update when model defaults shift.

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
    data  = {"model": "saaras:v4", "mode": "transcribe", "language_code": "hi-IN"}
    # Word timings: add "timestamp_granularity": "word" and read resp.json()["words"].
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
form.set("mode", "transcribe");
form.set("language_code", "hi-IN");
// Word timings: form.set("timestamp_granularity", "word") and read data.words.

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
  -F "mode=transcribe" \\
  -F "language_code=hi-IN" \\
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
"""Chat with Sarvam-105B on /v2/chat/completions (OpenAI-compatible).

sarvam-105b reasons by default and reasoning tokens count against max_tokens, so omit
max_tokens or set it high; a small cap can return empty content. Send
"reasoning_effort": "none" to turn reasoning off.
"""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]
MODEL = "sarvam-105b"

resp = httpx.post(
    "https://api.sarvam.ai/v2/chat/completions",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "You are a concise Indic-language assistant."},
            {"role": "user",   "content": "Translate 'good morning' into Tamil and Marathi."},
        ],
        "temperature": 0.3,
    },
    timeout=60.0,
)
resp.raise_for_status()
print(resp.json()["choices"][0]["message"]["content"])
'''

JS_LLM = '''\
// sarvam-105b reasons by default and reasoning counts against max_tokens, so omit it or set it high.
const API_KEY = process.env.SARVAM_API_KEY;
const MODEL = "sarvam-105b";
const resp = await fetch("https://api.sarvam.ai/v2/chat/completions", {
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
  }),
});
const data = await resp.json();
console.log(data.choices[0].message.content);
'''

CURL_LLM = '''\
curl -sS https://api.sarvam.ai/v2/chat/completions \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "sarvam-105b",
    "messages": [
      {"role": "user", "content": "Translate good morning to Tamil"}
    ]
  }' | jq -r '.choices[0].message.content'
'''

PY_CHAT_V2 = '''\
"""Chat Completion V2: sarvam-105b and the open-weight Token Factory models."""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/v2/chat/completions",
    headers={"api-subscription-key": API_KEY},
    json={
        # Or sarvam-105b, glm5.3-flash, gemma4, qwen38-27b, deepseekv4.1-flash-1214, …
        "model": "glm5.3",
        "messages": [{"role": "user", "content": "Explain photosynthesis briefly."}],
        # glm5.3's own defaults (max effort, 2048 tokens) can return an empty answer.
        "reasoning_effort": "high",
        "max_tokens": 16384,
    },
    timeout=600.0,  # a long reply can take minutes
)
resp.raise_for_status()
print(resp.json()["choices"][0]["message"]["content"])
'''

CURL_CHAT_V2 = '''\
curl -sS https://api.sarvam.ai/v2/chat/completions \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "glm5.3",
    "messages": [{"role": "user", "content": "Explain photosynthesis briefly."}],
    "reasoning_effort": "high",
    "max_tokens": 16384
  }' | jq -r '.choices[0].message.content'
'''

PY_RESPONSES = '''\
"""Responses API (stateless): store must be false; replay the conversation in `input`."""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/v2/responses",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": "glm5.3",
        "input": "Explain database indexing in three short points.",
        "store": False,
        # glm5.3's own defaults (max effort, 2048 tokens) can return an empty answer.
        "reasoning": {"effort": "high"},
        "max_output_tokens": 16384,
    },
    timeout=600.0,  # a long reply can take minutes
)
resp.raise_for_status()
for item in resp.json()["output"]:
    if item.get("type") == "message":
        print("".join(part.get("text", "") for part in item["content"]))
'''

CURL_RESPONSES = '''\
curl -sS https://api.sarvam.ai/v2/responses \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "glm5.3",
    "input": "Explain database indexing in three short points.",
    "store": false,
    "reasoning": {"effort": "high"},
    "max_output_tokens": 16384
  }' | jq '.output'
'''

PY_DECISIONS = '''\
"""Decisions API (Sarvam Prism): calibrated probabilities, no generated text."""
import os, httpx

API_KEY = os.environ["SARVAM_API_KEY"]

resp = httpx.post(
    "https://api.sarvam.ai/v2/systemone",
    headers={"api-subscription-key": API_KEY},
    json={
        "model": "sarvam-prism",
        "state": "My Stripe integration stopped working and all checkout payments are failing.",
        # Ask everything about one input in one call: the state is billed once.
        "questions": {
            "urgent": {"type": "noul", "instructions": "Is this urgent and revenue-impacting?"},
            "department": {
                "type": "choice",
                "instructions": "Which team should handle this?",
                "criteria": {
                    "billing": "Payments or invoices",
                    "technical": "Bugs or outages",
                    "sales": "New business enquiries",
                },
            },
            "severity": {
                "type": "score",
                "instructions": "Rate the severity.",
                "criteria": ["trivial", "minor", "moderate", "major", "critical"],  # lowest first
            },
        },
    },
    timeout=60.0,
)
resp.raise_for_status()
answers = resp.json()["answers"]
print(answers["urgent"]["noul"], answers["department"]["choice"], answers["severity"]["score"])
'''

CURL_DECISIONS = '''\
curl -sS https://api.sarvam.ai/v2/systemone \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "sarvam-prism",
    "state": "The customer asked for a refund within the 30-day window.",
    "questions": {
      "refund": {"type": "noul", "instructions": "Should we approve the refund?"}
    }
  }' | jq '.answers'
'''

PY_EMBEDDINGS = '''\
"""Embeddings with embeddinggemma-2.

768-dim vectors. Prefix queries and documents with the task prompts shown below.
"""
import os
from openai import OpenAI  # the OpenAI SDK works against Sarvam's /v2 base URL

client = OpenAI(api_key=os.environ["SARVAM_API_KEY"], base_url="https://api.sarvam.ai/v2")

response = client.embeddings.create(
    model="embeddinggemma-2",
    input=[
        "task: search result | query: how do I reset my password",
        "title: none | text: To reset your password, open Settings > Security.",
    ],
)
query, document = (item.embedding for item in response.data)
print(f"cosine similarity: {sum(q * d for q, d in zip(query, document)):.3f}")
'''

CURL_EMBEDDINGS = '''\
curl -sS https://api.sarvam.ai/v2/embeddings \\
  -H "api-subscription-key: $SARVAM_API_KEY" \\
  -H "content-type: application/json" \\
  -d '{
    "model": "embeddinggemma-2",
    "input": [
      "task: search result | query: how do I reset my password",
      "title: none | text: To reset your password, open Settings > Security."
    ]
  }' | jq '.data[].embedding | length'
'''

# ---- Official Python SDK (pip install -U sarvamai): shapes from docs.sarvam.ai examples.

SDK_HEADER = '''\
import os
from sarvamai import SarvamAI  # pip install -U sarvamai (>= 0.1.50 for timestamp_granularity)

client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])
'''

SDK_STT = SDK_HEADER + '''
with open("audio.wav", "rb") as audio:
    response = client.speech_to_text.transcribe(
        file=audio,
        model="saaras:v4",
        mode="transcribe",  # or translate, verbatim, translit, codemix
        language_code="hi-IN",
    )
print(response.transcript)
# Long audio (>30 s): client.speech_to_text_job.create_job(...).
# Live audio: client.speech_to_text_streaming.connect(...).
'''

SDK_TTS = SDK_HEADER + '''from sarvamai.play import save

response = client.text_to_speech.convert(
    text="Welcome to Sarvam AI!",
    language_code="en-IN",
    model="bulbul:v4-flash",          # recommended for new integrations
    speaker="simran_en_customer",     # see sarvam_code_speakers('bulbul:v4-flash')
)
save(response, "output.wav")
'''

SDK_TRANSLATE = SDK_HEADER + '''
response = client.text.translate(
    input="भारत एक महान देश है।",
    source_language_code="hi-IN",
    target_language_code="gu-IN",
    model="sarvam-translate:v1",  # mayura:v1 covers 11 languages with formal/colloquial modes
)
print(response.translated_text)
'''

SDK_LLM = SDK_HEADER + '''
response = client.chat.completions_v2(
    model="sarvam-105b",
    messages=[{"role": "user", "content": "What is the capital of India?"}],
)
print(response.choices[0].message.content)
'''

SDK_CHAT_V2 = SDK_HEADER + '''
response = client.chat.completions_v2(
    model="glm5.3",
    messages=[{"role": "user", "content": "Explain photosynthesis briefly."}],
    reasoning_effort="high",
    max_tokens=16384,
    request_options={"timeout_in_seconds": 600},  # long answers can take minutes
)
print(response.choices[0].message.content)
'''

SDK_RESPONSES = SDK_HEADER + '''
response = client.responses.create(
    model="glm5.3",
    input="Explain database indexing in three short points.",
    store=False,
    reasoning={"effort": "high"},
    max_output_tokens=16384,
    request_options={"timeout_in_seconds": 600},  # long answers can take minutes
)
print(response.output)
'''

SDK_DECISIONS = SDK_HEADER + '''
response = client.decisions.create(
    model="sarvam-prism",
    state="The customer asked for a refund within the 30-day window.",
    questions={"refund": {"type": "noul", "instructions": "Should we approve the refund?"}},
)
print(response.answers["refund"].noul)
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
    ("chat_v2", "curl"):         CURL_CHAT_V2,
    ("responses", "python"):     PY_RESPONSES,
    ("responses", "curl"):       CURL_RESPONSES,
    ("decisions", "python"):     PY_DECISIONS,
    ("decisions", "curl"):       CURL_DECISIONS,
    ("embeddings", "python"):    PY_EMBEDDINGS,
    ("embeddings", "curl"):      CURL_EMBEDDINGS,
    ("stt", "python-sdk"):       SDK_STT,
    ("tts", "python-sdk"):       SDK_TTS,
    ("translate", "python-sdk"): SDK_TRANSLATE,
    ("llm", "python-sdk"):       SDK_LLM,
    ("chat_v2", "python-sdk"):   SDK_CHAT_V2,
    ("responses", "python-sdk"): SDK_RESPONSES,
    ("decisions", "python-sdk"): SDK_DECISIONS,
    ("embeddings", "python-sdk"): PY_EMBEDDINGS,  # the docs use the OpenAI SDK for embeddings
}
