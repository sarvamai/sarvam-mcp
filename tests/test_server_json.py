"""server.json is what the MCP Registry publishes; keep it in step with the package."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_NAME = "io.github.sarvamai/sarvam-mcp"


def _server_json() -> dict:
    return json.loads((ROOT / "server.json").read_text(encoding="utf-8"))


def test_server_json_uses_current_registry_fields():
    server = _server_json()
    assert server["$schema"].endswith("/2025-12-11/server.schema.json")
    assert server["name"] == SERVER_NAME
    assert "status" not in server
    assert len(server["description"]) <= 100
    (package,) = server["packages"]
    assert package["registryType"] == "pypi"
    assert package["identifier"] == "sarvam-mcp"
    for var in package["environmentVariables"]:
        assert not any("_" in key for key in var), f"snake_case key in {var}"


def test_readme_carries_registry_ownership_marker():
    # The registry checks the PyPI description (this README) for this marker.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"<!-- mcp-name: {SERVER_NAME} -->" in readme
