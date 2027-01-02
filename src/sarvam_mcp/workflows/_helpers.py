"""Shared helpers for composite workflows.

These wrap the raw HTTP calls so workflow modules don't repeat the
multipart/JSON plumbing that lives in ``tools/*.py``. Keep them small —
they exist to compose, not to reimplement.
"""

from __future__ import annotations

import base64
import io
import re
import uuid
import wave
from pathlib import Path
from typing import Any

from sarvam_mcp._registry import ServerContext
from sarvam_mcp.audio import StoredAudio
from sarvam_mcp.observability import CallMetrics, ToolMetrics
from sarvam_mcp.tools._common import SarvamLLM, resolve_tts_speaker
from sarvam_mcp.tools.tts import MAX_TEXT_CHARS


def _audio_mime(path: Path) -> str:
    return {
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "ogg": "audio/ogg",
        "flac": "audio/flac",
        "m4a": "audio/mp4",
        "webm": "audio/webm",
    }.get(path.suffix.lower().lstrip("."), "application/octet-stream")


async def stt_transcribe(
    sc: ServerContext,
    audio_path: Path,
    *,
    language_code: str = "unknown",
    model: str = "saaras:v4",
    mode: str = "transcribe",
    metrics: ToolMetrics | None = None,
) -> tuple[str, str | None]:
    """Run STT, returning (transcript, detected_language)."""
    with audio_path.open("rb") as fh:
        files = {"file": (audio_path.name, fh, _audio_mime(audio_path))}
        data: dict[str, Any] = {
            "model": model,
            "language_code": language_code,
            "with_timestamps": "false",
        }
        if model in ("saaras:v4", "saaras:v3"):
            data["mode"] = mode
        body, call = await sc.client.post_multipart("/speech-to-text", data=data, files=files)
    if metrics is not None:
        metrics.merge(call)
    return body.get("transcript", ""), body.get("language_code")


async def translate_text(
    sc: ServerContext,
    text: str,
    *,
    source_language_code: str,
    target_language_code: str,
    model: str = "mayura:v1",
    mode: str = "formal",
    metrics: ToolMetrics | None = None,
) -> str:
    """Translate ``text`` and return the translated string."""
    # Upstream /translate accepts "auto", not "unknown".
    src = "auto" if source_language_code == "unknown" else source_language_code
    body_req: dict[str, Any] = {
        "input": text,
        "source_language_code": src,
        "target_language_code": target_language_code,
        "model": model,
        "numerals_format": "international",
    }
    if model == "mayura:v1":
        body_req["mode"] = mode
    body, call = await sc.client.post_json("/translate", json_body=body_req)
    if metrics is not None:
        metrics.merge(call)
    return body.get("translated_text", "")


def split_for_tts(text: str, limit: int = MAX_TEXT_CHARS) -> list[str]:
    """Split ``text`` into pieces the TTS API accepts, at sentence ends where possible."""
    pieces: list[str] = []
    text = text.strip()
    while len(text) > limit:
        window = text[: limit + 1]
        ends = [m.start() for m in re.finditer(r"(?<=[।॥.!?])\s|\n", window)]
        ends = ends or [m.start() for m in re.finditer(r"\s", window)]
        cut = ends[-1] if ends else limit
        pieces.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    pieces.append(text)
    # The API rejects a piece with nothing to say, such as a lone "..." or emoji.
    return [p for p in pieces if any(c.isalnum() for c in p)] or pieces


def join_wavs(wavs: list[bytes]) -> bytes:
    """Join WAV clips that share one format into a single WAV."""
    if len(wavs) == 1:
        return wavs[0]
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        for i, clip in enumerate(wavs):
            with wave.open(io.BytesIO(clip), "rb") as reader:
                if i == 0:
                    writer.setparams(reader.getparams())
                writer.writeframes(reader.readframes(reader.getnframes()))
    return out.getvalue()


async def tts_synthesize(
    sc: ServerContext,
    text: str,
    *,
    target_language_code: str,
    speaker: str | None = None,
    speech_sample_rate: int = 24000,
    model: str = "bulbul:v3",
    filename_prefix: str = "sv-out",
    metrics: ToolMetrics | None = None,
) -> StoredAudio:
    """Run TTS and persist via the configured audio sink. Long text takes several requests."""
    wavs: list[bytes] = []
    for piece in split_for_tts(text):
        body, call = await sc.client.post_json(
            "/text-to-speech",
            json_body={
                "text": piece,
                "language_code": target_language_code,
                "speaker": resolve_tts_speaker(model, speaker),
                "speech_sample_rate": speech_sample_rate,
                "model": model,
                "enable_preprocessing": True,
            },
        )
        if metrics is not None:
            metrics.merge(call)
        audios = body.get("audios") or []
        if not audios:
            raise RuntimeError(f"TTS returned no audio. Raw: {body!r}")
        wavs.append(base64.b64decode(audios[0]))
    wav = join_wavs(wavs)
    filename = f"{filename_prefix}-{uuid.uuid4().hex[:8]}.wav"
    return await sc.audio_sink.store(wav, filename=filename, mime_type="audio/wav")


async def llm_complete(
    sc: ServerContext,
    messages: list[dict[str, Any]],
    *,
    model: SarvamLLM = "sarvam-105b",
    temperature: float = 0.4,
    max_tokens: int = 600,
    reasoning_effort: str | None = None,
    metrics: ToolMetrics | None = None,
) -> tuple[str, bool]:
    """Run a chat completion, returning (assistant text, whether max_tokens cut it short)."""
    json_body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if reasoning_effort is not None:
        json_body["reasoning_effort"] = reasoning_effort
    body, call = await sc.client.generate("/v2/chat/completions", json_body=json_body)
    if metrics is not None:
        metrics.merge(call)
    choice = (body.get("choices") or [{}])[0]
    text = ((choice.get("message") or {}).get("content") or "").strip()
    return text, choice.get("finish_reason") == "length"


def merge(metrics: ToolMetrics, call: CallMetrics) -> None:
    """Convenience re-export so workflow modules don't import observability directly."""
    metrics.merge(call)


## helper function for subtitle tool 
async def stt_transcribe_with_timestamps(
    sc: ServerContext,
    audio_path: Path,
    *,
    language_code: str = "unknown",
    model: str = "saaras:v3",
    mode: str = "transcribe",
    metrics: ToolMetrics | None = None,
) -> tuple[str, str | None, list[dict[str, Any]]]:
    """Run STT `with_timestamps=true`, returning (transcript, detected_language, timestamps)."""
    with audio_path.open("rb") as fh:
        files = {"file": (audio_path.name, fh, _audio_mime(audio_path))}
        data: dict[str, Any] = {
            "model": model,
            "language_code": language_code,
            "with_timestamps": "true",
        }
        if model == "saaras:v3":
            data["mode"] = mode
        body, call = await sc.client.post_multipart("/speech-to-text", data=data, files=files)
        if metrics is not None:
            metrics.merge(call)

        timestamps = body.get("timestamps") or []
        return body.get("transcript", ""), body.get("language_code"), timestamps

