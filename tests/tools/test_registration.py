"""Smoke test: every expected tool registers on the FastMCP server.

This is the minimum bar for "ships" — if a tool fails to import or
register, the server won't start and Claude Desktop will fail silently.
"""

from __future__ import annotations

EXPECTED_TOOLS = {
    # API key management
    "sarvam_tools_set_api_key",
    # Atomic — one tool per Sarvam endpoint
    "sarvam_tools_stt_transcribe",
    "sarvam_tools_stt_batch_submit",
    "sarvam_tools_stt_batch_status",
    "sarvam_tools_stt_realtime",
    "sarvam_tools_tts_speak",
    "sarvam_tools_tts_stream",
    "sarvam_tools_translate",
    "sarvam_tools_transliterate",
    "sarvam_tools_identify_language",
    "sarvam_tools_text_analytics",
    "sarvam_tools_llm_complete",
    "sarvam_tools_vision_parse",
    "sarvam_tools_vision_extract",
    "sarvam_tools_vision_classify",
    "sarvam_tools_vision_split",
    "sarvam_tools_vision_job_status",
    "sarvam_tools_prism_decide",
    "sarvam_tools_document_translate",
    "sarvam_tools_document_translate_status",
    "sarvam_tools_dubbing_submit",
    "sarvam_tools_dubbing_status",
    "sarvam_tools_pronunciation_update",
    "sarvam_tools_dictate_clip",
    "sarvam_tools_dictate_job_submit",
    "sarvam_tools_dictate_job_status",
    "sarvam_tools_cloned_voice_create",
    "sarvam_tools_cloned_voice_speak",
    "sarvam_tools_cloned_voice_list",
    "sarvam_tools_cloned_voice_get",
    "sarvam_tools_cloned_voice_delete",
    "sarvam_tools_cloned_voice_watermark_detect",
    "sarvam_tools_list_models",
    "sarvam_tools_chat_v2_complete",
    "sarvam_tools_embed",
    "sarvam_tools_vision_capabilities",
    "sarvam_tools_dictate_job_delete",
    "sarvam_tools_responses_create",
    # Composite /sv-* workflows
    "sarvam_tools_voice",
    "sarvam_tools_dub",
    "sarvam_tools_localize",
    "sarvam_tools_recall",
    # Build-time helpers
    "sarvam_code_api_reference",
    "sarvam_code_languages",
    "sarvam_code_speakers",
    "sarvam_code_pricing",
    "sarvam_code_rate_limits",
    "sarvam_code_integration",
    "sarvam_code_snippet",
    "sarvam_code_recommend_model",
    "sarvam_code_validate_request",
}


async def test_all_expected_tools_register():
    from sarvam_mcp.server import build_server

    server = build_server()

    # FastMCP's tool registry: prefer the public API, fall back to internal.
    if hasattr(server, "list_tools"):
        tools = await server.list_tools()
        names = {t.name for t in tools}
    else:  # pragma: no cover — older FastMCP
        names = set(server._tool_manager._tools.keys())  # type: ignore[attr-defined]

    missing = EXPECTED_TOOLS - names
    assert not missing, f"Tools failed to register: {missing}"
