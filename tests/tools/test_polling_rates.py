"""Polling intervals must stay inside the documented per-minute buckets.

The STT batch poller previously ran at 2s (30 req/min) against a 20/min
PAYG bucket — it throttled itself. Guard the constants against the
RATE_LIMITS table so a future tweak can't silently re-break this.
"""

from __future__ import annotations

from sarvam_mcp.code._data import RATE_LIMITS
from sarvam_mcp.tools import stt, vision


def test_stt_batch_polling_within_payg_bucket():
    payg_per_min = RATE_LIMITS["stt_batch"]["payg"]
    polls_per_min = 60 / stt.POLL_INTERVAL_SECONDS
    assert polls_per_min <= payg_per_min
    # Actual elapsed window (first poll immediate, 59 sleeps) stays ≥180s —
    # the same (attempts-1)*interval math the timeout message reports.
    assert (stt.MAX_POLL_ATTEMPTS - 1) * stt.POLL_INTERVAL_SECONDS >= 180


def test_vision_polling_within_extract_bucket():
    payg_per_min = RATE_LIMITS["doc_ai_extract"]["payg"]
    assert payg_per_min >= 60 / vision.POLL_INTERVAL_SECONDS
