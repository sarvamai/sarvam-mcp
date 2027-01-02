"""Download the public Sarvam API specs that this server is checked against.

    python scripts/update_upstream_specs.py              # refresh the vendored copies in upstream/
    python scripts/update_upstream_specs.py --out DIR    # write them elsewhere (used by CI)

Needs no API key and no packages outside the standard library. Files are re-indented so
that a refresh is readable as a diff; ``SOURCES.json`` records where and when each came from.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

# Published at https://docs.sarvam.ai/llms.txt ("OpenAPI Specification", "AsyncAPI Specification").
# file name -> (url, version key, section that must not be empty)
SPECS = {
    "openapi.json": ("https://docs.sarvam.ai/openapi/apis.json", "openapi", "paths"),
    "asyncapi.json": ("https://docs.sarvam.ai/asyncapi.json", "asyncapi", "channels"),
}
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "upstream"


def parse_spec(raw: bytes, url: str, version_key: str, section: str) -> dict:
    """The docs site answers some wrong URLs with 200 and an HTML page, so check the content."""
    try:
        spec = json.loads(raw)
    except ValueError as exc:
        raise SystemExit(
            f"{url} did not return JSON. Has the spec moved? See docs.sarvam.ai/llms.txt"
        ) from exc
    if not isinstance(spec, dict) or version_key not in spec or not spec.get(section):
        raise SystemExit(f"{url} is not a usable spec: '{version_key}' or '{section}' is missing or empty")
    return spec


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "sarvam-mcp-spec-sync"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the public Sarvam API specs.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="target folder (default: upstream/)")
    out: Path = parser.parse_args().out

    files: dict[str, bytes] = {}
    sources: dict[str, dict[str, str]] = {}
    for name, (url, version_key, section) in SPECS.items():
        spec = parse_spec(fetch(url), url, version_key, section)
        files[name] = (json.dumps(spec, indent=2, ensure_ascii=False) + "\n").encode()
        sources[name] = {
            "url": url,
            "fetched_at": datetime.now(UTC).strftime("%Y-%m-%d"),
            "sha256": hashlib.sha256(files[name]).hexdigest(),
        }
    files["SOURCES.json"] = (json.dumps(sources, indent=2) + "\n").encode()

    # Written only after every download succeeded, so a failure cannot leave a mixed set.
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (out / name).write_bytes(content)
        print(f"wrote {out / name} ({len(content):,} bytes)")


if __name__ == "__main__":
    main()
