"""Regression tests for the Recall workflow."""

import json

from sarvam_mcp.workflows import recall
from tests.tools.conftest import call_tool


async def test_overlapping_paths_count_once_toward_max_files(make_server, httpx_mock, tmp_path):
    first = tmp_path / "a.txt"
    first.write_text("First source", encoding="utf-8")
    first_alias = tmp_path / ".." / tmp_path.name / first.name
    second = tmp_path / "b.txt"
    second.write_text("Second source", encoding="utf-8")
    httpx_mock.add_response(
        url="https://api.sarvam.ai/v1/chat/completions",
        json={"choices": [{"message": {"content": "Both sources."}}]},
    )

    result = await call_tool(
        make_server(recall),
        "sarvam_tools_recall",
        question="What is in these files?",
        paths=[str(first), str(first), str(first_alias), str(tmp_path)],
        max_files=2,
    )

    assert result["files_indexed"] == 2
    assert [source["path"] for source in result["sources"]] == [str(first), str(second)]
    request = httpx_mock.get_request()
    prompt = json.loads(request.content)["messages"][1]["content"]
    assert prompt.count("First source") == 1
    assert prompt.count("Second source") == 1
