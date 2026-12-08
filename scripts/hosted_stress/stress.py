"""Exhaustive live stress test of every tool on the hosted Sarvam MCP server.

Live stress test of every tool on a hosted Sarvam MCP server (real API calls, uses credits).

Setup:  uv run --with reportlab --with pillow --with python-docx python scripts/hosted_stress/mkassets.py
Run:    SARVAM_API_KEY=sk_... python scripts/hosted_stress/stress.py [MCP_URL] [--only=substr,substr]
Writes results/<n>_<label>.json + results/_summary.json and prints a compact table.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import struct
import sys
import time
import wave
from pathlib import Path

import httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

URL = next((a for a in sys.argv[1:] if a.startswith("http")), "http://localhost:8765/mcp")
ONLY = next((a.split("=", 1)[1].split(",") for a in sys.argv[1:] if a.startswith("--only=")), None)
KEY = os.environ["SARVAM_API_KEY"]
HERE = Path(__file__).parent
ASSETS = HERE / "assets"
OUT = HERE / "results"
OUT.mkdir(exist_ok=True)
RESULTS: list[dict] = []
CTX: dict = {}  # shared ids between cases


def shrink(o, depth=0):
    if isinstance(o, str):
        return o if len(o) <= 240 else f"{o[:200]}…<{len(o)} chars>"
    if isinstance(o, list):
        out = [shrink(x, depth + 1) for x in o[:4]]
        return out + [f"…+{len(o) - 4} more"] if len(o) > 4 else out
    if isinstance(o, dict):
        return {k: shrink(v, depth + 1) for k, v in o.items() if k != "observability"}
    return o


class H:
    def __init__(self, c: Client):
        self.c = c

    async def call(self, label, tool, args, expect="ok", timeout=300):
        if ONLY and not any(s in label or s in tool for s in ONLY):
            return None
        t0 = time.monotonic()
        try:
            r = await asyncio.wait_for(self.c.call_tool(tool, args, raise_on_error=False), timeout)
            dt = time.monotonic() - t0
            raw = r.content[0].text if r.content else ""
            if r.is_error:
                data, err = None, raw
            else:
                sc = r.structured_content
                data = (sc["result"] if set(sc) == {"result"} else sc) if isinstance(sc, dict) else (json.loads(raw) if raw.startswith(("{", "[")) else raw)
                err = None
            size = len(raw.encode())
        except Exception as exc:  # transport-level failure
            dt, data, err, size = time.monotonic() - t0, None, f"EXC {type(exc).__name__}: {exc}", 0
        status = "ok" if err is None else "error"
        rec = {
            "label": label, "tool": tool, "status": status, "expected": expect,
            "pass": status == expect, "secs": round(dt, 2), "bytes": size,
            "error": (err or "")[:600] or None, "summary": shrink(data),
        }
        RESULTS.append(rec)
        n = len(RESULTS)
        (OUT / f"{n:03d}_{label}.json").write_text(json.dumps({"args": shrink(args), "data": data, "error": err}, ensure_ascii=False, indent=1, default=str))
        mark = "PASS" if rec["pass"] else "FAIL"
        brief = (err or json.dumps(shrink(data), ensure_ascii=False))[:150].replace("\n", " ")
        print(f"{mark} {label:42s} {status:5s} {dt:6.1f}s {size:>8}B  {brief}", flush=True)
        return data

    async def upload(self, name, body: bytes):
        up = await self.call(f"upload:{name}", "sarvam_tools_upload_file", {"filename": name})
        r = httpx.put(up["upload_url"], content=body, timeout=120)
        assert r.status_code == 200, r.text
        return up["file_ref"]


def wav_info(b: bytes):
    with wave.open(io.BytesIO(b)) as w:
        return w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes() / w.getframerate()


def concat_wavs(blobs: list[bytes]) -> bytes:
    frames, params = [], None
    for b in blobs:
        with wave.open(io.BytesIO(b)) as w:
            params = params or w.getparams()
            frames.append(w.readframes(w.getnframes()))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams(params)
        w.writeframes(b"".join(frames))
    return buf.getvalue()


def dl(url):
    r = httpx.get(url, timeout=120)
    r.raise_for_status()
    return r.content


HI = "नमस्ते, मेरा नाम प्रिया है। आज मौसम बहुत अच्छा है और हम बेंगलुरु में एक बैठक के लिए जा रहे हैं।"
EN = "Hello everyone, welcome to the quarterly review. Revenue grew by eighteen percent and we hired forty engineers."
TA = "வணக்கம், இன்று நாம் புதிய திட்டத்தைப் பற்றி பேசப் போகிறோம்."


async def main():
    headers = {"Authorization": f"Bearer {KEY}"}
    async with Client(StreamableHttpTransport(URL, headers=headers), timeout=600) as c:
        h = H(c)
        A: dict = {}

        # ------------------------------------------------------------ TTS
        r = await h.call("tts:hi-default", "sarvam_tools_tts_speak", {"text": HI, "target_language_code": "hi-IN"})
        A["hi"] = dl(r["download_url"]) if r else None
        r = await h.call("tts:en-16k", "sarvam_tools_tts_speak", {"text": EN, "target_language_code": "en-IN", "speech_sample_rate": 16000})
        A["en16k"] = dl(r["download_url"]) if r else None
        if A["en16k"]:
            print("   en16k wav:", wav_info(A["en16k"]))
        r = await h.call("tts:ta", "sarvam_tools_tts_speak", {"text": TA, "target_language_code": "ta-IN"})
        A["ta"] = dl(r["download_url"]) if r else None
        r = await h.call("tts:mp3", "sarvam_tools_tts_speak", {"text": EN, "target_language_code": "en-IN", "output_audio_codec": "mp3"})
        A["mp3"] = dl(r["download_url"]) if r else None
        for codec in ["opus", "flac", "aac", "mulaw", "alaw", "linear16"]:
            await h.call(f"tts:codec-{codec}", "sarvam_tools_tts_speak", {"text": "Codec test.", "target_language_code": "en-IN", "output_audio_codec": codec})
        await h.call("tts:opus-explicit-48k", "sarvam_tools_tts_speak", {"text": "Opus at 48k.", "target_language_code": "en-IN", "output_audio_codec": "opus", "speech_sample_rate": 48000})
        await h.call("tts:48k", "sarvam_tools_tts_speak", {"text": "High sample rate.", "target_language_code": "en-IN", "speech_sample_rate": 48000})
        await h.call("tts:pace-2x", "sarvam_tools_tts_speak", {"text": EN, "target_language_code": "en-IN", "pace": 2.0})
        await h.call("tts:pace-0.5", "sarvam_tools_tts_speak", {"text": "Slow speech.", "target_language_code": "en-IN", "pace": 0.5})
        await h.call("tts:v4-flash-default", "sarvam_tools_tts_speak", {"text": "Namaste, this is bulbul v4 flash.", "target_language_code": "hi-IN", "model": "bulbul:v4-flash"})
        await h.call("tts:v4-temperature", "sarvam_tools_tts_speak", {"text": "Temperature test.", "target_language_code": "en-IN", "model": "bulbul:v4-flash", "temperature": 0.9})
        await h.call("tts:odia", "sarvam_tools_tts_speak", {"text": "ନମସ୍କାର, ଆପଣ କେମିତି ଅଛନ୍ତି?", "target_language_code": "od-IN"})
        await h.call("tts:preprocess-numbers", "sarvam_tools_tts_speak", {"text": "Call 9876543210 on 12/01/2027 for Rs 1,250.50", "target_language_code": "en-IN", "enable_preprocessing": True})
        long_text = (EN + " ") * 22
        await h.call(f"tts:long-{len(long_text)}ch", "sarvam_tools_tts_speak", {"text": long_text[:2500], "target_language_code": "en-IN"})
        await h.call("tts:over-limit-2600ch", "sarvam_tools_tts_speak", {"text": "a " * 1300, "target_language_code": "en-IN"}, expect="error")
        await h.call("tts:bad-speaker", "sarvam_tools_tts_speak", {"text": "x", "target_language_code": "en-IN", "speaker": "nobody"}, expect="error")
        await h.call("tts:v3-speaker-on-v4", "sarvam_tools_tts_speak", {"text": "x", "target_language_code": "en-IN", "speaker": "shubh", "model": "bulbul:v4-flash"}, expect="error")
        await h.call("tts:empty-text", "sarvam_tools_tts_speak", {"text": "", "target_language_code": "en-IN"}, expect="error")
        await h.call("tts_stream:hi", "sarvam_tools_tts_stream", {"text": HI, "target_language_code": "hi-IN"})
        await h.call("tts_stream:v4", "sarvam_tools_tts_stream", {"text": EN, "target_language_code": "en-IN", "model": "bulbul:v4-flash"})
        await h.call("tts_stream:long", "sarvam_tools_tts_stream", {"text": long_text[:2500], "target_language_code": "en-IN"})

        # Long audio (~60-90s) for batch / limits
        if A.get("en16k"):
            A["long"] = concat_wavs([A["en16k"]] * 8)
            print("   long wav:", wav_info(A["long"]), len(A["long"]), "bytes")

        # ------------------------------------------------------------ uploads
        R = {}
        for k, name in [("hi", "hi.wav"), ("en16k", "en16k.wav"), ("ta", "ta.wav"), ("mp3", "en.mp3"), ("long", "long.wav")]:
            if A.get(k):
                R[k] = await h.upload(name, A[k])
        R["pdf"] = await h.upload("mixed.pdf", (ASSETS / "mixed.pdf").read_bytes())
        R["png"] = await h.upload("invoice.png", (ASSETS / "invoice.png").read_bytes())
        R["docx"] = await h.upload("update.docx", (ASSETS / "update.docx").read_bytes())
        R["notes"] = await h.upload("notes.md", b"Q3 notes: churn fell to 2.1%. Next offsite is in Goa on 14 Feb. Budget owner: Anita.")
        R["json"] = await h.upload("strings.en.json", json.dumps({f"k{i}": f"Item number {i} is ready to ship" for i in range(40)} | {"nested": {"title": "Welcome back", "count": 3, "flag": True}}).encode())
        R["props"] = await h.upload("app.properties", b"# comment\ngreeting=Hello there\nfarewell=Goodbye\n\nempty=\n")
        R["garbage"] = await h.upload("garbage.wav", b"this is not audio at all" * 100)

        # ------------------------------------------------------------ STT
        await h.call("stt:hi-ref", "sarvam_tools_stt_transcribe", {"audio_path": R["hi"], "language_code": "hi-IN"})
        await h.call("stt:auto-detect", "sarvam_tools_stt_transcribe", {"audio_path": R["ta"]})
        await h.call("stt:base64", "sarvam_tools_stt_transcribe", {"audio_base64": base64.b64encode(A["en16k"]).decode(), "filename": "x.wav"})
        await h.call("stt:mp3", "sarvam_tools_stt_transcribe", {"audio_path": R["mp3"]})
        await h.call("stt:translate-mode", "sarvam_tools_stt_transcribe", {"audio_path": R["hi"], "mode": "translate"})
        await h.call("stt:translit-mode", "sarvam_tools_stt_transcribe", {"audio_path": R["hi"], "mode": "translit"})
        await h.call("stt:word-timestamps", "sarvam_tools_stt_transcribe", {"audio_path": R["en16k"], "with_timestamps": True, "timestamp_granularity": "word"})
        await h.call("stt:keyterms", "sarvam_tools_stt_transcribe", {"audio_path": R["en16k"], "keyterms": ["quarterly review", "forty engineers"]})
        await h.call("stt:saaras-v3", "sarvam_tools_stt_transcribe", {"audio_path": R["hi"], "model": "saaras:v3"})
        await h.call("stt:long-audio-sync-hint", "sarvam_tools_stt_transcribe", {"audio_path": R["long"]}, expect="error")
        await h.call("stt:garbage-audio", "sarvam_tools_stt_transcribe", {"audio_path": R["garbage"]}, expect="error")
        await h.call("stt:no-input", "sarvam_tools_stt_transcribe", {}, expect="error")
        await h.call("stt:two-inputs", "sarvam_tools_stt_transcribe", {"audio_path": R["hi"], "audio_base64": "AAAA"}, expect="error")
        await h.call("stt:bad-base64", "sarvam_tools_stt_transcribe", {"audio_base64": "!!!notbase64", "filename": "a.wav"}, expect="error")
        await h.call("stt:upload-ref-typo", "sarvam_tools_stt_transcribe", {"audio_path": "upload://doesnotexist12345678"}, expect="error")
        await h.call("stt:public-url", "sarvam_tools_stt_transcribe", {"audio_url": "https://raw.githubusercontent.com/openai/whisper/main/tests/jfk.flac"})
        await h.call("stt_rt:16k", "sarvam_tools_stt_realtime", {"audio_path": R["en16k"]})
        await h.call("stt_rt:fast-partials", "sarvam_tools_stt_realtime", {"audio_path": R["en16k"], "stream_type": "fast"})
        await h.call("stt_rt:22k-rejected", "sarvam_tools_stt_realtime", {"audio_path": R["hi"]}, expect="error")
        r = await h.call("stt_batch:submit-diarize", "sarvam_tools_stt_batch_submit", {"audio_path": R["long"], "with_diarization": True, "num_speakers": 2})
        CTX["stt_job"] = (r or {}).get("job_id")

        # ------------------------------------------------------------ text
        await h.call("translate:mayura-formal", "sarvam_tools_translate", {"input": EN, "source_language_code": "en-IN", "target_language_code": "hi-IN"})
        await h.call("translate:colloquial-female", "sarvam_tools_translate", {"input": "I am going to the market.", "source_language_code": "en-IN", "target_language_code": "hi-IN", "mode": "modern-colloquial", "speaker_gender": "Female"})
        await h.call("translate:roman-script", "sarvam_tools_translate", {"input": EN, "source_language_code": "en-IN", "target_language_code": "hi-IN", "output_script": "roman"})
        await h.call("translate:native-numerals", "sarvam_tools_translate", {"input": "I have 25 apples and 130 rupees.", "source_language_code": "en-IN", "target_language_code": "mr-IN", "numerals_format": "native"})
        await h.call("translate:auto-source", "sarvam_tools_translate", {"input": TA, "source_language_code": "auto", "target_language_code": "en-IN"})
        await h.call("translate:sarvam-to-assamese", "sarvam_tools_translate", {"input": EN, "source_language_code": "en-IN", "target_language_code": "as-IN", "model": "sarvam-translate:v1"})
        await h.call("translate:mayura-to-urdu", "sarvam_tools_translate", {"input": EN, "source_language_code": "en-IN", "target_language_code": "ur-IN"}, expect="error")
        await h.call("translate:long-1000", "sarvam_tools_translate", {"input": (EN + " ")[:1000] * 1, "source_language_code": "en-IN", "target_language_code": "ta-IN"})
        await h.call("translate:over-limit-2500", "sarvam_tools_translate", {"input": "word " * 500, "source_language_code": "en-IN", "target_language_code": "ta-IN"}, expect="error")
        await h.call("translate:empty", "sarvam_tools_translate", {"input": "", "source_language_code": "en-IN", "target_language_code": "hi-IN"}, expect="error")
        await h.call("transliterate:hi-en", "sarvam_tools_transliterate", {"input": HI, "source_language_code": "hi-IN", "target_language_code": "en-IN"})
        await h.call("transliterate:en-hi", "sarvam_tools_transliterate", {"input": "aap kaise ho", "source_language_code": "en-IN", "target_language_code": "hi-IN"})
        await h.call("transliterate:spoken-form", "sarvam_tools_transliterate", {"input": "मेरे पास 250 रुपये हैं", "source_language_code": "hi-IN", "target_language_code": "hi-IN", "spoken_form": True})
        await h.call("lid:tamil", "sarvam_tools_identify_language", {"input": TA})
        await h.call("lid:hinglish", "sarvam_tools_identify_language", {"input": "Kal meeting hai, please time pe aana"})
        await h.call("text_analytics:qa", "sarvam_tools_text_analytics", {"text": "Order #4521 for 3 laptops was delayed because of a customs hold in Chennai. Customer Rahul is upset.", "questions": [{"question": "What is the order number?", "type": "short answer"}, {"question": "Is the customer happy?", "type": "boolean"}, {"question": "Which city?", "type": "enum", "properties": {"options": ["Chennai", "Mumbai", "Delhi"]}}]})

        # ------------------------------------------------------------ LLMs
        msgs = [{"role": "user", "content": "In one sentence, what is the capital of Karnataka?"}]
        await h.call("llm:105b", "sarvam_tools_llm_complete", {"messages": msgs})
        await h.call("llm:conversations", "sarvam_tools_llm_complete", {"messages": msgs, "model": "sarvam-105b-conversations"})
        await h.call("llm:reasoning-high", "sarvam_tools_llm_complete", {"messages": [{"role": "user", "content": "If 3 pens cost 45 rupees, what do 7 cost? Answer with the number."}], "reasoning_effort": "high"})
        await h.call("llm:stream", "sarvam_tools_llm_complete", {"messages": msgs, "stream": True})
        await h.call("llm:json-mode", "sarvam_tools_llm_complete", {"messages": [{"role": "user", "content": "Return a JSON object with keys city and state for Mysuru."}], "response_format": {"type": "json_object"}})
        await h.call("llm:tool-call", "sarvam_tools_llm_complete", {"messages": [{"role": "user", "content": "What's the weather in Pune?"}], "tools": [{"type": "function", "function": {"name": "get_weather", "description": "Get weather", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}]})
        await h.call("llm:max-tokens-5", "sarvam_tools_llm_complete", {"messages": msgs, "max_tokens": 5})
        await h.call("llm:hindi", "sarvam_tools_llm_complete", {"messages": [{"role": "user", "content": "भारत की राजधानी क्या है? एक वाक्य में।"}]})
        await h.call("llm:empty-messages", "sarvam_tools_llm_complete", {"messages": []}, expect="error")
        for m in ["glm5.3-flash", "gemma4", "deepseekv4.1-flash-1017", "glm5.3"]:
            await h.call(f"chat_v2:{m}", "sarvam_tools_chat_v2_complete", {"model": m, "messages": msgs, "max_tokens": 200})
        await h.call("chat_v2:provisioned-deepseekv4-pro", "sarvam_tools_chat_v2_complete", {"model": "deepseekv4-pro", "messages": msgs}, expect="error")
        await h.call("chat_v2:logprobs", "sarvam_tools_chat_v2_complete", {"model": "sarvam-105b", "messages": msgs, "logprobs": True, "top_logprobs": 2, "max_tokens": 50})
        await h.call("responses:basic", "sarvam_tools_responses_create", {"input": "Name three rivers in India."})
        await h.call("responses:instructions", "sarvam_tools_responses_create", {"input": "Explain GST", "instructions": "Answer in under 30 words, in Hindi.", "max_output_tokens": 300})
        await h.call("responses:reasoning-summary", "sarvam_tools_responses_create", {"input": "Is 221 prime?", "reasoning_effort": "medium", "reasoning_summary": "auto"})
        await h.call("embed:default-file", "sarvam_tools_embed", {"input": ["hello", "नमस्ते", "வணக்கம்"]})
        await h.call("embed:return-vectors", "sarvam_tools_embed", {"input": "single string", "return_vectors": True})
        await h.call("embed:query-task", "sarvam_tools_embed", {"input": ["what is gst"], "task": "query"})
        await h.call("embed:base64", "sarvam_tools_embed", {"input": ["abc"], "encoding_format": "base64", "return_vectors": True})
        await h.call("embed:100-inputs", "sarvam_tools_embed", {"input": [f"sentence number {i}" for i in range(100)]})
        await h.call("models:list", "sarvam_tools_list_models", {})
        await h.call("models:get", "sarvam_tools_list_models", {"model_id": "sarvam-105b"})
        await h.call("models:get-missing", "sarvam_tools_list_models", {"model_id": "no-such-model"}, expect="error")

        # ------------------------------------------------------------ Vision
        await h.call("vision:capabilities", "sarvam_tools_vision_capabilities", {})
        await h.call("vision:parse-pdf-md", "sarvam_tools_vision_parse", {"document_path": R["pdf"]}, timeout=600)
        await h.call("vision:parse-png-json", "sarvam_tools_vision_parse", {"document_path": R["png"], "output_format": "json"}, timeout=600)
        await h.call("vision:parse-base64-html", "sarvam_tools_vision_parse", {"document_base64": base64.b64encode((ASSETS / "invoice.png").read_bytes()).decode(), "filename": "inv.png", "output_format": "html"}, timeout=600)
        await h.call("vision:extract-schema", "sarvam_tools_vision_extract", {"document_path": R["png"], "schema": {"type": "object", "properties": {"invoice_number": {"type": "string"}, "total": {"type": "string"}, "bill_to": {"type": "string"}}}}, timeout=600)
        await h.call("vision:extract-csv", "sarvam_tools_vision_extract", {"document_path": R["png"], "output_format": "csv", "schema": {"type": "object", "properties": {"total": {"type": "string"}}}}, timeout=600)
        r = await h.call("vision:classify", "sarvam_tools_vision_classify", {"document_path": R["pdf"], "categories": [{"type": "invoice", "description": "bill"}, {"type": "offer_letter"}, {"type": "kyc_form"}], "include_details": True}, timeout=600)
        await h.call("vision:split", "sarvam_tools_vision_split", {"document_path": R["pdf"], "categories": [{"type": "invoice"}, {"type": "offer_letter"}, {"type": "kyc_form"}], "classify_segments": True}, timeout=600)
        await h.call("vision:job-status-bogus", "sarvam_tools_vision_job_status", {"job_id": "nonexistent-job"}, expect="error")
        await h.call("vision:local-path", "sarvam_tools_vision_parse", {"document_path": "/Users/me/doc.pdf"}, expect="error")

        # ------------------------------------------------------------ Prism
        await h.call("prism:decide", "sarvam_tools_prism_decide", {"state": "Customer said: I want to cancel my order #882, it arrived broken.", "questions": {"intent": {"type": "choice", "instructions": "What does the customer want?", "criteria": {"cancel": "Cancel the order", "refund": "Money back", "track": "Where is my order"}}, "broken": {"type": "noul", "instructions": "Did the item arrive damaged?"}, "urgency": {"type": "score", "instructions": "How urgent?", "criteria": ["Can wait", "Today", "Now"]}}})

        # ------------------------------------------------------------ Pronunciation
        r = await h.call("pron:create", "sarvam_tools_pronunciation_create", {"entries": {"Sarvam": "सर्वम्", "GST": "जी एस टी"}, "language_code": "hi-IN"})
        did = (r or {}).get("dictionary_id")
        CTX["dict"] = did
        await h.call("pron:list", "sarvam_tools_pronunciation_list", {})
        if did:
            await h.call("pron:get", "sarvam_tools_pronunciation_get", {"dictionary_id": did})
            await h.call("pron:update", "sarvam_tools_pronunciation_update", {"dictionary_id": did, "entries": {"Sarvam": "सर्वम", "API": "ए पी आई"}})
            await h.call("tts:with-dict", "sarvam_tools_tts_speak", {"text": "Sarvam API par GST lagta hai.", "target_language_code": "hi-IN", "dict_id": did})
            await h.call("pron:delete", "sarvam_tools_pronunciation_delete", {"dictionary_id": did})
        await h.call("pron:get-missing", "sarvam_tools_pronunciation_get", {"dictionary_id": "nope"}, expect="error")

        # ------------------------------------------------------------ Dictate
        await h.call("dictate:clip-hi", "sarvam_tools_dictate_clip", {"audio_path": R["hi"]})
        await h.call("dictate:clip-rules", "sarvam_tools_dictate_clip", {"audio_path": R["en16k"], "style_preset": "clean", "style_rules": "Write numbers as digits.", "vocabulary": [{"word": "Sarvam", "sounds_like": ["sarvum"]}], "output_rules": "Summarise in 1 bullet."})
        await h.call("dictate:clip-verbatim", "sarvam_tools_dictate_clip", {"audio_path": R["en16k"], "mode": "verbatim"})
        r = await h.call("dictate:job-submit", "sarvam_tools_dictate_job_submit", {"audio_path": R["long"]})
        CTX["dictate_job"] = (r or {}).get("job_id")

        # ------------------------------------------------------------ Voice cloning
        r = await h.call("clone:create", "sarvam_tools_cloned_voice_create", {"name": f"stress-{int(time.time())}", "language": "en-IN", "audio_path": R["long"], "gender": "female"})
        vid = None
        if isinstance(r, dict):
            vid = r.get("voice_id") or (r.get("voice") or {}).get("voice_id") or r.get("id")
        CTX["voice"] = vid
        await h.call("clone:list", "sarvam_tools_cloned_voice_list", {"limit": 5})
        if vid:
            await h.call("clone:get", "sarvam_tools_cloned_voice_get", {"voice_id": vid})
            r = await h.call("clone:speak-voice-id", "sarvam_tools_cloned_voice_speak", {"text": "This is my cloned voice speaking.", "voice_id": vid})
            if r and r.get("download_url"):
                ref = await h.upload("cloned.wav", dl(r["download_url"]))
                await h.call("clone:watermark-detect", "sarvam_tools_cloned_voice_watermark_detect", {"audio_path": ref})
        await h.call("clone:speak-ref-audio", "sarvam_tools_cloned_voice_speak", {"text": "Zero shot cloning from a reference.", "ref_audio_path": R["en16k"], "language_code": "en-IN"})
        await h.call("clone:speak-ref-too-long", "sarvam_tools_cloned_voice_speak", {"text": "x", "ref_audio_path": R["long"]}, expect="error")
        await h.call("clone:watermark-plain-tts", "sarvam_tools_cloned_voice_watermark_detect", {"audio_path": R["hi"]})
        if vid:
            await h.call("clone:delete", "sarvam_tools_cloned_voice_delete", {"voice_id": vid})

        # ------------------------------------------------------------ Doc translate + dubbing
        r = await h.call("doctr:submit-docx", "sarvam_tools_document_translate", {"document_path": R["docx"], "source_language_code": "en-IN", "target_language_codes": ["hi-IN", "ta-IN"]}, timeout=600)
        CTX["doc_job"] = (r or {}).get("job_id")
        r = await h.call("dubbing:submit", "sarvam_tools_dubbing_submit", {"media_path": R["en16k"], "src_lang": "en-IN", "target_langs": ["hi-IN"], "export_options": ["audio", "srt"]}, timeout=600)
        CTX["dub_job"] = (r or {}).get("job_id")

        # ------------------------------------------------------------ Workflows
        await h.call("wf:voice-hi", "sarvam_tools_voice", {"audio_path": R["hi"]})
        await h.call("wf:voice-reply-ta", "sarvam_tools_voice", {"audio_path": R["en16k"], "reply_language": "ta-IN", "tts_model": "bulbul:v4-flash"})
        await h.call("wf:dub-hi-to-ta", "sarvam_tools_dub", {"audio_path": R["hi"], "target_language_code": "ta-IN"})
        await h.call("wf:dub-long-batch-fallback", "sarvam_tools_dub", {"audio_path": R["long"], "target_language_code": "hi-IN"})
        await h.call("wf:recall-long-audio", "sarvam_tools_recall", {"question": "How many engineers were hired and how much did revenue grow?", "paths": [R["long"]]})
        await h.call("wf:localize-json-40", "sarvam_tools_localize", {"source_path": R["json"], "target_language_code": "hi-IN"})
        await h.call("wf:localize-props", "sarvam_tools_localize", {"source_path": R["props"], "target_language_code": "kn-IN"})
        await h.call("wf:localize-output-path", "sarvam_tools_localize", {"source_path": R["props"], "target_language_code": "kn-IN", "output_path": "/tmp/x.properties"}, expect="error")
        await h.call("wf:recall-mixed", "sarvam_tools_recall", {"question": "Where is the offsite and what was said about revenue?", "paths": [R["notes"], R["en16k"]]})
        await h.call("wf:recall-pdf-unsupported", "sarvam_tools_recall", {"question": "What is the total?", "paths": [R["pdf"]]})
        await h.call("llm:stream-tool-call", "sarvam_tools_llm_complete", {"messages": [{"role": "user", "content": "What's the weather in Pune?"}], "stream": True, "tools": [{"type": "function", "function": {"name": "get_weather", "description": "Get weather", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}]})

        # ------------------------------------------------------------ code tools (no key needed, but run with key)
        await h.call("code:api_reference", "sarvam_code_api_reference", {"endpoint": "/text-to-speech"})
        for api in ["stt", "tts", "translate", "transliterate", "lid", "llm", "vision"]:
            await h.call(f"code:languages-{api}", "sarvam_code_languages", {"api": api})
        await h.call("code:speakers-v3", "sarvam_code_speakers", {})
        await h.call("code:speakers-v4", "sarvam_code_speakers", {"model": "bulbul:v4-flash"})
        await h.call("code:pricing", "sarvam_code_pricing", {})
        await h.call("code:pricing-model", "sarvam_code_pricing", {"model": "bulbul:v3", "plan": "payg"})
        await h.call("code:rate_limits", "sarvam_code_rate_limits", {})
        await h.call("code:integration", "sarvam_code_integration", {})
        await h.call("code:integration-livekit", "sarvam_code_integration", {"name": "livekit"})
        for api in ["stt", "tts", "translate", "llm", "chat_v2", "responses", "decisions", "embeddings"]:
            await h.call(f"code:snippet-{api}", "sarvam_code_snippet", {"api": api, "language": "python"})
        await h.call("code:snippet-ts-curl", "sarvam_code_snippet", {"api": "tts", "language": "curl"})
        await h.call("code:recommend", "sarvam_code_recommend_model", {"task_description": "real-time Hindi voice bot for a bank call center"})
        await h.call("code:validate-ok", "sarvam_code_validate_request", {"endpoint": "/text-to-speech", "body": {"text": "hi", "target_language_code": "hi-IN", "model": "bulbul:v3", "speaker": "shubh"}})
        await h.call("code:validate-bad", "sarvam_code_validate_request", {"endpoint": "/translate", "body": {"input": "hi"}})

        # ------------------------------------------------------------ async job polling
        async def poll(label, tool, args, done, tries=40, every=15):
            for i in range(tries):
                r = await h.call(f"{label}#{i}", tool, args, expect="ok") if i in (0,) or True else None
                if r is None or done(r):
                    return r
                RESULTS.pop()  # keep only the final poll in results
                await asyncio.sleep(every)
            return r

        def st(r):
            s = json.dumps(r).lower()
            return any(x in s for x in ['"completed"', '"failed"', '"error"', "partially"])

        if CTX.get("stt_job"):
            r = await poll("stt_batch:status", "sarvam_tools_stt_batch_status", {"job_id": CTX["stt_job"]}, st)
            files = (r or {}).get("output_files") or []
            if files:
                await h.call("stt_batch:download", "sarvam_tools_stt_batch_download", {"job_id": CTX["stt_job"], "files": files})
        if CTX.get("dictate_job"):
            await poll("dictate:job-status", "sarvam_tools_dictate_job_status", {"job_id": CTX["dictate_job"]}, st)
            await h.call("dictate:job-delete", "sarvam_tools_dictate_job_delete", {"job_id": CTX["dictate_job"]})
        if CTX.get("doc_job"):
            await poll("doctr:status", "sarvam_tools_document_translate_status", {"job_id": CTX["doc_job"]}, st)
            await h.call("doctr:export", "sarvam_tools_document_translate_status", {"job_id": CTX["doc_job"], "export": True})
        if CTX.get("dub_job"):
            await poll("dubbing:status", "sarvam_tools_dubbing_status", {"job_id": CTX["dub_job"]}, st, tries=60)

    # ------------------------------------------------------------ hosted-surface limits (no MCP)
    big = b"\0" * (101 * 1024 * 1024)
    async with Client(StreamableHttpTransport(URL, headers=headers)) as c:
        up = (await c.call_tool("sarvam_tools_upload_file", {"filename": "big.bin"})).structured_content
    r = httpx.put(up["upload_url"], content=big, timeout=300)
    RESULTS.append({"label": "hosted:upload-101MB", "tool": "PUT /uploads", "status": str(r.status_code), "expected": "413", "pass": r.status_code == 413, "secs": 0, "bytes": 0, "error": r.text[:200], "summary": None})
    print(("PASS" if r.status_code == 413 else "FAIL"), "hosted:upload-101MB", r.status_code)

    # Burst past the per-key rate limit
    async def ping():
        async with Client(StreamableHttpTransport(URL, headers=headers)) as c:
            return await c.call_tool("sarvam_code_pricing", {}, raise_on_error=False)
    await asyncio.sleep(8)  # let the bucket refill
    rs = await asyncio.gather(*(ping() for _ in range(40)), return_exceptions=True)
    bad40 = sum(1 for x in rs if isinstance(x, Exception) or getattr(x, "is_error", False))
    RESULTS.append({"label": "hosted:40-concurrent-sessions-ok", "tool": "*", "status": f"{bad40} failed", "expected": "0", "pass": bad40 == 0, "secs": 0, "bytes": 0, "error": None, "summary": None})
    print(("PASS" if bad40 == 0 else "FAIL"), "hosted:40-concurrent-sessions", bad40, "failed")
    async with Client(StreamableHttpTransport(URL, headers=headers)) as c:
        rs = await asyncio.gather(*(c.call_tool("sarvam_code_pricing", {}, raise_on_error=False) for _ in range(150)), return_exceptions=True)
    limited = sum(1 for x in rs if isinstance(x, Exception) or getattr(x, "is_error", False))
    msg = next((x.content[0].text if not isinstance(x, Exception) else str(x)) for x in rs if isinstance(x, Exception) or x.is_error) if limited else ""
    RESULTS.append({"label": "hosted:150-call-burst-limited", "tool": "*", "status": f"{limited} limited", "expected": ">0", "pass": 0 < limited < 150, "secs": 0, "bytes": 0, "error": msg[:200], "summary": None})
    print(("PASS" if 0 < limited < 150 else "FAIL"), "hosted:150-call-burst", limited, "limited —", msg[:160])

    (OUT / "_summary.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str))
    fails = [r for r in RESULTS if not r["pass"]]
    print(f"\n==== {len(RESULTS) - len(fails)}/{len(RESULTS)} as expected; {len(fails)} unexpected")
    for f in fails:
        print(" -", f["label"], f["status"], (f["error"] or "")[:200])


asyncio.run(main())
