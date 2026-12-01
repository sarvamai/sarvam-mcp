"""Process-wide run mode, fixed once at startup.

``remote`` is True when serving Streamable HTTP. It is configuration, not
caller state: it never changes after ``set_remote`` runs in ``main()``.
"""

from __future__ import annotations

_remote = False


def set_remote(value: bool) -> None:
    global _remote
    _remote = bool(value)


def is_remote() -> bool:
    """True when the server is hosted (HTTP) and must not touch its own disk for callers."""
    return _remote


# Tools that only take a server-local path (or write one). Hidden in remote mode
# until they grow base64/URL inputs.
LOCAL_ONLY_TOOLS = frozenset(
    {
        "sarvam_tools_set_api_key",
        "sarvam_tools_upgrade",  # would pip-install on the host
        "sarvam_tools_document_translate",
        "sarvam_tools_dubbing_submit",
        "sarvam_tools_stt_realtime",
        "sarvam_tools_recall",
        "sarvam_tools_localize",
    }
)
