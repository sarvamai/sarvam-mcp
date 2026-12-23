"""MCP tool annotations shared by every tool.

Clients use these hints to decide when to ask the user before a call, and directories such as
Claude's require them. All four hints are explicit because the MCP defaults are pessimistic
(``destructiveHint`` and ``openWorldHint`` default to true).
"""

from __future__ import annotations

from mcp.types import ToolAnnotations

# Returns a result and changes nothing: no local file, no saved resource, no job.
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
# Same, answered from tables shipped with the package (no network call).
LOCAL_READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
# Adds something new (an output file, a job, a voice) and never replaces what exists.
ADDITIVE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
)
# May delete or overwrite something the user already has.
DESTRUCTIVE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True
)
