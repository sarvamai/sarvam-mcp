"""Output naming and overwrite behavior through the MCP tool."""

import os
from unittest.mock import AsyncMock

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from sarvam_mcp.workflows import localize


@pytest.fixture
async def localize_tool(monkeypatch):
    translate = AsyncMock(return_value="Namaste")
    monkeypatch.setattr(localize, "ready_ctx", AsyncMock())
    monkeypatch.setattr(localize, "translate_text", translate)
    server = FastMCP("test-localize-output")
    localize.register(server)
    async with Client(server) as client:
        yield client, translate


@pytest.mark.parametrize(
    ("source_name", "output_name"),
    [
        ("checkout.buttons.json", "checkout.buttons.hi-IN.json"),
        ("checkout.errors.json", "checkout.errors.hi-IN.json"),
        ("messages.en.json", "messages.hi-IN.json"),
        ("messages.en-IN.json", "messages.hi-IN.json"),
    ],
)
async def test_default_output_keeps_non_language_suffixes(tmp_path, localize_tool, source_name, output_name):
    client, _ = localize_tool
    src = tmp_path / source_name
    src.write_text('{"hello": "Hello"}')

    result = await client.call_tool(
        "sarvam_tools_localize", {"source_path": str(src), "target_language_code": "hi-IN"}
    )

    assert result.data["output_path"] == str(tmp_path / output_name)
    assert (tmp_path / output_name).is_file()


@pytest.mark.parametrize("source_name", ["messages.hi-IN.json", "messages.en-IN.json"])
async def test_existing_default_output_is_rejected_before_translation(tmp_path, localize_tool, source_name):
    client, translate = localize_tool
    src = tmp_path / source_name
    dst = tmp_path / "messages.hi-IN.json"
    original = '{"hello": "Keep me"}'
    src.write_text(original)
    dst.write_text(original)

    with pytest.raises(ToolError, match="already exists.*output_path"):
        await client.call_tool(
            "sarvam_tools_localize", {"source_path": str(src), "target_language_code": "hi-IN"}
        )

    assert src.read_text() == original
    assert dst.read_text() == original
    translate.assert_not_awaited()


@pytest.mark.parametrize("explicit", [False, True])
async def test_output_created_during_translation_is_preserved(tmp_path, localize_tool, explicit):
    client, translate = localize_tool
    src = tmp_path / "messages.en.txt"
    dst = tmp_path / "messages.hi-IN.txt"
    src.write_text("hello=Hello\n")

    async def translate_and_create_output(*args, **kwargs):
        dst.write_text("other writer's content")
        return "Namaste"

    translate.side_effect = translate_and_create_output

    params = {"source_path": str(src), "target_language_code": "hi-IN"}
    if explicit:
        params["output_path"] = str(dst)
    with pytest.raises(ToolError, match="File exists"):
        await client.call_tool("sarvam_tools_localize", params)

    assert dst.read_text() == "other writer's content"


async def test_explicit_output_can_replace_an_existing_text_file(tmp_path, localize_tool):
    client, _ = localize_tool
    src = tmp_path / "messages.en.txt"
    dst = tmp_path / "chosen.txt"
    src.write_text("hello=Hello\n")
    dst.write_text("old content")

    await client.call_tool(
        "sarvam_tools_localize",
        {
            "source_path": str(src),
            "target_language_code": "hi-IN",
            "output_path": str(dst),
            "overwrite": True,
        },
    )

    assert src.read_text() == "hello=Hello\n"
    assert dst.read_text() == "hello= Namaste\n"


@pytest.mark.parametrize("target", ["existing", "source", "hardlink", "symlink", "dangling"])
async def test_unsafe_explicit_output_fails_before_translation(tmp_path, localize_tool, target):
    client, translate = localize_tool
    src = tmp_path / "messages.json"
    src.write_text('{"hello": "Hello"}')
    dst = tmp_path / "chosen.json"
    other = tmp_path / "other.json"
    if target == "source":
        dst = src
    elif target == "hardlink":
        dst.hardlink_to(src)
    elif target == "existing":
        dst.write_text("keep")
    else:
        if target == "symlink":
            other.write_text("keep")
        try:
            dst.symlink_to(other)
        except OSError as exc:
            pytest.skip(f"Cannot create symlinks here: {exc}")

    params = {"source_path": str(src), "target_language_code": "hi-IN", "output_path": str(dst)}
    if target != "existing":
        params["overwrite"] = True
    with pytest.raises(ToolError, match="overwrite=True|source file|symbolic link"):
        await client.call_tool("sarvam_tools_localize", params)

    translate.assert_not_awaited()
    assert src.read_text() == '{"hello": "Hello"}'
    if target == "existing":
        assert dst.read_text() == "keep"
    elif target == "symlink":
        assert dst.is_symlink() and other.read_text() == "keep"
    elif target == "dangling":
        assert dst.is_symlink() and not other.exists()


async def test_overwrite_requires_an_explicit_destination(tmp_path, localize_tool):
    client, translate = localize_tool
    src = tmp_path / "messages.json"
    src.write_text('{"hello": "Hello"}')
    with pytest.raises(ToolError, match="requires an explicit output_path"):
        await client.call_tool(
            "sarvam_tools_localize",
            {"source_path": str(src), "target_language_code": "hi-IN", "overwrite": True},
        )
    translate.assert_not_awaited()


@pytest.mark.parametrize("change", ["replace", "edit"])
async def test_changed_destination_is_preserved_during_translation(tmp_path, localize_tool, change):
    client, translate = localize_tool
    src = tmp_path / "messages.json"
    src.write_text('{"hello": "Hello"}')
    dst = tmp_path / "chosen.json"
    dst.write_text("old content")

    async def replace_output(*args, **kwargs):
        if change == "replace":
            replacement = tmp_path / "replacement"
            replacement.write_text("other writer")
            replacement.replace(dst)
        else:
            dst.write_text("other writer")
            os.utime(dst, (1, 1))
        return "Namaste"

    translate.side_effect = replace_output
    with pytest.raises(ToolError, match="changed during translation"):
        await client.call_tool(
            "sarvam_tools_localize",
            {
                "source_path": str(src),
                "target_language_code": "hi-IN",
                "output_path": str(dst),
                "overwrite": True,
            },
        )
    assert dst.read_text() == "other writer"
    assert set(tmp_path.iterdir()) == {src, dst}


async def test_new_output_outside_source_directory_warns(tmp_path, localize_tool, monkeypatch):
    client, _ = localize_tool
    warning = AsyncMock()
    monkeypatch.setattr(localize.Context, "warning", warning)
    src = tmp_path / "source" / "messages.json"
    src.parent.mkdir()
    src.write_text('{"hello": "Hello"}')
    dst = tmp_path / "chosen.json"
    await client.call_tool(
        "sarvam_tools_localize",
        {"source_path": str(src), "target_language_code": "hi-IN", "output_path": str(dst)},
    )
    warning.assert_awaited_once_with(f"Writing outside the source directory: {dst}")
    assert "Namaste" in dst.read_text()
