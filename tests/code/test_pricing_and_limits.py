"""Docs-synced pricing + rate-limit tables and the tools that serve them."""

from __future__ import annotations

from fastmcp import Client

from sarvam_mcp.code import _data


def test_every_priced_service_has_rates():
    for key, entry in _data.PRICING.items():
        assert "unit" in entry, key
        assert "rates_inr_by_plan" in entry or "rates_inr" in entry, key


def test_key_prices_match_docs():
    p = _data.PRICING
    assert p["bulbul:v4-flash"]["rates_inr_by_plan"] == {"payg": 2.00, "pro": 1.85, "growth": 1.70}
    v3 = {"payg": 3.00, "pro": 2.85, "growth": 2.70, "business": 2.60}
    assert p["bulbul:v3"]["rates_inr_by_plan"] == v3
    assert p["saaras:v4"]["rates_inr_by_plan"]["growth"] == 0.41
    assert p["dubbing"]["rates_inr_by_plan"] == {"payg": 40, "pro": 36, "growth": 30, "business": 24}
    assert "business" not in p["dubbing-editor-flow"]["rates_inr_by_plan"]  # docs: "—"
    assert p["doc-extract-basic"]["rates_inr_by_plan"]["business"] == 0.80
    assert p["dictate"]["rates_inr_by_plan"]["business"] == 0.40
    assert p["sarvam-105b"]["rates_inr"] == {"input": 10, "cached_input": 0.25, "output": 25}
    assert p["deepseekv4.1-flash-1017"]["rates_inr"]["output"] == 55  # cut 2026-11-07
    assert p["sarvam-prism"]["rates_inr"]["output"] == 0


def test_rate_limits_match_docs():
    r = _data.RATE_LIMITS
    assert (r["stt_rest"]["payg"], r["stt_rest"]["growth"], r["stt_rest"]["business"]) == (150, 1000, 4000)
    assert r["llm_sarvam_105b"]["growth"] == 1000
    assert r["voice_cloning"] == {"unit": "req/min", "payg": 60, "pro": 200, "growth": 300, "business": 1000}
    assert r["decision_and_embedding"]["business"] == 2000
    assert "business" not in r["doc_ai_parse"]
    assert all(e["unit"] == "req/min" for e in r.values())
    assert r["doc_ai_extract"]["pages_per_request"] == 500
    assert r["voice_watermark_detect"]["all_plans"] == 5


def test_deprecated_models_not_priced():
    assert not set(_data.DEPRECATED_MODELS) & set(_data.PRICING)


async def test_pricing_tool_plan_filter():
    from sarvam_mcp.server import build_server

    async with Client(build_server()) as c:
        out = (
            await c.call_tool("sarvam_code_pricing", {"model": "bulbul:v4-flash", "plan": "pro"})
        ).data
        assert out["found"] and out["rate_inr"] == 1.85
        dep = (await c.call_tool("sarvam_code_pricing", {"model": "sarvam-30b"})).data
        assert dep["found"] is False and "sarvam-105b" in dep["deprecated"]
        lim = (await c.call_tool("sarvam_code_rate_limits", {"api": "tts_websocket"})).data
        assert lim["found"] and lim["unit"] == "req/min" and lim["business"] == 4000
        none = (await c.call_tool("sarvam_code_rate_limits", {"api": "nope"})).data
        assert none["found"] is False
