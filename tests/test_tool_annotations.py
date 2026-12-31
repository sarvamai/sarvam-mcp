"""Every tool carries a title and truthful safety hints (directories and clients rely on them)."""

from __future__ import annotations

from fastmcp import Client

from sarvam_mcp.server import build_server

DESTRUCTIVE = {
    "sarvam_tools_cloned_voice_delete",
    "sarvam_tools_dictate_job_delete",
    "sarvam_tools_localize",  # overwrites output_path
    "sarvam_tools_pronunciation_delete",
    "sarvam_tools_pronunciation_update",
    "sarvam_tools_set_api_key",  # replaces the saved key
    "sarvam_tools_upgrade",  # replaces the installed package
}
# Tools that save a file locally or create a job, voice or dictionary.
CREATES = {
    "sarvam_tools_cloned_voice_create",
    "sarvam_tools_cloned_voice_speak",
    "sarvam_tools_dictate_job_submit",
    "sarvam_tools_document_translate",
    "sarvam_tools_document_translate_status",
    "sarvam_tools_dub",
    "sarvam_tools_dubbing_submit",
    "sarvam_tools_embed",
    "sarvam_tools_pronunciation_create",
    "sarvam_tools_stt_batch_submit",
    "sarvam_tools_tts_speak",
    "sarvam_tools_tts_stream",
    "sarvam_tools_vision_classify",
    "sarvam_tools_vision_extract",
    "sarvam_tools_vision_parse",
    "sarvam_tools_vision_split",
    "sarvam_tools_voice",
}


async def test_every_tool_has_title_and_explicit_hints(monkeypatch):
    monkeypatch.setattr("sarvam_mcp.tools.update.check_pypi_version", _no_update_check)
    async with Client(build_server()) as client:
        tools = await client.list_tools()
    assert len({t.title for t in tools}) == len(tools) and all(t.title for t in tools)
    for tool in tools:
        hints = _hints(tool)
        assert {"readOnlyHint", "destructiveHint", "openWorldHint"} <= hints.keys(), tool.name
        assert not (hints["readOnlyHint"] and hints["destructiveHint"]), tool.name
    assert {t.name for t in tools if _hints(t)["destructiveHint"]} == DESTRUCTIVE
    assert {t.name for t in tools if not _hints(t)["readOnlyHint"]} == DESTRUCTIVE | CREATES


def _hints(tool) -> dict:
    """The hints as sent to clients (camelCase on every MCP SDK version)."""
    return tool.annotations.model_dump(by_alias=True, exclude_none=True)


async def _no_update_check(version: str):
    from sarvam_mcp.tools.update import UpdateInfo

    return UpdateInfo(current=version)
