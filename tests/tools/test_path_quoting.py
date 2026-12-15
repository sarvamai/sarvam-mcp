"""Caller-controlled IDs must be percent-encoded as single path segments.

Without quoting, a job_id like ``../../admin?x=1`` interpolated into an
authenticated API URL could traverse to a different endpoint, inject a
query/fragment, or split the path.
"""

from __future__ import annotations

import pytest

from sarvam_mcp.tools import dictate, models, pronunciation, vision
from sarvam_mcp.tools._common import quote_path_segment
from tests.tools.conftest import call_tool

EVIL = "../../admin?delete=1#frag"
EVIL_ENCODED = "..%2F..%2Fadmin%3Fdelete%3D1%23frag"


def test_quote_path_segment_encodes_separators_but_passes_normal_ids():
    assert quote_path_segment(EVIL) == EVIL_ENCODED
    assert quote_path_segment("job_123-ABC") == "job_123-ABC"
    assert quote_path_segment("a b") == "a%20b"
    assert quote_path_segment("a..b") == "a..b"  # embedded dots are fine


@pytest.mark.parametrize("segment", [".", "..", ""])
def test_quote_path_segment_rejects_dot_and_empty_segments(segment):
    # quote() never encodes dots and httpx normalizes dot-segments away
    # (/v2/models/.. -> /v2), so exact dot segments must be rejected.
    with pytest.raises(ValueError, match="Invalid ID"):
        quote_path_segment(segment)


async def test_dot_segment_job_id_rejected_before_any_request(make_server, httpx_mock):
    from fastmcp.exceptions import ToolError

    with pytest.raises(ToolError, match="Invalid ID"):
        await call_tool(make_server(dictate), "sarvam_tools_dictate_job_status", job_id="..")
    assert httpx_mock.get_requests() == []


async def test_dictate_job_status_quotes_job_id(make_server, httpx_mock):
    httpx_mock.add_response(
        url=f"https://api.sarvam.ai/v2/dictate/jobs/{EVIL_ENCODED}",
        json={"job_id": "x", "job_state": "Completed"},
    )
    out = await call_tool(
        make_server(dictate), "sarvam_tools_dictate_job_status", job_id=EVIL
    )
    assert out["job_state"] == "Completed"
    raw = str(httpx_mock.get_request().url)
    assert EVIL_ENCODED in raw
    assert "../admin" not in raw


async def test_vision_job_status_quotes_job_id(make_server, httpx_mock):
    httpx_mock.add_response(
        url=f"https://api.sarvam.ai/doc-ai/v1/job/{EVIL_ENCODED}/status",
        json={"status": "completed"},
    )
    out = await call_tool(
        make_server(vision), "sarvam_tools_vision_job_status", job_id=EVIL
    )
    assert out["status"] == "completed"
    assert EVIL_ENCODED in str(httpx_mock.get_request().url)


async def test_models_get_quotes_model_id(make_server, httpx_mock):
    httpx_mock.add_response(
        url=f"https://api.sarvam.ai/v2/models/{EVIL_ENCODED}",
        json={"id": "x"},
    )
    out = await call_tool(
        make_server(models), "sarvam_tools_list_models", model_id=EVIL
    )
    assert out["model"] == {"id": "x"}
    assert EVIL_ENCODED in str(httpx_mock.get_request().url)


async def test_pronunciation_get_quotes_dictionary_id(make_server, httpx_mock):
    httpx_mock.add_response(
        url=f"https://api.sarvam.ai/text-to-speech/pronunciation-dictionary/{EVIL_ENCODED}",
        json={"dictionary_id": "x"},
    )
    await call_tool(
        make_server(pronunciation),
        "sarvam_tools_pronunciation_get",
        dictionary_id=EVIL,
    )
    assert EVIL_ENCODED in str(httpx_mock.get_request().url)
