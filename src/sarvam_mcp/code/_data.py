"""Hard-coded reference data for the ``sarvam_code_*`` docs tools.

These tables are the authoritative source for what an agent needs to know
when *generating* Sarvam-using code. They mirror what's encoded as enums
in ``tools/_common.py`` (single source of truth for our runtime tools)
and what's documented at docs.sarvam.ai.

Update cadence: bump these any time Sarvam adds a model/speaker/language
or changes pricing. CI will surface a diff in PR review.

Last verified live against api.sarvam.ai: 2026-10-06.
Docs-synced (not live-tested): 2026-11-23 — pricing, rate limits, Chat V2, Responses, Dictate, voice cloning.
Round 5 (2026-12-03): docs.sarvam.ai re-diffed and every change in that round live-tested
(qwen38-27b serverless, Doc AI 20-category cap / formats / must_keep_together, transliterate 11
languages, translate 'auto' mayura-only, TTS speaker optional, realtime STT or-IN, pronunciation
dictionary shape, batch STT /start).
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Languages per API. STT covers all 22 scheduled Indian languages + English;
# TTS covers a smaller set. Translate matches based on model.
# ---------------------------------------------------------------------------

ALL_LANGUAGES: list[dict[str, str]] = [
    {"code": "en-IN", "name": "English (India)", "script": "Latin"},
    {"code": "hi-IN", "name": "Hindi", "script": "Devanagari"},
    {"code": "bn-IN", "name": "Bengali", "script": "Bengali"},
    {"code": "ta-IN", "name": "Tamil", "script": "Tamil"},
    {"code": "te-IN", "name": "Telugu", "script": "Telugu"},
    {"code": "gu-IN", "name": "Gujarati", "script": "Gujarati"},
    {"code": "kn-IN", "name": "Kannada", "script": "Kannada"},
    {"code": "ml-IN", "name": "Malayalam", "script": "Malayalam"},
    {"code": "mr-IN", "name": "Marathi", "script": "Devanagari"},
    {"code": "pa-IN", "name": "Punjabi", "script": "Gurmukhi"},
    {"code": "od-IN", "name": "Odia", "script": "Odia"},
    {"code": "as-IN", "name": "Assamese", "script": "Bengali"},
    {"code": "ur-IN", "name": "Urdu", "script": "Perso-Arabic"},
    {"code": "ne-IN", "name": "Nepali", "script": "Devanagari"},
    {"code": "kok-IN", "name": "Konkani", "script": "Devanagari"},
    {"code": "ks-IN", "name": "Kashmiri", "script": "Perso-Arabic"},
    {"code": "sd-IN", "name": "Sindhi", "script": "Perso-Arabic"},
    {"code": "sa-IN", "name": "Sanskrit", "script": "Devanagari"},
    {"code": "sat-IN", "name": "Santali", "script": "Ol Chiki"},
    {"code": "mni-IN", "name": "Manipuri", "script": "Meitei"},
    {"code": "brx-IN", "name": "Bodo", "script": "Devanagari"},
    {"code": "mai-IN", "name": "Maithili", "script": "Devanagari"},
    {"code": "doi-IN", "name": "Dogri", "script": "Devanagari"},
]

_TTS_CODES = {
    "en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "gu-IN",
    "kn-IN", "ml-IN", "mr-IN", "pa-IN", "od-IN",
}

# LID only supports 11 languages per the /text-lid OpenAPI spec.
_LID_CODES = {
    "en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "gu-IN",
    "kn-IN", "ml-IN", "mr-IN", "pa-IN", "od-IN",
}

# Per-API language coverage. Keys match what the agent might pass.
LANGUAGES_BY_API: dict[str, list[dict[str, str]]] = {
    "stt":           ALL_LANGUAGES,
    "tts":           [lang for lang in ALL_LANGUAGES if lang["code"] in _TTS_CODES],
    "translate":     ALL_LANGUAGES,    # sarvam-translate:v1 covers all; mayura:v1 only TTS subset.
    "transliterate": [lang for lang in ALL_LANGUAGES if lang["code"] in _TTS_CODES],  # 11 only (no ur/as/sa/...)
    "lid":           [lang for lang in ALL_LANGUAGES if lang["code"] in _LID_CODES],
    "llm":           ALL_LANGUAGES,
    "vision":        ALL_LANGUAGES,
}


# ---------------------------------------------------------------------------
# TTS speakers per model. Speaker IDs are model-specific: the API rejects a
# v3 name on v4-flash (and vice versa) with a 400 that lists the valid set.
# ---------------------------------------------------------------------------

V3_SPEAKERS = [
    "aditya", "ritu", "ashutosh", "priya", "neha", "rahul", "pooja", "rohan",
    "simran", "kavya", "amit", "dev", "ishita", "shreya", "ratan", "varun",
    "manan", "sumit", "roopa", "kabir", "aayan", "shubh", "advait", "anand",
    "tanya", "tarun", "sunny", "mani", "gokul", "vijay", "shruti", "suhani",
    "mohit", "kavitha", "rehan", "soham", "rupali",
]

# bulbul:v4-flash persona IDs, `<voice>_<lang>_<style>` (222 IDs, matching
# docs.sarvam.ai; re-verified against the live API on 2026-10-06 after Sarvam
# renamed bappa_bn_conversation -> arnab_bn_conversation and vetri_ta_* ->
# aravind_ta_*). The live API also lists 2 Assamese (`as`) personas; they
# are intentionally left out — Assamese voices require contacting Sarvam.
V4_FLASH_SPEAKERS = [
    "aayan_hi_conversational", "amit_hi_conversational",
    "ashutosh_hi_conversational", "kabir_hi_conversational",
    "kavya_hi_conversational", "manan_hi_conversational",
    "rahul_hi_conversational", "sumit_hi_conversational",
    "arnab_bn_conversation", "roopa_bn_conversational", "aditi_en_stories",
    "aparna_en_companion", "aparna_en_edtech", "ashwin_en_sports",
    "ashwin_en_sports_energetic", "chandrika_en_stories", "dev_en_recovery",
    "dev_en_conversational", "deven_en_conversation", "ishita_en_customer",
    "ishita_en_medical", "ishita_en_numbers", "ishita_en_social",
    "ishita_en_stories", "kalpit_en_edtech", "nachiket_en_ads",
    "neha_en_customer", "neha_en_latenight", "nupur_en_kids", "ojas_en_social",
    "ritu_en_edtech", "ritu_en_latenight", "ritu_en_medical", "ritu_en_reels",
    "rohan_en_recovery", "roopa_en_conversational", "rustom_en_suspense",
    "sanchita_en_companion", "sanchita_en_insurance", "sanchita_en_recovery",
    "sanchita_en_market", "sanchita_en_social", "shabana_en_edtech",
    "shalini_en_companion", "shalini_en_customer", "shubh_en_narration",
    "shubh_en_numbers", "shubh_en_ads", "shubh_en_recovery",
    "shubh_en_audiobook", "shubh_en_narration_gentle", "shubh_en_sports",
    "simran_en_narration", "simran_en_automobile", "simran_en_conversation",
    "simran_en_customer", "simran_en_edtech", "simran_en_edtech_bot",
    "simran_en_sales", "simran_en_recovery", "simran_en_ads",
    "simran_en_therapist", "sunny_en_social", "varun_en_ads",
    "varun_en_suspense", "zarina_en_conversation", "ishita_enhi_companion",
    "ishita_enhi_customer", "ishita_enhi_customer_expressive",
    "sanchita_enhi_companion", "shalini_enhi_companion",
    "shalini_enhi_customer", "shubh_enhi_companion", "shubh_enhi_ads",
    "shubh_enhi_banking", "simran_enhi_companion", "simran_enhi_customer",
    "simran_enhi_banking_expressive", "sunny_enhi_customer",
    "bhavik_gu_conversation", "pooja_gu_conversational", "pooja_gu_customer",
    "aditya_hi_conversational", "aditya_hi_sales", "anand_hi_documentary",
    "anand_hi_news", "aparna_hi_customer", "aparna_hi_kyc",
    "ashok_hi_character", "ashok_hi_news", "chhavi_hi_kids", "ishita_hi_ads",
    "ishita_hi_edtech", "ishita_hi_banking", "ishita_hi_ads_informal",
    "ishita_hi_devotional", "ishita_hi_numbers", "ishita_hi_social",
    "kunal_hi_kids", "mahesh_hi_documentary", "mani_hi_devotional",
    "mani_hi_conversational", "mohit_hi_conversational",
    "nachiket_hi_devotional", "priya_hi_recovery", "ratan_hi_latenight",
    "ratan_hi_customer_expressive", "ratan_hi_documentary",
    "ratan_hi_devotional", "ratan_hi_recovery", "ratan_hi_social",
    "ratan_hi_sports", "ratan_hi_latenight_warm", "rehan_hi_social",
    "ritu_hi_customer_utility", "ritu_hi_kids", "ritu_hi_conversation",
    "ritu_hi_customer", "ritu_hi_edtech", "ritu_hi_ads_formal",
    "ritu_hi_banking", "ritu_hi_ads_informal", "ritu_hi_insurance",
    "ritu_hi_edtech_bot", "ritu_hi_medical", "ritu_hi_sales", "ritu_hi_reels",
    "ritu_hi_social", "ritu_hi_customer_warm", "ritu_hi_social_lively",
    "roopa_hi_companion", "roopa_hi_narration", "roopa_hi_recovery",
    "roopa_hi_market", "roopa_hi_conversational", "sanchita_hi_assistant",
    "sanchita_hi_edtech", "sanchita_hi_banking", "sanchita_hi_feedback",
    "sanchita_hi_ads_formal", "sanchita_hi_ads_informal",
    "sanchita_hi_interview", "sanchita_hi_romantic", "sanchita_hi_market",
    "sanchita_hi_social", "sanchita_hi_kyc", "sarika_hi_conversation",
    "shalini_hi_companion", "shalini_hi_social", "shreya_hi_conversational",
    "shreya_hi_news", "shruti_hi_edtech", "shubh_hi_customer", "shubh_hi_ecomm",
    "shubh_hi_stories_mixed", "shubh_hi_devotional", "shubh_hi_ads",
    "shubh_hi_recovery", "shubh_hi_stories_dramatic", "simran_hi_assistant",
    "simran_hi_narration", "simran_hi_automobile", "simran_hi_conversation",
    "simran_hi_news_breaking", "simran_hi_social_energetic",
    "simran_hi_social_excited", "simran_hi_latenight", "simran_hi_news",
    "simran_hi_recovery", "simran_hi_sales", "suchitra_hi_ecomm",
    "suhani_hi_social", "sunny_hi_ads", "sunny_hi_reels",
    "tarun_hi_conversational", "tarun_hi_sales", "chaitra_hi_customer",
    "shilpa_hi_narration", "tanya_hi_narration", "chaitra_kn_conversation",
    "chaitra_kn_narration", "chetan_kn_conversation", "suchitra_kn_narration",
    "ishita_mr_conversational", "mrunal_mr_narration", "neha_mr_narration",
    "nilesh_mr_conversation", "ritu_mr_insurance", "ritu_mr_narration",
    "rupali_mr_stories", "soham_mr_narration", "anand_pa_conversation",
    "anand_pa_customer", "harpreet_pa_narration", "jaspal_pa_banking",
    "gokul_ta_narration", "aravind_ta_ads", "aravind_ta_suspense",
    "vijay_ta_narration", "kavitha_te_conversation", "kavitha_te_narration",
    "pooja_te_conversation", "tarun_te_narration", "amelia_en_conversational",
    "sophia_en_conversational", "bimal_bn_suspense", "girish_en_documentary",
    "girish_en_devotional", "payal_en_edtech", "sarang_en_narration",
    "aarti_hi_customer", "advait_hi_character", "aryaman_hi_ads",
    "chirag_hi_social", "girish_hi_devotional", "mukul_hi_ads",
    "mukul_hi_suspense", "suman_hi_companion", "vaibhav_hi_social",
    "vandana_hi_ecomm", "vipul_hi_social", "mukul_mr_stories",
]

SPEAKERS_BY_MODEL: dict[str, list[str]] = {
    "bulbul:v3": V3_SPEAKERS,
    "bulbul:v4-flash": V4_FLASH_SPEAKERS,
}

# Speaker hints, from docs.sarvam.ai "Change the speaker voice" (reviewed 2026-12-03): gender,
# Critical Error Rate tier (bulbul:v3 only; lower CER = fewer pronunciation errors) and the
# docs' per-language picks. Voices without a published tier just get their gender.
_V3_MALE = {
    "shubh", "aditya", "rahul", "rohan", "amit", "dev", "ratan", "varun", "manan", "sumit",
    "kabir", "aayan", "ashutosh", "advait", "anand", "tarun", "sunny", "mani", "gokul", "vijay",
    "mohit", "rehan", "soham",
}
_V3_TIER = {
    "mani": "Tier 1 (CER 0.00%)", "priya": "Tier 1 (CER 0.13%)", "ishita": "Tier 1 (CER 0.13%)",
    "roopa": "Tier 2 (CER 0.26%)", "shubh": "Tier 2 (CER 0.30%)", "pooja": "Tier 2 (CER 0.30%)",
    "sunny": "Tier 2 (CER 0.33%)", "ratan": "Tier 2 (CER 0.33%)", "rehan": "Tier 2 (CER 0.33%)",
    "ashutosh": "Tier 2 (CER 0.40%)", "amit": "Tier 2 (CER 0.40%)", "rahul": "Tier 2 (CER 0.40%)",
    "aditya": "Tier 3 (CER 0.46%)", "simran": "Tier 3 (CER 0.46%)", "suhani": "Tier 3 (CER 0.46%)",
    "shreya": "Tier 3 (CER 0.46%)", "anand": "Tier 3 (CER 0.46%)", "rupali": "Tier 3 (CER 0.50%)",
    "neha": "Tier 3 (CER 0.53%)", "ritu": "Tier 3 (CER 0.53%)", "manan": "Tier 3 (CER 0.53%)",
    "dev": "Tier 3 (CER 0.60%)",
}
_V3_PICKS = {
    "shubh": "hi, te, kn, od, ml", "ashutosh": "hi", "ratan": "en, te, kn, ta, mr, gu",
    "rohan": "ta", "rehan": "bn", "mani": "pa", "priya": "hi, te, mr, gu",
    "suhani": "hi, bn, pa", "neha": "te, kn", "ishita": "en, kn, ta", "ritu": "ta, od, mr, gu",
    "roopa": "bn, pa", "pooja": "od, ml",
}


def _v3_hint(name: str) -> str:
    parts = ["male" if name in _V3_MALE else "female"]
    if name in _V3_TIER:
        parts.append(_V3_TIER[name])
    if name in _V3_PICKS:
        parts.append(f"docs pick for {_V3_PICKS[name]}")
    if name == "shubh":
        parts.append("bulbul:v3 default")
    return ", ".join(parts)


SPEAKER_HINTS: dict[str, str] = {name: _v3_hint(name) for name in V3_SPEAKERS}
SPEAKER_HINTS["varun"] = (
    "male, Tier 1 (CER 0.06%) but a deep, dramatic villain/suspense voice — NOT a neutral "
    "default; reserve for thriller, drama or suspense"
)
# bulbul:v4-flash personas are `<voice>_<lang>_<style>`: the style suffix is the tone, and the
# language tag is not a restriction (any of the 11 TTS language codes works with any persona).
SPEAKER_HINTS["shubh_enhi_ads"] = "bulbul:v4-flash default; English-Hindi code-mixed, ad-read style"


# ---------------------------------------------------------------------------
# Endpoint reference. Mirrors what the runtime tools use; this is the
# authoritative shape for code-gen tools to consult.
# ---------------------------------------------------------------------------

API_REFERENCE: dict[str, dict[str, Any]] = {
    "/text-to-speech": {
        "method": "POST",
        "model": "bulbul:v3 (default) | bulbul:v4-flash (low-latency, persona speakers)",
        "content_type": "application/json",
        "auth_header": "api-subscription-key",
        "request_body": {
            "text":                 "str, required — text to synthesize, max 2500 characters",
            "inputs":               "list[str] (legacy alternative to `text`) — each item max 500 characters; prefer `text`",
            "language_code":        "str, required — one of the 11 TTS codes (documented field name; the older `target_language_code` spelling appears in existing code)",
            "speaker":              "str, optional — defaults to 'shubh' (bulbul:v3) / 'shubh_enhi_ads' (bulbul:v4-flash); must match the chosen model. v4-flash has no ml-IN/od-IN personas: any persona speaks them when language_code is set",
            "model":                "str — 'bulbul:v3' (default) | 'bulbul:v4-flash'",
            "speech_sample_rate":   "int, default 22050 — REST: 8000|16000|22050|24000|32000|44100|48000; streaming: 8000|16000|22050|24000 only",
            "output_audio_codec":   "str (optional) — wav (default) | mp3 | aac | flac | linear16 | mulaw | alaw | opus (opus needs 8000/16000/24000/48000 Hz; 22050 -> 400). HTTP stream default is mp3",
            "temperature":          "float 0.01-1.0, default 0.6 — randomness/expressiveness",
            "enable_cached_responses": "bool (beta, default false) — behaviour not guaranteed",
            "pace":                 "float, 0.5 to 2.0 (default 1)",
            "pitch":                "float (optional), -0.5 to 0.5",
            "loudness":             "float (optional), 0.1 to 2.5",
            "enable_preprocessing": "bool, default false — normalize English words and numeric entities (accepted on both models)",
            "dict_id":              "str (optional) — pronunciation dictionary ID to apply",
        },
        "response": {
            "audios":     "list[str] — base64 audio in the output_audio_codec format (WAV by default)",
            "request_id": "str",
        },
        "notes": (
            "Pick a speaker compatible with your model — see sarvam_code_speakers. "
            "bulbul:v3 uses short names ('shubh', 'priya'); bulbul:v4-flash uses "
            "persona IDs ('simran_en_customer', default 'shubh_enhi_ads') and "
            "rejects v3 names. Both models accept `pitch`, `loudness` and `pace` "
            "(live-confirmed 2026-10-06; the earlier 'v3 rejects pitch/loudness' "
            "behavior is gone) and out-of-range values return 400. "
            "`temperature` (0.01-1.0, default 0.6) is documented for both models (an earlier live check "
            "found it ignored on v4-flash — verify). Max input length: "
            "2500 characters via `text` (REST), 3500 per HTTP-stream request, 2500 per WebSocket message "
            "(the legacy `inputs` array caps each item at "
            "500 — live-confirmed 2026-10-06). v4-flash: no SSML, native-script text recommended "
            "(romanised Indic degrades quality); also served by HTTP streaming "
            "(POST /text-to-speech/stream) and the WebSocket below."
        ),
    },
    "/speech-to-text": {
        "method": "POST",
        "model": "saaras:v4 (recommended, latest)",
        "content_type": "multipart/form-data",
        "auth_header": "api-subscription-key",
        "request_body": {
            "file":              "binary, required — WAV, MP3, AAC, AIFF, OGG, OPUS, FLAC, MP4/M4A, AMR, WMA, WebM, or 16 kHz PCM (set input_audio_codec)",
            "model":             "str — saaras:v4 (latest) | saaras:v3",
            "mode":              "str — transcribe (default) | translate | verbatim | translit | codemix (saaras:v3/v4 only)",
            "language_code":     "str — BCP-47 or 'unknown' for auto-detect",
            "timestamp_granularity": "str (optional) — word (saaras:v4 only, not mode=translate) | segment. Adds `words` / `segments`",
            "with_timestamps":   "bool — legacy segment timestamps, will be deprecated soon; use timestamp_granularity",
            "keyterms":          "JSON list, saaras:v4 only, up to 50 terms of 64 chars",
            "input_audio_codec": "str (optional) — pcm_s16le | pcm_l16 | pcm_raw (required for PCM files, 16kHz only)",
        },
        "response": {
            "transcript":           "str",
            "language_code":        "str — detected if input was 'unknown'",
            "request_id":           "str",
            "language_probability": "float — confidence of detected language (when language_code is unknown)",
            "words":                "list[{text, start, end}] — timestamp_granularity=word; start/end null if a word couldn't be timed",
            "segments":             "list[{text, start, end}] — timestamp_granularity=segment",
            "timestamps":           "{words, start_time_seconds, end_time_seconds} | null — legacy parallel lists of chunks (with_timestamps=true)",
        },
        "notes": (
            "Saaras v4 is the latest, recommended model (22 Indic languages + Global/Indian English). "
            "It supports 5 output modes via the `mode` parameter, same as v3. "
            "`keyterms` (v4 only): up to 50 domain terms, JSON-encoded array form field, "
            "64 chars max each. Speech-to-English is mode=translate on this endpoint. "
            "Word timestamps (2026-11-26): timestamp_granularity='word' with saaras:v4 "
            "(SDK sarvamai>=0.1.50 Python, >=1.1.23 JS). Diarization is Batch-only. "
            "For >30s audio, use /speech-to-text/job/v1. "
            "Live audio uses GET /speech-to-text-realtime/ws."
        ),
    },
    "/speech-to-text/job/v1": {
        "method": "POST",
        "model": "saaras:v4 (recommended, latest)",
        "content_type": "application/json",
        "request_body": {
            "job_parameters": (
                "object, required — {model, mode, language_code, timestamp_granularity, "
                "with_timestamps (legacy), with_diarization, num_speakers, input_audio_codec, keyterms}"
            ),
            "callback": "object (optional) — {url, auth_token} webhook, notified on completion",
        },
        "response": {
            "job_id":    "str",
            "job_state": "str — e.g. 'Accepted'",
        },
        "notes": (
            "All 5 steps are in the public API reference and were live-confirmed "
            "2026-12-03 (saaras:v4, word timestamps, diarization; output file 0.json). "
            "Full async pipeline, 5 calls: "
            "1) POST /speech-to-text/job/v1 with {\"job_parameters\": {...}} -> job_id. "
            "2) POST /speech-to-text/job/v1/upload-files with {job_id, files: [name, ...]} "
            "-> presigned upload URL(s). "
            "3) PUT the raw audio bytes to that presigned URL. "
            "4) POST /speech-to-text/job/v1/{job_id}/start with {job_id, job_parameters}. "
            "5) Poll GET /speech-to-text/job/v1/{job_id}/status until job_state is terminal "
            "('Completed'/'PartiallyCompleted'/'Failed'), or fetch fresh presigned output "
            "URLs any time via POST /speech-to-text/job/v1/download-files with "
            "{job_id, files: [filename, ...]} — files must be exact output filenames "
            "(e.g. '0.json'), not just the job_id. "
            "Up to 20 files per job, audio up to 2 hours; PCM must be 16kHz "
            "(set job_parameters.input_audio_codec)."
        ),
    },
    "/speech-to-text-realtime/ws": {
        "method": "GET",
        "model": "saaras:v4 (default, recommended), saaras:v3-realtime (legacy)",
        "content_type": "websocket",
        "request_body": {
            "query":       "language_code (required; auto to detect; Odia is or-IN), model (saaras:v4 default), mode, stream_type fast|balanced (default)|simulated, encoding linear16 (default)|linear32|mulaw|alaw, sample_rate 16000 (default)|8000, keyterms (v4), prompt, endpointing vad (default)|manual, return_timestamps, threshold (0.3), prefix_padding_ms (300), silence_duration_ms (1000), min_speech_duration_ms (250)",
            "audio_input": "base64 linear16 PCM",
            "flush":       "finalize buffered audio",
            "end":         "close the session",
        },
        "response": {
            "transcript.partial": "interim text",
            "transcript.final":   "final text for the utterance",
        },
        "notes": "Mono only; sample_rate 8000 or 16000 (anything else closes with 4000). Odia is or-IN here (od-IN is rejected). keyterms require saaras:v4. Events: session.begin, vad.speech_start/end, transcript.partial/final, session.end.",
    },
    "/translate": {
        "method": "POST",
        "model": "mayura:v1 (11 langs, modes), sarvam-translate:v1 (22 langs)",
        "content_type": "application/json",
        "request_body": {
            "input":                "str, required",
            "source_language_code": "str — BCP-47, or 'auto' to auto-detect (mayura:v1 only; sarvam-translate:v1 returns 400 \"Invalid language code 'auto'\")",
            "target_language_code": "str — BCP-47",
            "model":                "str",
            "mode":                 "str — formal | modern-colloquial | classic-colloquial | code-mixed (Mayura only)",
            "output_script":        "str — roman | fully-native | spoken-form-in-native (Mayura only)",
            "numerals_format":      "str — international | native",
            "speaker_gender":       "str — Male | Female (gendered languages)",
        },
        "response": {
            "translated_text":      "str",
            "source_language_code": "str",
            "request_id":           "str",
        },
        "notes": (
            "max input length: 1000 chars for mayura:v1, 2000 chars for "
            "sarvam-translate:v1 (live-confirmed 2026-08-14). "
            "`enable_preprocessing` was removed from this endpoint's schema "
            "and is no longer a valid parameter — don't send it."
        ),
    },
    "/transliterate": {
        "method": "POST",
        "content_type": "application/json",
        "request_body": {
            "input":                         "str",
            "source_language_code":          "str",
            "target_language_code":          "str",
            "numerals_format":               "str",
            "spoken_form":                   "bool",
            "spoken_form_numerals_language": "str (optional)",
        },
        "response": {
            "transliterated_text":  "str",
            "source_language_code": "str",
        },
    },
    "/text-lid": {
        "method": "POST",
        "content_type": "application/json",
        "request_body": {"input": "str (max 1000 characters)"},
        "response": {
            "language_code": "str — one of 11 supported codes (en-IN, hi-IN, bn-IN, gu-IN, kn-IN, ml-IN, mr-IN, od-IN, pa-IN, ta-IN, te-IN)",
            "script_code": "str — Latn, Deva, Beng, Gujr, Knda, Mlym, Orya, Guru, Taml, Telu",
        },
        "notes": "Only supports 11 languages (not all 23). Max input 1000 characters.",
    },
    "/text-analytics": {
        "method": "POST",
        "content_type": "multipart/form-data",
        "request_body": {
            "text":      "str (form field)",
            "questions": 'JSON-stringified list of {id, text, type} where type is "boolean" | "enum" | "short answer" | "long answer" | "number". For "enum", also include "options".',
        },
        "response": {"answers": "list[answer]"},
        "notes": (
            "PERMANENTLY REMOVED (404 since 2026-08-13, confirmed deliberate via "
            "Sarvam's own SDK notes, not an outage) — this shape is kept only for "
            "historical reference. sarvam_tools_text_analytics raises immediately "
            "rather than calling this. Replacements: the Decisions API "
            "(/v2/systemone, sarvam-prism or clef) for yes/no, choice and score "
            "questions; chat completions for free-text answers; "
            "/doc-ai/v1/job/extract for typed fields from documents."
        ),
    },
    "/v1/chat/completions": {
        "method": "POST",
        "model": "sarvam-105b (flagship, 128K ctx) | sarvam-105b-conversations (32K ctx, voice/chat-tuned)",
        "content_type": "application/json",
        "request_body": {
            "model":             "str — 'sarvam-105b' | 'sarvam-105b-conversations'",
            "messages":          "list[{role, content}]",
            "temperature":       "float, 0.0 to 2.0 — omit to use the model default: sarvam-105b 1.0 (reasoning on) / 0.6 (reasoning off); sarvam-105b-conversations 0.6",
            "top_p":             "float >0 to 1.0, default 1.0",
            "max_tokens":        "int (optional), API default 2048",
            "reasoning_effort":  "str (optional) — 'low' | 'medium' (default) | 'high'; explicit null turns reasoning OFF. sarvam-105b-conversations runs with reasoning off only — do not set a level",
            "stream":            "bool",
            "stop":              "list[str] (optional) — up to 4 sequences",
            "frequency_penalty": "float (optional), -2.0 to 2.0",
            "presence_penalty":  "float (optional), -2.0 to 2.0",
            "seed":              "int (optional) — beta, best-effort determinism",
            "n":                 "int (optional) — number of completions",
            "tools":             "list[object] (optional) — OpenAI-style function-calling defs",
            "tool_choice":       "str | object (optional)",
            "response_format":   "object (optional) — {'type': 'json_object'} or json_schema",
        },
        "response_oai_compatible": True,
        "notes": (
            "OpenAI-compatible. Two models live on this v1 endpoint: sarvam-105b (default, "
            "complex reasoning/coding/agentic tool use) and "
            "sarvam-105b-conversations (post-trained for real-time dialogue and "
            "voice agents — same price, smaller 32K context). "
            "GOTCHA (live-confirmed 2026-08-14): sarvam-105b reasons by "
            "default even without reasoning_effort set, and reasoning tokens "
            "count against max_tokens. A small max_tokens (e.g. 20-100) can "
            "come back with finish_reason='length' and EMPTY content — the "
            "whole budget was consumed by hidden reasoning. Give it real "
            "headroom (300+) or omit max_tokens; reasoning_effort='low' "
            "reduces but does not eliminate this. "
            "For the open-weight models (glm5.3, glm5.3-flash, gemma4, deepseekv4.1-flash-1017[-interactive], "
            "deepseekv4-pro, kimi-k3.1-pro, qwen38-27b) use /v2/chat/completions, which is GA since "
            "2026-10-20 — sarvam_tools_llm_complete routes to it automatically. n>1 returns 400 on both "
            "endpoints since 2026-11-07. Sarvam-M and Sarvam-30B are deprecated; use sarvam-105b."
        ),
    },
    "/v2/systemone": {
        "method": "POST",
        "model": "sarvam-prism | clef",
        "content_type": "application/json",
        "request_body": {
            "model":     "str, required — 'sarvam-prism' (serverless) or 'clef' (Provisioned Throughput; also reads base64 images, up to 65,536 tokens/request, 1-255 options, 1-10 levels). Case-sensitive",
            "state":     "str | object | array, required — the input; objects/arrays are sent as compact JSON. Never truncated",
            "questions": "object, required (>=1) — your question id -> {type, instructions, criteria}. No other keys",
            "questions.*.type":         "str — noul (yes/no) | choice (pick one) | score (ordered scale), lowercase",
            "questions.*.instructions": "str | object | array — the question text",
            "questions.*.criteria":     "noul: optional {true, false}; choice: required {option_id: description}, 2-255 options; score: required list of 2-10 level descriptions, lowest first",
        },
        "response": {
            "model": "str — sarvam-prism",
            "answers": "object — one entry per question id, each with its `type`",
            "answers.noul": "noul: float 0-1, probability of yes",
            "answers.choice": "choice: top option id, plus confidence and probabilities keyed by your option ids",
            "answers.score": "score: expected level (0-based float), plus confidence, legend and probabilities keyed '0', '1', ...",
            "usage": "{input_tokens, output_tokens} — output_tokens is always 0",
        },
        "notes": (
            "Decision model (System-1) built on Sarvam 105B: scores options, generates no text. "
            "Synchronous, no streaming; 60 s timeout (503 model_overloaded beyond that — split big batches). "
            "Auth: api-subscription-key or Authorization: Bearer. "
            "Not accepted (422): temperature, max_tokens, stream, images; an image URL is a 400. "
            "Limit: 32,768 tokens per question (state + question + options), checked per question — "
            "one oversized question fails the whole request. No cap on the number of questions. "
            "For score questions option order defines the scale; for choice it does not. "
            "Ask every question about one state in a single call: the state is billed once. "
            "Probabilities can vary slightly between identical requests; the top answer is stable, "
            "so leave a margin around thresholds. Calibration refers to the top probability "
            "(noul, or probabilities[choice]), not the rescaled `confidence`. Indian-language "
            "answers clear a 0.9 threshold far less often than English (~38% vs ~69%). "
            "Languages: English, 10 Indian languages, Hinglish. SDKs: Python sarvamai>=0.1.43, "
            "JavaScript sarvamai>=1.1.15. Retry 429/502/503 with backoff; other 4xx are not retryable."
        ),
    },
    "/doc-ai/v1/job/parse": {
        "method": "POST",
        "model": "sarvam-vision",
        "content_type": "multipart/form-data",
        "request_body": {
            "file":          "binary, required (or upload_ids)",
            "language":      "str — BCP-47, default en-IN. Not language_code.",
            "output_format": "str — html (API default) | md | json. Not 'markdown'.",
            "content_type":  "str — printed | handwritten | mixed",
            "model":         "str — sarvam-vision-v1",
        },
        "response": {
            "job_id": "str",
            "status": "str — pending, then completed | partially_completed | failed | rejected",
        },
        "notes": (
            "Full-document parse (OCR). Poll GET /doc-ai/v1/job/{job_id}/status, then "
            "GET /doc-ai/v1/job/{job_id}/download-url. "
            "Limit: 20 pages per request (PDF, PNG, JPEG, TIFF, Word .docx, or a flat ZIP of JPG/PNG pages). GET /doc-ai/v1/capabilities returns the live limits."
        ),
    },
    "/doc-ai/v1/job/extract": {
        "method": "POST",
        "model": "sarvam-vision",
        "content_type": "multipart/form-data",
        "request_body": {
            "file":          "binary, required (or upload_ids)",
            "schema":        "JSON string — root type object, each field needs type and description",
            "config_id":     "str — alternative to schema",
            "language":      "str — BCP-47",
            "output_format": "str — json | csv | xlsx",
            "mode":          "str — basic (default) | advanced (second whole-document pass; slower, ₹2.50 vs ₹1.00 per page)",
            "classification": "NOT supported on Extract — true returns 400 CLASSIFICATION_NOT_SUPPORTED; use /doc-ai/v1/job/classify",
            "model":         "str — sarvam-vision-v1",
        },
        "response": {"job_id": "str", "status": "str"},
        "notes": (
            "Schema extraction. Exactly one of schema / config_id. Poll status, then "
            "GET /doc-ai/v1/job/{job_id}/results — always JSON, whatever output_format. For the CSV/XLSX "
            "file itself call GET /doc-ai/v1/job/{job_id}/download-url (or /results?format=csv|xlsx). "
            "On `failed`, the reason is in the status body's documents[].error {code, message, retryable}. "
            "Limit: 500 pages per request (PDF, PNG, JPEG, TIFF, Word .docx, or a flat ZIP of JPG/PNG pages)."
        ),
    },
    "/doc-ai/v1/job/classify": {
        "method": "POST",
        "model": "sarvam-vision",
        "content_type": "multipart/form-data",
        "request_body": {
            "file":        "binary, required (or upload_ids). PDF, PNG, JPEG, TIFF or Word (.docx) — not ZIP; repeat for up to 10 documents",
            "request":     "JSON part (application/json) — see below",
            "request.config.categories": "list of {type (required), description, identifier_key}, up to 20 (capabilities limits.max_categories; 21+ -> 400). Omit to let the API read types from instructions or suggest one",
            "request.config.instructions": "str, up to 8,000 chars",
            "request.config.page_ranges": "str '1-3,5' or list of {start,end}. Mutually exclusive with request.max_pages (422 PAGE_SELECTION_CONFLICT)",
            "request.config.unmatched_behavior": "str — suggest_type (default) | other",
            "request.config.label_mode":  "'single' (the only value)",
            "request.config.review_policy.min_class_confidence": "0-1, default 0.9",
            "request.max_pages":          "int 1-1000 — read the first N pages",
            "request.language":           "str — BCP-47, e.g. en-IN",
            "request.context":            "str, up to 4,000 chars",
            "request.reasoning_input":    "auto (default) | text_only | images_for_scans | vision (image modes only where /doc-ai/v1/capabilities lists them)",
            "request.config_id | request.processor": "saved config / published processor instead of an inline config (exactly one of config, config_id, processor)",
            "request.output.include_evidence": "bool, default false",
            "request.metadata / webhook_url / webhook_secret / webhook_id": "echoed back with the result / webhook delivery",
        },
        "response": {"job_id": "str", "status": "str — accepted", "status_url": "str", "results_url": "str"},
        "notes": (
            "ONE decision per document — there is no `scope` (removed 2026-11; use Split with categories "
            "for a result per document). Poll "
            "GET /doc-ai/v1/job/{job_id}/status until completed, then GET "
            "/doc-ai/v1/job/{job_id}/results (add ?include=details for evidence). "
            "Check review_required; confidence can be null. A bundle of several "
            "documents returns classification_status 'mixed' — split it first, then classify each "
            "child by sending a JSON body {\"input\": {\"document_ref\": \"doc_…\"}, \"config\": {…}} "
            "(no file). On `failed`, read the top-level `error` in the status body. "
            "Limits: 20 pages per request, 10 documents per request, up to 20 categories. "
            "Files: 512 MiB per document, but a request carrying `file` is capped at ~100 MiB in total — for larger files POST /doc-ai/v1/job/upload, PUT the file to the returned url, then send upload_ids."
        ),
    },
    "/doc-ai/v1/job/split": {
        "method": "POST",
        "model": "sarvam-vision",
        "content_type": "multipart/form-data",
        "request_body": {
            "file":    "binary, required (or upload_ids). PDF, PNG, JPEG, TIFF or Word (.docx) — not ZIP",
            "request": "JSON part (application/json) — see below",
            "request.config.classify_segments": "bool, default true. Send categories when true, omit them when false",
            "request.config.categories":        "list of {type (required), description, identifier_key}, up to 20",
            "request.config.instructions":      "str, up to 8,000 chars",
            "request.config.page_ranges":       "str '1-3,5' or list of {start,end}. Default: every page",
            "request.config.constraints.must_keep_together": "list of {start,end} page runs kept in one document — only where GET /doc-ai/v1/capabilities features.must_keep_together is true; otherwise 422 UNSUPPORTED_CAPABILITY",
            "request.config.constraints.must_split_before":  "list of pages that always start a new document",
            "request.config.review_policy.min_segment_confidence / min_class_confidence": "0-1, default 0.9",
            "request.context / language / read_ref / config_id / processor / metadata / webhook_*": "as classify (reasoning_input: auto | text_only only)",
        },
        "response": {"job_id": "str", "status": "str — accepted", "status_url": "str", "results_url": "str"},
        "notes": (
            "The model always finds the boundaries — there is NO `method`, `pages_per_segment`, "
            "`segment_ranges`, `split_on`, `remainder`, `quality`, `output`, `budget` or `execution` "
            "(removed 2026-11; sending them is rejected). Splits a bundle into child documents, each with original page numbers and a "
            "document_ref. Poll status, then GET /doc-ai/v1/job/{job_id}/results. "
            "'completed' does not mean every segment passed review — check each "
            "segment's review_required. Classify a child later with its document_ref. "
            "Limits: 500 pages, 10 documents per request, up to 20 categories. "
            "Files: 512 MiB per document, but a request carrying `file` is capped at ~100 MiB in total — for larger files POST /doc-ai/v1/job/upload, PUT the file to the returned url, then send upload_ids."
        ),
    },
    "/doc-ai/v1/job/upload": {
        "method": "POST",
        "content_type": "application/json",
        "request_body": {"content_type": "str (optional) — e.g. application/pdf; echoed back in headers"},
        "response": {
            "upload_id": "str — use once in upload_ids",
            "method": "str — e.g. PUT",
            "url": "str — presigned URL (no API key)",
            "expires_at": "str — about an hour",
            "headers": "map — send these with the upload",
        },
        "notes": (
            "Upload slot for files too large to send in `file` (~100 MiB request cap). Upload with the "
            "returned method/url/headers before expires_at, then pass upload_ids (comma-separated) to "
            "parse, extract, split or classify. Reusing an id returns 404 UPLOAD_NOT_FOUND; using it "
            "before the upload finishes returns 400 UPLOAD_NOT_COMPLETED. At most 300 pending uploads."
        ),
    },
    "/translate/document/jobs": {
        "method": "POST",
        "content_type": "application/json",
        "request_body": {
            "source_language_code":  "str, required",
            "target_language_codes": "list[str], 1 to 12",
            "original_filename":     "str, required",
            "genre":                 "str — NON_FICTION | ADULT_FICTION | CHILDREN_FICTION | RELIGIOUS | LEGAL | ACADEMIC",
            "job_name":              "str (optional) — defaults to original_filename",
            "use_native_numerals":   "bool | null (optional) — null app default, false 0-9, true native-script digits",
            "style_guidelines":      "str | null (optional) — tone/terminology/formatting for every target, up to ~4000 chars",
            "language_specific_guidelines": "map lang -> str | null (optional) — per-language overrides, ~4000 chars each; keys must be in target_language_codes",
        },
        "response": {
            "job_id":     "str",
            "upload_url": "str — PUT the file here with x-ms-blob-type: BlockBlob",
            "expires_in_hours": "int — hours until upload_url expires (upload promptly)",
        },
        "notes": (
            "Odia is or-IN on this endpoint. Then POST /translate/document/jobs/{job_id}/start, "
            "GET .../live-status, POST .../export?lang=, GET .../export/status."
        ),
    },
    "/dubbing/jobs": {
        "method": "POST",
        "content_type": "application/json",
        "request_body": {
            "src_lang":       "str, required — REST field name, not source_language_code",
            "target_langs":   "list[str], required",
            "export_options": "list — video | audio | audio_vocals | srt | vtt (omit = dubbed MP4 only). editor_flow=true suppresses auto-export and bills 2x",
            "voice_cloning":  "bool, default true",
            "editor_flow":    "bool — keep false for API integrations",
        },
        "response": {
            "data.job_id":     "str",
            "data.upload_url": "str",
        },
        "notes": (
            "PUT the media, POST /dubbing/jobs/{job_id}/start, "
            "GET .../live-status and GET .../export-status?limit=100. "
            "This is the dubbing product, separate from the short-audio dub workflow."
        ),
    },
    "/text-to-speech/pronunciation-dictionary": {
        "method": "GET (list), POST (create), GET /{dict_id} (get), PUT ?dict_id= (update), DELETE ?dict_id= (delete)",
        "content_type": "multipart/form-data — one `file` part holding JSON, with part Content-Type application/json (octet-stream -> 400)",
        "request_body": {
            "file": 'JSON {"pronunciations": {"<lang>": {"word": "pronunciation"}}} (create and update)',
        },
        "response": {
            "list":   "{dictionary_count, dictionaries: [ids]}",
            "create": "{dictionary_id: 'p_xxxxxxxx'}",
            "get":    "{pronunciations}",
            "update": "{dictionary_id, updated_pronunciations}",
            "delete": "{success, message}",
        },
        "notes": (
            "CRUD for pronunciation dictionaries (all live-confirmed 2026-08-14). "
            "GET a specific dictionary via a path segment (.../{dictionary_id}); "
            "DELETE instead takes the id as a query param "
            "(.../pronunciation-dictionary?dict_id={id}), not a path segment — "
            "easy to get backwards."
        ),
    },
    "/text-to-speech/ws": {
        "method": "WebSocket",
        "model": "bulbul:v3 (default) | bulbul:v4-flash",
        "query_params": {
            "model": "bulbul:v3 | bulbul:v4-flash — a URL query param, ignored inside config",
            "send_completion_event": "'true' | 'false' (default) — sends {type:event, data:{event_type:'final'}} after the last audio chunk of each flush. No effect inside config.",
        },
        "config": {
            "speaker": "str — must match the model",
            "language_code": "str — one of the 11 TTS codes (od-IN for Odia)",
            "pitch": "float -0.5..0.5 (default 0)",
            "pace": "float 0.5..2.0 (default 1)",
            "loudness": "float 0.1..2.5 (default 1)",
            "temperature": "float 0.01..1.0 (default 0.6)",
            "speech_sample_rate": "8000 | 16000 | 22050 (default) | 24000 — above 24000 returns error 400",
            "enable_preprocessing": "bool (default false)",
            "output_audio_codec": "mp3 (default) | wav | linear16 | mulaw | alaw | opus | flac | aac",
            "output_audio_bitrate": "32k..192k (default 128k)",
            "dict_id": "str — pronunciation dictionary",
            "min_buffer_size": "int 30..200 (default 50)",
            "max_chunk_length": "int 50..500 (default 150)",
        },
        "notes": (
            "Connect to wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash&send_completion_event=true "
            "with header api-subscription-key: <key> (browsers: subprotocol api-subscription-key.<key>). "
            "Send a config message first (sending text before config is an error), then one or more "
            '{"type":"text","data":{"text":...}} (up to 2,500 characters each), then {"type":"flush"}. '
            "A new config updates settings and flushes the buffer first. Audio arrives as JSON text "
            'frames: {"type":"audio","data":{"content_type","audio":"<base64>","request_id"}}. '
            "With send_completion_event=true, stop on the `final` event; without it you must fall back "
            "to an idle timeout. Errors arrive as {type:error, data:{code, message}}: 422 invalid message "
            "or setting, 400 setting rejected by the model, 408 idle (closes after 60 s — send "
            '{"type":"ping"} to keep it open), 500 unexpected. For WAV output, only the first chunk '
            "carries a header whose RIFF/data sizes are 0xFFFFFFFF placeholders; patch them once the "
            "stream ends."
        ),
    },
    "/text-to-speech/stream": {
        "method": "POST",
        "model": "bulbul:v3 (default) | bulbul:v4-flash",
        "content_type": "application/json",
        "auth_header": "api-subscription-key",
        "request_body": {
            "text": "str, required — up to 3,500 characters",
            "language_code": "str — 11 TTS codes, default en-IN",
            "speaker": "str — must match the model",
            "model": "bulbul:v3 | bulbul:v4-flash",
            "pitch / pace / loudness / temperature": "same ranges as /text-to-speech",
            "speech_sample_rate": "8000 | 16000 | 22050 (default) | 24000 — higher rates return 400",
            "enable_preprocessing": "bool (default false)",
            "output_audio_codec": "mp3 (default) | wav | linear16 | mulaw | alaw | opus | flac | aac",
            "output_audio_bitrate": "str — supported here, not on /text-to-speech",
            "dict_id": "str — pronunciation dictionary",
        },
        "response": {"body": "raw audio bytes, Transfer-Encoding: chunked (audio/mpeg by default)"},
        "notes": (
            "HTTP streaming: play or save the response bytes as they arrive, no base64 decoding. "
            "Differs from POST /text-to-speech: 3,500 vs 2,500 characters, raw audio vs JSON, mp3 vs "
            "wav default, max 24000 Hz, supports output_audio_bitrate. opus works at 8000/16000/24000 Hz "
            "only. Shares the TTS REST rate limit."
        ),
    },
}


# ---------------------------------------------------------------------------
# Endpoints added after the 2026-10 docs sync (Chat V2, Responses, models,
# Dictate, Instant Voice Cloning). Source: docs.sarvam.ai/api-reference/*,
# reviewed 2026-11-23. Not yet live-tested against api.sarvam.ai.
# ---------------------------------------------------------------------------

API_REFERENCE.update({
    "/v2/chat/completions": {
        "method": "POST",
        "model": "sarvam-105b | sarvam-105b-conversations | glm5.3 | glm5.3-flash | gemma4 | deepseekv4.1-flash-1017 | deepseekv4.1-flash-1017-interactive | deepseekv4-pro (provisioned) | kimi-k3.1-pro (provisioned) | qwen38-27b",
        "content_type": "application/json",
        "request_body": {
            "model":              "str, required, case-sensitive (GET /v2/models lists what your key can use)",
            "messages":           "list, required — roles system|developer|user|assistant|tool (qwen38-27b rejects developer: use system). Images only as inline data:image URIs",
            "temperature":        "float 0-2, default 1",
            "top_p":              "float >0..1, default 0.95",
            "max_tokens":         "int — defaults to 2048 on glm5.3 only; other models have no small default, so set it explicitly (includes reasoning tokens)",
            "reasoning_effort":   "none|low|medium|high|max — low/high/max on every reasoning model; medium on sarvam-105b, deepseek*, kimi-k3.1-pro (runs as high), qwen38-27b; none only on deepseek* and qwen38-27b (kimi-k3.1-pro 400s; glm5.3/glm5.3-flash keep thinking). Default max on glm5.3/kimi-k3.1-pro, high on glm5.3-flash/deepseek*, off on gemma4; sarvam-105b-conversations ignores it",
            "n":                  "must be 1 (n>1 -> 400 invalid_request_error)",
            "stop":               "str | list[str] (up to 4)",
            "tools / tool_choice / parallel_tool_calls": "function tools only; tool_choice none|auto|required|{function}",
            "response_format":    "json_object | json_schema (strict defaults false)",
            "top_k":              "-1 or >=1 (0 rejected); 400 on glm5.3 and kimi-k3.1-pro",
            "seed / min_p":       "400 on kimi-k3.1-pro (min_p via extra_body)",
            "repetition_penalty": ">0 and <=2",
            "logprobs / top_logprobs": "not supported on glm5.3 or kimi-k3.1-pro",
            "stream / stream_options": "stream_options.include_usage only with stream:true",
        },
        "headers": "api-subscription-key (required); optional x-session-affinity for multi-turn routing",
        "notes": (
            "Body limit 10,485,760 bytes. Errors: 400, 402 (credits), 403 (invalid keys appear as 403), "
            "404 (unknown model / no provisioned access), 413, 429, 502 model_call_failed, 503 model_overloaded. "
            "PROVISIONED THROUGHPUT models (deepseekv4-pro, kimi-k3.1-pro; also clef and "
            "embeddinggemma-2 on other endpoints) are enabled per organisation — contact Sarvam support "
            "(support@sarvam.ai, https://docs.sarvam.ai/api/getting-started/help) with the model and your expected volume. "
            "Without access deepseekv4-pro returns 400 invalid_request_error ('…runs on Provisioned Throughput and is not "
            "enabled for your organisation') and is still listed by GET /v2/models; the others return 404 not_found_error "
            "and are NOT listed. "
            "Per-model rules: reasoning_effort none only on deepseekv4.1-flash-1017[-interactive]/deepseekv4-pro/qwen38-27b "
            "(glm5.3, glm5.3-flash, kimi-k3.1-pro always think; gemma4 off unless set); logprobs 400 on glm5.3 and "
            "kimi-k3.1-pro; image input (inline data: URIs only) on glm5.3-flash, gemma4, deepseekv4.1-flash-1017*, "
            "kimi-k3.1-pro (also video), qwen38-27b; stop: sarvam-105b/glm5.3/gemma4 max 4 (400), others accept more; "
            "only gemma4 honours x-session-affinity; qwen38-27b structured output needs reasoning_effort none; "
            "max_tokens default 2048 on glm5.3 only (set it explicitly — reasoning counts against it); "
            "body limit 10 MiB (32 MiB deepseekv4.1-flash-1017); auth failures are 403 not 401. "
            "Context: sarvam-105b 128K; glm5.3/glm5.3-flash/deepseek/kimi 1M; gemma4/qwen38-27b 256K."
        ),
    },
    "/v2/responses": {
        "method": "POST",
        "model": "sarvam-105b | sarvam-105b-conversations | glm5.3 | glm5.3-flash | gemma4 | deepseekv4.1-flash-1017 | deepseekv4.1-flash-1017-interactive | deepseekv4-pro (provisioned) | kimi-k3.1-pro (provisioned) | qwen38-27b",
        "content_type": "application/json",
        "request_body": {
            "model":             "str, required",
            "input":             "str | list of items, required",
            "instructions":      "str",
            "max_output_tokens": "int — no default cap; always set it",
            "reasoning":         "{effort: none|low|medium|high|max (per model), summary: auto|detailed}",
            "tools":             "FLAT shape {type:'function', name, description, parameters, strict}; the nested chat shape -> 400",
            "text":              "{format: {type: text|json_object|json_schema}}",
            "stream":            "bool; ends on response.completed|incomplete|failed (no [DONE])",
        },
        "notes": (
            "Stateless: store must be false/omitted; previous_response_id, conversation, background:true, "
            "max_tool_calls, prompt, item_reference -> 400; GET /v2/responses/{id} always 404. "
            "n and seed are ignored (open-weight models return 400 for n, even n=1) and open-weight models reject stop. "
            "glm5.3 / glm5.3-flash accept only low|high. top_k returns 400 on glm5.3, kimi-k3.1-pro, qwen38-27b and deepseekv4.1-flash-1017 (the -interactive variant accepts it). Logprobs: send top_logprobs with "
            "include=['message.output_text.logprobs'] (400 on glm5.3, gemma4, kimi-k3.1-pro). GET /v2/responses and "
            "DELETE /v2/responses/{id} return 405."
        ),
    },
    "/v2/embeddings": {
        "method": "POST",
        "model": "embeddinggemma-2 (Provisioned Throughput)",
        "content_type": "application/json",
        "request_body": {
            "model":           "str, required — 'embeddinggemma-2'",
            "input":           "str | list[str], required — each up to 8,192 tokens; an empty list -> 400",
            "encoding_format": "float (default) | base64 (768 little-endian float32). bytes / bytes_only / int8 -> 400",
            "dimensions":      "NOT supported — any value -> 400. Truncate to the first N values and re-normalise yourself",
        },
        "response": {
            "data": "list of {object:'embedding', index, embedding:[768 floats]} in input order",
            "usage": "{prompt_tokens, total_tokens, completion_tokens:0}",
        },
        "notes": (
            "OpenAI-compatible. The API adds NO task prefix — prepend one yourself: "
            "'task: search result | query: ' (queries), 'title: none | text: ' (documents), "
            "'task: question answering | query: ', 'task: fact checking | query: ', "
            "'task: classification | query: ', 'task: clustering | query: ', "
            "'task: sentence similarity | query: ', 'task: code retrieval | query: '. "
            "Billed INR 2 per 1M input tokens. The path is documented on the model page but is not yet in the public OpenAPI spec."
        ),
    },
    "/v2/models": {
        "method": "GET",
        "content_type": "-",
        "response": {"data": "list of {id, created, owned_by, access: standard|provisioned}"},
        "notes": (
            "Also GET /v2/models/{model_id}. deepseekv4-pro is listed for every key (400 without access); "
            "kimi-k3.1-pro, clef and embeddinggemma-2 appear only once Sarvam has enabled "
            "Provisioned Throughput for your org (contact support)."
        ),
    },
    "/v2/dictate": {
        "method": "POST",
        "model": "dictate-v1 (alias that tracks the latest dated snapshot; pin e.g. dictate-v1-2026-11-05 for stable behaviour)",
        "content_type": "multipart/form-data",
        "request_body": {
            "file":          "file, required — <=30 s, <=10,000,000 bytes (WAV, MP3, AAC, AIFF, OGG, Opus, FLAC, MP4/M4A, AMR, WMA, WebM)",
            "language_code": "auto (default) | hi-IN, bn-IN, kn-IN, ml-IN, mr-IN, or-IN (Odia), pa-IN, ta-IN, te-IN, en-IN, gu-IN, as-IN, ur-IN, ne-IN, kok-IN, ks-IN, sd-IN, sa-IN, sat-IN, mni-IN, brx-IN, mai-IN, doi-IN",
            "mode":          "transcribe (default) | verbatim | translit | codemix",
            "style":         "JSON {preset: none|light|clean, rules: str<=2000}; prefix/suffix -> 400",
            "vocabulary":    "JSON list (<=1000) of {word 1-64, sounds_like[<=5], description<=200}",
            "context":       "JSON {text<=2000, reference<=50000}",
            "output_rules":  "str<=4000 — derive an extra `output` from the whole recording",
            "model":         "str — pin a snapshot",
        },
        "response": {"text": "finished text", "transcript": "raw", "corrections": "[{heard, wrote, source}]", "degraded": "llm_timeout|llm_error|llm_guard_failed|llm_context_limit|asr_error|asr_timeout|null", "usage": "{audio_duration_s, words, llm_input_tokens, llm_output_tokens}", "output": "only with output_rules"},
        "notes": (
            "Send options as multipart FORM PARTS holding JSON text — query params are ignored and empty-string "
            "parts return 400. Each non-file part <=1 MiB; body <=12,097,152 bytes; no trailing slash. "
            "Billed per minute incl. silence. Long audio: POST /v2/dictate/jobs (<=1 h)."
        ),
    },
    "/v2/dictate/jobs": {
        "method": "POST (create) | GET /v2/dictate/jobs/{job_id} (poll)",
        "content_type": "multipart/form-data (Content-Length required)",
        "request_body": {
            "file | audio_url": "exactly one. file: gateway 413 at ~100 MB; audio_url: https, port 443/8443, no private addresses, <=3 redirects",
            "language_code / mode / style / vocabulary / context / output_rules / model": "as /v2/dictate",
            "callback":         "JSON {url (https, 443/8443, no redirects), auth_token (1-4096 printable ASCII; sent as X-SARVAM-JOB-CALLBACK-TOKEN)}",
        },
        "response": {"create": "202 {job_id, job_state}", "poll": "{job_state Accepted|Pending|Running|Completed|Failed, created_at, completed_at, expires_at (7 days after completion, then 404), error{code,message}, result{...as /v2/dictate plus segments, sections}}"},
        "notes": "Each POST creates a new billed job (no idempotency key). A Failed job still returns HTTP 200. Poll every 5 s or slower. Live WebSocket sessions last up to 3 hours, 60 s idle timeout.",
    },
    "/voices/create": {
        "method": "POST",
        "model": "Sarvam Instant Voice Cloning (beta)",
        "content_type": "multipart/form-data",
        "request_body": {
            "file":     "file, required — WAV/MP3/FLAC/OPUS/AAC/MULAW/ALAW/LINEAR16, <=50 MB, ideally 10-15 s single speaker",
            "name":     "str 1-100, required",
            "language": "BCP-47 of the reference audio, required",
            "style / gender": "optional labels",
            "remove_background_noise": "bool, default true",
        },
        "response": {"data": "{voice_id (svc-<uuid>), status, reference_text, background_noise_removed}"},
        "notes": "Rejected Studio-only fields (400): consent, passage_id, noise_reduction, enable_noise_reduction, accent, ref_text. 403 TIER_LIMIT_REACHED at the org voice cap (50 on Starter); 422 if audio fails quality/ASR checks. Also: GET /voices (list: search, gender, accent, limit<=200, offset), GET /voices/{id}, DELETE /voices/delete/{id} (204).",
    },
    "/voices/clone": {
        "method": "POST",
        "model": "Sarvam Instant Voice Cloning (beta)",
        "content_type": "multipart/form-data",
        "request_body": {
            "voice_id | ref_audio": "exactly one (400 otherwise). ref_audio <=10 MB, <=15 s",
            "text":                 "str, required, <=1000 chars",
            "language_code":        "as/bn/en/gu/hi/kn/ml/mr/od/pa/ta/te -IN; optional (auto-detected from text)",
            "pace":                 "0.5-2.0; mutually exclusive with max_audio_duration",
            "output_audio_codec":   "wav (default) | mp3 | flac | opus | aac | linear16 | mulaw | alaw",
            "speech_sample_rate":   "8000..48000, default 24000; opus needs 8000/16000/24000/48000",
            "enable_qc / enable_vad / remove_background_noise / enable_text_normalization": "bools (vad default true; noise removal only with ref_audio, API default false here)",
            "min_audio_duration / max_audio_duration": "seconds; max >= min",
        },
        "response": {"audio_b64": "base64 audio", "audio_duration": "seconds", "request_id": "str"},
        "notes": "Also /voices/clone/stream (HTTP) and a WebSocket variant. language_code became optional 2026-10-26. 1000-char text limit (400 above).",
    },
    "/voices/watermark/detect": {
        "method": "POST",
        "content_type": "multipart/form-data",
        "request_body": {"file": "WAV/MP3/FLAC/OGG/M4A/WebM, <=10 MB, first 120 s analysed"},
        "response": {"data": "{verdict: watermarked|not_detected|inconclusive, z_score, n_pairs_scored, analysed_seconds, algorithm_version, inconclusive, probability, p_value}"},
        "notes": "5 requests/minute; free. Clips under ~5 s are usually inconclusive; z_score above ~3.5 is typically watermarked.",
    },
})


# ---------------------------------------------------------------------------
# Pricing — INR, excluding GST. Source: docs.sarvam.ai/api/getting-started/pricing
# Last reviewed against the docs: 2026-12-02.
# Per-plan keys: payg (Pay as you go) | pro | growth | business (omitted where the
# docs show "—" for Business). Token models are priced per 1M tokens and are identical on
# every plan. Always direct end users to the dashboard for their live rate.
# ---------------------------------------------------------------------------

PLANS: dict[str, dict[str, Any]] = {
    "payg":       {"name": "Pay as you go", "monthly_fee_inr": 0,        "support": "Community"},
    "pro":        {"name": "Pro",           "monthly_fee_inr": 9999,     "support": "Email"},
    "growth":     {"name": "Growth",        "monthly_fee_inr": 49999,    "support": "Email"},
    "business":   {"name": "Business",      "monthly_fee_inr": 199999,   "support": "Priority",
                   "note": "Includes everything in Growth, plus INR 1,99,999 of credits and the best public API rates."},
    "enterprise": {"name": "Enterprise",    "monthly_fee_inr": None,     "support": "Dedicated"},
}


def _per_plan(payg: float, pro: float, growth: float, business: float | None = None) -> dict[str, float]:
    rates = {"payg": payg, "pro": pro, "growth": growth}
    if business is not None:
        rates["business"] = business
    return rates


def _tokens(inp: float, cached: float | None, out: float | None, note: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "unit": "per 1M tokens",
        "rates_inr": {"input": inp, "cached_input": cached, "output": out},
        "same_on_all_plans": True,
        "access": "provisioned" if note.startswith("Provisioned Throughput") else "serverless",
        "tier": note,
    }
    if entry["access"] == "provisioned":
        entry["how_to_get_access"] = (
            "Enabled per organisation — contact Sarvam support (support@sarvam.ai, "
            "https://docs.sarvam.ai/api/getting-started/help) with the model and your expected volume."
        )
    return entry


PRICING: dict[str, dict[str, Any]] = {
    # Speech
    "saaras:v4":            {"unit": "per minute of audio", "rates_inr_by_plan": _per_plan(0.49, 0.45, 0.41, 0.38),
                             "tier": "recommended, latest. Same rate for REST, streaming and batch"},
    "saaras:v3":            {"unit": "per minute of audio", "rates_inr_by_plan": _per_plan(0.49, 0.45, 0.41, 0.38), "tier": "legacy"},
    "saaras:v3-realtime":   {"unit": "per minute of audio", "rates_inr_by_plan": _per_plan(0.49, 0.45, 0.41, 0.38), "tier": "streaming"},
    "saaras:v4+diarization": {"unit": "per minute of audio", "rates_inr_by_plan": _per_plan(0.59, 0.54, 0.50, 0.47),
                             "tier": "batch STT with with_diarization=true"},
    "bulbul:v3":            {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(3.00, 2.85, 2.70, 2.60),
                             "tier": "API default model. Bulbul V3 reached end of life on Voice Agents on 2026-11-30 but stays on the TTS API"},
    "bulbul:v4-flash":      {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(2.00, 1.85, 1.70), "tier": "latest"},
    "instant-voice-cloning": {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(2.00, 2.00, 2.00, 2.00),
                             "tier": "beta. /voices/watermark/detect is free"},
    "dictate":              {"unit": "per minute of audio (silence included)",
                             "rates_inr_by_plan": _per_plan(0.50, 0.475, 0.45, 0.40),
                             "tier": "clip, job and live socket. Failed calls and degraded results are not billed"},
    # Text
    "mayura:v1":            {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(2.00, 1.70, 1.50, 1.35),
                             "tier": "Translate, formal and colloquial"},
    "sarvam-translate:v1":  {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(2.00, 1.70, 1.50, 1.35),
                             "tier": "Translate (same published Translate rate)"},
    "transliterate":        {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(2.00, 2.00, 1.80, 1.70), "tier": "/transliterate"},
    "language-identification": {"unit": "per 1,000 characters", "rates_inr_by_plan": _per_plan(0.35, 0.35, 0.31, 0.29), "tier": "/text-lid"},
    # Document AI
    "sarvam-vision":        {"unit": "per page", "rates_inr_by_plan": _per_plan(0.50, 0.50, 0.50, 0.50),
                             "tier": "Document AI parse"},
    "doc-extract-basic":    {"unit": "per page", "rates_inr_by_plan": _per_plan(1.00, 1.00, 1.00, 0.80), "tier": "extract mode=basic"},
    "doc-extract-advanced": {"unit": "per page", "rates_inr_by_plan": _per_plan(2.50, 2.50, 2.50), "tier": "extract mode=advanced"},
    "document-translation": {"unit": "per 1,000 billable characters, per target language",
                             "rates_inr_by_plan": _per_plan(5.00, 5.00, 4.50, 4.00),
                             "tier": "rounded up to the nearest rupee, minimum INR 1"},
    "dubbing":              {"unit": "per minute of source media x target languages",
                             "rates_inr_by_plan": _per_plan(40, 36, 30, 24), "tier": "editor_flow=false"},
    "dubbing-editor-flow":  {"unit": "per minute of source media x target languages",
                             "rates_inr_by_plan": _per_plan(80, 80, 75), "tier": "editor_flow=true"},
    # LLMs (INR per 1M tokens; reasoning tokens bill as output)
    "sarvam-105b":          _tokens(10, 0.25, 25, "serverless. Introductory pricing through the end of 2026"),
    "sarvam-105b-conversations": _tokens(10, 0.25, 25, "serverless. Same rate as sarvam-105b; introductory pricing through the end of 2026"),
    "sarvam-prism":         _tokens(4, None, 0, "serverless. Input tokens only; the state is billed once per request however many questions you ask"),
    "glm5.3":               _tokens(126, 20, 390, "serverless"),
    "glm5.3-flash":         _tokens(13.5, 2.5, 45, "serverless"),
    "gemma4":               _tokens(35, 10, 90, "serverless (Gemma 4 31B)"),
    "deepseekv4.1-flash-1017": _tokens(14, 0.25, 55, "serverless. Cut from 25/0.5/105 on 2026-11-07; introductory pricing through the end of 2026"),
    "deepseekv4.1-flash-1017-interactive": _tokens(25, 0.5, 105, "serverless. >200 tokens/s (about 80 on the standard model)"),
    "deepseekv4-pro":       _tokens(115, 4, 350, "Provisioned Throughput — enabled per org (contact support)"),
    "kimi-k3.1-pro":        _tokens(200, 20, 950, "Provisioned Throughput — enabled per org (contact support)"),
    "qwen38-27b":           _tokens(18, 5, 230, "serverless (Qwen 3.8 27B)"),
    "clef":                 _tokens(20, None, None, "Provisioned Throughput decision model (contact support), billed on input only"),
    "embeddinggemma-2":     _tokens(2, None, None, "Provisioned Throughput (contact support), billed on input only, POST /v2/embeddings"),
}

PROVISIONED_THROUGHPUT_NOTE = (
    "Provisioned Throughput models (deepseekv4-pro, kimi-k3.1-pro, clef, embeddinggemma-2) "
    "are NOT self-serve: capacity is set up for your workload and enabled per organisation. Contact "
    "Sarvam support (support@sarvam.ai, https://docs.sarvam.ai/api/getting-started/help) with the model "
    "you need and your expected volume. Without access deepseekv4-pro returns 400 and the others 404."
)

PRICING_DISCLAIMER = (
    "Prices are in INR, exclude GST, and mirror docs.sarvam.ai/api/getting-started/pricing "
    "as of 2026-12-02. Introductory pricing on sarvam-105b, sarvam-105b-conversations and "
    "deepseekv4.1-flash-1017 runs through the end of 2026. Credits never expire; new verified "
    "users receive INR 100 of free credits. Exhausted credits return HTTP 402 "
    "(insufficient_quota_error), which is separate from 429. Confirm live rates at "
    "https://indus.sarvam.ai/billing before quoting production numbers."
)

# Deprecated / removed — do not recommend.
DEPRECATED_MODELS: dict[str, str] = {
    "sarvam-m": "Deprecated and no longer served — use sarvam-105b.",
    "sarvam-30b": "Deprecated — use sarvam-105b.",
    "sarvam-30b-16k": "Retired fixed-context variant — use sarvam-105b (full 128K context).",
    "sarvam-105b-32k": "Retired fixed-context variant — use sarvam-105b (full 128K context).",
    "saaras:v2.5": "Deprecated — use saaras:v4.",
    "saarika:v2.5": "Deprecated; docs say do not use it — use saaras:v4 with mode='transcribe'.",
    "bulbul:v2": "Removed — returns HTTP 400. Use bulbul:v4-flash or bulbul:v3.",
    "bulbul:v1": "Deprecated since 2025-04-30 — use bulbul:v4-flash or bulbul:v3.",
    "bulbul:v3-beta": "Beta tag replaced by the stable bulbul:v3 (2026-02); rejected by self-hosted Bulbul.",
    "kimi-k3": "No longer offered (2026-11-06) — use kimi-k3.1-pro or glm5.3-flash.",
    "mimo-v2.6-flash": "No longer offered (2026-11-06) — use glm5.3-flash for the lowest price.",
    "mimo-v2.6-pro": "No longer offered (2026-11-06).",
}


# ---------------------------------------------------------------------------
# Rate limits — per plan, per API. Source: docs.sarvam.ai/api/getting-started/pricing#rate-limits
# Last reviewed against the docs: 2026-12-02. Every limit is requests per minute,
# WebSockets included (the limiter counts new connections opened per minute).
# Document AI publishes no Business column.
# ---------------------------------------------------------------------------

def _limit(payg: int, pro: int, growth: int, business: int | None = None,
           unit: str = "req/min", **extra: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {"unit": unit, "payg": payg, "pro": pro, "growth": growth}
    if business is not None:
        entry["business"] = business
    return {**entry, **extra}


RATE_LIMITS: dict[str, dict[str, Any]] = {
    "stt_rest":            _limit(150, 200, 1000, 4000),
    "stt_websocket":       _limit(150, 200, 1000, 4000, note="Realtime /speech-to-text-realtime/ws and legacy /speech-to-text/ws. Counts connections opened per minute."),
    "stt_batch":           _limit(20, 100, 500, 700, note="Poll no faster than your plan allows (SDK default 5 s)."),
    "tts_rest_and_http_stream": _limit(150, 200, 1000, 4000, note="bulbul:v3 and bulbul:v4-flash"),
    "tts_websocket":       _limit(150, 200, 1000, 4000, note="Counts connections opened per minute."),
    "dictate_clip":        _limit(150, 200, 1000, 4000, note="POST /v2/dictate"),
    "dictate_jobs":        _limit(20, 100, 500, 700, note="create, read, delete. Poll every 5 s or slower."),
    "dictate_live_websocket": _limit(150, 200, 1000, 4000, note="Session lasts up to 3 hours; closes after 60 s with no client message."),
    "voice_cloning":       _limit(60, 200, 300, 1000),
    "voice_watermark_detect": {"unit": "req/min", "all_plans": 5, "note": "Free, consumes no credits."},
    "translate_transliterate_lid": _limit(60, 200, 1000, 2000, note="POST /translate, /transliterate, /text-lid"),
    "llm_default":         _limit(50, 200, 1000, 2000, note="gemma4, glm5.3, glm5.3-flash, deepseekv4.1-flash-1017(-interactive), deepseekv4-pro, kimi-k3.1-pro, qwen38-27b"),
    "llm_sarvam_105b":     _limit(60, 200, 1000, 2000, note="sarvam-105b and sarvam-105b-conversations"),
    "decision_and_embedding": _limit(120, 500, 1200, 2000, note="sarvam-prism, clef, embeddinggemma-2"),
    "dubbing":             _limit(5, 50, 300, 300),
    "doc_ai_parse":        _limit(200, 300, 400, pages_per_request=20),
    "doc_ai_extract":      _limit(30, 50, 60, pages_per_request=500),
    "doc_ai_split":        _limit(60, 120, 180, pages_per_request=500),
    "doc_ai_classify":     _limit(100, 150, 200, pages_per_request=20),
    "document_translation": _limit(200, 500, 1000, 1000, pages_per_request=500, note="Document Translation job endpoints. Poll live-status every 10-15 s."),
}

RATE_LIMITS_DISCLAIMER = (
    "Limits are the published per-plan defaults (docs.sarvam.ai, reviewed 2026-12-02); see your "
    "own at https://indus.sarvam.ai/rate-limits. Exceeding them returns 429 (rate_limit_exceeded_error, "
    "with a Retry-After header on some APIs); 503 means load shedding — retry both with exponential "
    "backoff. A rejected WebSocket is closed with code 1003; open connections gradually rather than in "
    "a burst. Limits are per account: every API key in the account shares one pool (a few Token "
    "Factory migration guides still say per API key; the pricing page is authoritative). Limits above Business need an Enterprise "
    "arrangement. Document AI page limits are authoritative via GET /doc-ai/v1/capabilities."
)


# ---------------------------------------------------------------------------
# Integrations, migrations and self-hosting — served by sarvam_code_integration.
# Source: docs.sarvam.ai/api/integration/*, /api/migrations/*, /api/self-hosted/*
# Last reviewed against the docs: 2026-12-02.
# ---------------------------------------------------------------------------

_DOCS = "https://docs.sarvam.ai"

INTEGRATIONS: dict[str, dict[str, Any]] = {
    "livekit": {
        "kind": "voice agent framework (Python)",
        "install": 'pip install "livekit-agents[sarvam]>=1.9.0,<2"',
        "classes": "sarvam.STTRealtime, sarvam.LLM, sarvam.TTS",
        "recommended_config": (
            'sarvam.STTRealtime(model="saaras:v4", language="auto", mode="transcribe", stream_type="fast"); '
            'sarvam.LLM(model="sarvam-105b-conversations"); '
            'sarvam.TTS(target_language_code="en-IN", model="bulbul:v4-flash", speaker="dev_en_conversational")'
        ),
        "pitfalls": [
            "Always set the STT model: the plugin default is saaras:v3-realtime, which closes with 4000 "
            "beta_access_required on accounts not enabled for it.",
            "The plugin TTS default is bulbul:v3; set model='bulbul:v4-flash' explicitly.",
            "Odia is or-IN on realtime STT, od-IN on TTS.",
            "From plugin 1.7.1, sarvam-30b, sarvam-30b-16k, sarvam-105b-32k and sarvam-m raise ValueError.",
        ],
        "docs": [f"{_DOCS}/api/integration/build-voice-agent-with-live-kit",
                 f"{_DOCS}/api/integration/livekit-production-best-practices"],
    },
    "pipecat": {
        "kind": "voice agent framework (Python)",
        "install": 'pip install "pipecat-ai[sarvam]>=1.14"  (add daily/websocket/runner extras for transports)',
        "classes": "SarvamRealtimeSTTService (saaras:v4, since 1.8.0), SarvamLLMService, SarvamTTSService "
                   "(bulbul:v4-flash since 1.13.0); SarvamSTTService is the legacy STT service",
        "recommended_config": (
            'SarvamRealtimeSTTService(stream_type="fast"); SarvamLLMService with model="sarvam-105b" and '
            'reasoning_effort="none" (first token 8.9 s -> 0.3 s in the docs\' test); SarvamTTSService(model="bulbul:v4-flash")'
        ),
        "pitfalls": [
            "Pipecat's type hint lists only low/medium/high for reasoning_effort, but 'none' is sent as-is and is "
            "what you want for voice.",
            "SarvamLLMService rejects retired names (sarvam-30b, sarvam-30b-16k, sarvam-105b-32k, sarvam-m).",
            "Use an 8000 Hz TTS sample rate on telephony transports.",
        ],
        "docs": [f"{_DOCS}/api/integration/build-voice-agent-with-pipecat",
                 f"{_DOCS}/api/integration/pipecat-production-guide"],
    },
    "vapi": {
        "kind": "hosted voice agent platform (custom STT/LLM/TTS servers)",
        "install": "npm install express ws sarvamai dotenv",
        "models": "Saaras v4 STT, Sarvam-105B, Bulbul v4 Flash (11 languages)",
        "docs": [f"{_DOCS}/api/integration/build-voice-agent-with-vapi"],
    },
    "twilio": {
        "kind": "telephony / WhatsApp",
        "install": "pip install flask twilio sarvamai python-dotenv requests   (phone agent: pipecat-ai[websocket,sarvam,runner])",
        "docs": [f"{_DOCS}/api/integration/build-voice-agent-with-twilio"],
    },
    "exotel": {
        "kind": "telephony (via Pipecat)",
        "install": "pip install pipecat-ai[websocket,sarvam,runner] python-dotenv loguru",
        "docs": [f"{_DOCS}/api/integration/build-voice-agent-with-exotel"],
    },
    "vobiz": {
        "kind": "telephony",
        "install": 'pip install fastapi httpx python-dotenv python-multipart "uvicorn[standard]"',
        "docs": [f"{_DOCS}/api/integration/build-voice-agent-with-vobiz"],
    },
    "langchain": {
        "kind": "LLM framework (Python)",
        "install": "pip install langchain-sarvam",
        "classes": 'from langchain_sarvam import ChatSarvam; ChatSarvam(model="sarvam-105b")',
        "pitfalls": [
            "langchain-sarvam reads SARVAM_API_BASE_URL and expects it to end in /v1 "
            "(default https://api.sarvam.ai/v1). sarvam-mcp reads the same variable WITHOUT /v1 — don't share "
            "one value between them.",
            "sarvam-105b reasons by default: give it a generous max_tokens (the docs use 4096).",
        ],
        "docs": [f"{_DOCS}/api/integration/langchain"],
    },
    "vercel-ai-sdk": {
        "kind": "TypeScript AI SDK provider",
        "install": "npm install sarvam-ai-sdk ai@7",
        "classes": 'import { sarvam } from "sarvam-ai-sdk"; sarvam.languageModel("sarvam-105b"), '
                   'sarvam.transcription("saaras:v4"), sarvam.speech("bulbul:v3"), sarvam.translation("mayura:v1")',
        "pitfalls": ["sarvam-ai-sdk tracks one major version of `ai` (currently 7): pin it, don't install ai@latest."],
        "docs": [f"{_DOCS}/api/integration/vercel-ai-sdk"],
    },
    "n8n": {
        "kind": "workflow automation",
        "install": "Settings -> Community Nodes -> n8n-nodes-sarvam (or npm install n8n-nodes-sarvam when self-hosted)",
        "pitfalls": ["Create a 'Sarvam AI API' credential and attach it to each Sarvam node."],
        "docs": [f"{_DOCS}/api/integration/n8n"],
    },
    "dify": {
        "kind": "no-code chatbot / agent / workflow builder (Dify Cloud or self-hosted)",
        "install": "Dify Marketplace plugin sarvamai/sarvam (Marketplace > search Sarvam > Install, then "
                   "Integrations > Model Provider > Sarvam > Add API Key)",
        "models": "Chat: sarvam-105b, sarvam-105b-conversations, glm5.3, glm5.3-flash, gemma4, "
                  "deepseekv4.1-flash-1214, deepseekv4.1-flash-1017, deepseekv4.1-flash-1017-interactive, "
                  "qwen38-27b; STT saaras:v4; TTS bulbul:v4-flash (no embedding or rerank models)",
        "pitfalls": [
            "Set the default models first (sarvam-105b / saaras:v4 / bulbul:v4-flash): the voice options "
            "stay hidden in Features until a default speech model is set.",
            "Dify's voice Language list only filters voices (English and Hindi). The plugin picks the language "
            "from the script of each answer, except Marathi, which shares Devanagari and is read as Hindi.",
            "A model setting applies only when its switch is on; with the switch off, Sarvam's default applies "
            "whatever value Dify shows.",
            "Recordings are capped at 30 s (the plugin's STT limit); use the Batch STT API for longer audio.",
            "Self-hosted Dify must send images as base64 (MULTIMODAL_SEND_FORMAT=base64, Dify's default), "
            "not image URLs.",
        ],
        "docs": [f"{_DOCS}/api/integration/dify"],
    },
    "openai-sdk": {
        "kind": "drop-in client",
        "install": "pip install openai",
        "classes": 'OpenAI(api_key=SARVAM_API_KEY, base_url="https://api.sarvam.ai/v1")  # /v2 for open-weight '
                   "models, Responses and embeddings",
        "pitfalls": ["Change base_url, api_key and model; nothing else. Reasoning comes back alongside the content."],
        "docs": [f"{_DOCS}/api/token-factory/migrations/from-openrouter/overview"],
    },
}

SHARED_MIGRATION_NOTES = [
    "Auth header is api-subscription-key: <key>; auth failures return 403, not 401.",
    "TTS needs language_code on every request and returns JSON with base64 audio in `audios` "
    "(not raw bytes); /text-to-speech/stream returns raw audio.",
    "Voices are a fixed list of speaker names (no voice-discovery call): sarvam_code_speakers.",
    "REST STT takes up to 30 s of audio; longer or diarized audio uses the Batch API.",
]

MIGRATIONS: dict[str, dict[str, Any]] = {
    "elevenlabs": {
        "auth": "xi-api-key -> api-subscription-key",
        "param_map": {
            "voice_id": "speaker (plain lowercase name, e.g. shubh)",
            "model_id": "model (bulbul:v3 | bulbul:v4-flash)",
            "voice_settings.stability / similarity_boost / use_speaker_boost": "not needed (built into the voice)",
            "voice_settings.style": "pick a different speaker",
            "voice_settings.speed": "pace (0.5-2.0)",
            "output_format": "speech_sample_rate + output_audio_codec",
            "pronunciation_dictionary_locators": "dict_id",
            "STT model_id (scribe_*)": "model saaras:v4",
            "STT diarize": "with_diarization (Batch API)",
            "STT webhook": "callback {url, auth_token} on a Batch job",
        },
        "docs": [f"{_DOCS}/api/migrations/from-elevenlabs/overview"],
    },
    "cartesia": {
        "auth": "Authorization: Bearer -> api-subscription-key",
        "param_map": {
            "model_id (sonic-*)": "model (bulbul:v3 | bulbul:v4-flash)",
            "voice {mode, id}": "speaker",
            "output_format {container, encoding, sample_rate}": "speech_sample_rate + output_audio_codec",
            "generation_config.emotion": "pick a different speaker",
            "generation_config.speed": "pace (0.5-2.0)",
            "pronunciation_dict_id": "dict_id",
            "language (two-letter)": "language_code (BCP-47, required)",
            "/tts/sse": "POST /text-to-speech/stream",
        },
        "docs": [f"{_DOCS}/api/migrations/from-cartesia/overview"],
    },
    "deepgram": {
        "auth": "Authorization: Token -> api-subscription-key",
        "param_map": {
            "model (nova-*)": "model saaras:v4",
            "language": "language_code (e.g. en-IN; unknown to auto-detect)",
            "diarize_model": "with_diarization + num_speakers (Batch API only)",
            "smart_format / punctuate / numerals": "handled automatically",
            "endpointing / vad_events (streaming)": "high_vad_sensitivity + vad_signals",
            "results.channels[0].alternatives[0].transcript": "transcript",
        },
        "docs": [f"{_DOCS}/api/migrations/from-deepgram/overview"],
    },
    "gemini": {
        "auth": "x-goog-api-key -> api-subscription-key",
        "param_map": {
            "POST /v1beta/interactions": "POST /v1/chat/completions",
            "input": "messages [{role, content}]",
            "system_instruction": "a system message in messages",
            "generation_config.temperature / top_p / max_output_tokens / stop_sequences": "temperature, top_p, max_tokens, stop",
            "previous_interaction_id": "resend the full messages list",
            "interaction.output_text": "choices[0].message.content",
        },
        "docs": [f"{_DOCS}/api/migrations/from-gemini/overview"],
    },
    "openai-compatible": {
        "auth": "Bearer key -> your Sarvam key (OpenAI SDK sends it as Authorization)",
        "param_map": {"base_url": "https://api.sarvam.ai/v1 (sarvam-105b) or https://api.sarvam.ai/v2 (open-weight models)"},
        "docs": [f"{_DOCS}/api/token-factory/migrations/from-openrouter/overview",
                 f"{_DOCS}/api/token-factory/migrations/from-together/overview",
                 f"{_DOCS}/api/token-factory/migrations/from-fireworks/overview"],
    },
}

SELF_HOSTED: dict[str, Any] = {
    "summary": (
        "Saaras v3 (STT), Bulbul v3 (TTS) and Sarvam Vision (OCR) run in your own AWS account on Amazon "
        "SageMaker via AWS Marketplace — data never leaves your VPC. Billed as AWS instance-hours; no "
        "license key. Recommended instance: ml.g6e.xlarge. Choose it for data residency, steady high "
        "volume or air-gapped apps; use api.sarvam.ai for getting started and spiky traffic."
    ),
    "contract_differences": [
        "Send the request-time model id (saaras:v3, bulbul:v3), not the package version (e.g. saaras:v3.1).",
        "Self-hosted Bulbul accepts only model 'bulbul:v3' (bulbul:v3-beta and v2 are rejected).",
        "InvokeEndpoint collapses every error to HTTP 424: branch on OriginalStatusCode + error.code.",
        "Overload is error.code service_overloaded (429 on STT, 503 on TTS/Vision) with a retry_after in the body.",
        "No outbound internet: no webhooks or callbacks — poll or read results yourself.",
    ],
    "limits": {
        "realtime_invoke": "60 s and ~6 MB per request/response",
        "saaras_v3_rest_audio": "30 s (use streaming for longer)",
        "bulbul_v3_text": "2,500 chars real-time, 3,500 streaming; <= 24000 Hz output",
        "vision": "5 pages per sync request recommended; 500 pages per document (413); 50 MB per async file",
    },
    "docs": [f"{_DOCS}/api/self-hosted/introduction", f"{_DOCS}/api/self-hosted/hosted-vs-self-hosted",
             f"{_DOCS}/api/self-hosted/sagemaker/limitations", f"{_DOCS}/api/self-hosted/sagemaker/errors"],
}
