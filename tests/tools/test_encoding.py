"""Encoding regression tests: every text file is read and written as UTF-8.

On Windows Python defaults to the ANSI code page (cp1252 in most locales), so a
call such as ``Path.write_text(hindi_text)`` raises ``UnicodeEncodeError`` and
``Path.read_text()`` raises ``UnicodeDecodeError`` on any non-ASCII file. These
tests pin the explicit ``encoding="utf-8"`` that makes the behaviour
platform-independent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sarvam_mcp import config
from sarvam_mcp.workflows import localize
from tests.tools.conftest import call_tool

HINDI = "नमस्ते"


@pytest.fixture
def write_spy(monkeypatch):
    """Records the encoding used for every Path.write_text call."""
    seen: list[str | None] = []
    original = Path.write_text

    def spy(self, data, *args, **kwargs):
        seen.append(kwargs.get("encoding"))
        return original(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", spy)
    return seen


@pytest.fixture
def read_spy(monkeypatch):
    """Records the encoding used for every Path.read_text call."""
    seen: list[str | None] = []
    original = Path.read_text

    def spy(self, *args, **kwargs):
        seen.append(kwargs.get("encoding"))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    return seen


async def test_localize_writes_output_as_utf8(
    make_server, httpx_mock, tmp_path, write_spy, read_spy
):
    """The localized file must be written as UTF-8, or Windows users get a
    UnicodeEncodeError instead of a translation."""
    src = tmp_path / "strings.en.properties"
    src.write_text("greeting=Hello\n", encoding="utf-8")
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate",
        json={"translated_text": HINDI, "source_language_code": "en-IN"},
    )

    out = await call_tool(
        make_server(localize),
        "sarvam_tools_localize",
        source_path=str(src),
        target_language_code="hi-IN",
    )

    assert all(e == "utf-8" for e in write_spy), write_spy
    assert all(e == "utf-8" for e in read_spy), read_spy
    assert HINDI in Path(out["output_path"]).read_text(encoding="utf-8")


async def test_localize_json_roundtrip_keeps_indic_text(
    make_server, httpx_mock, tmp_path, write_spy
):
    src = tmp_path / "m.en-IN.json"
    src.write_text(json.dumps({"a": "Hello"}, ensure_ascii=False), encoding="utf-8")
    httpx_mock.add_response(
        url="https://api.sarvam.ai/translate",
        json={"translated_text": HINDI, "source_language_code": "en-IN"},
    )

    out = await call_tool(
        make_server(localize),
        "sarvam_tools_localize",
        source_path=str(src),
        target_language_code="hi-IN",
    )

    assert all(e == "utf-8" for e in write_spy), write_spy
    written = json.loads(Path(out["output_path"]).read_text(encoding="utf-8"))
    assert written == {"a": HINDI}


def test_credentials_file_is_read_as_utf8(tmp_path, monkeypatch, read_spy):
    """A credentials file with a non-ASCII value must not crash on Windows."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    creds = tmp_path / ".sarvam" / "credentials"
    creds.parent.mkdir(parents=True, exist_ok=True)
    creds.write_text('api_key = "sk_test"\nnote = "नमस्ते"\n', encoding="utf-8")

    parsed = config._read_credentials_file()

    assert parsed["api_key"] == "sk_test"
    assert parsed["note"] == HINDI
    assert all(e == "utf-8" for e in read_spy), read_spy
