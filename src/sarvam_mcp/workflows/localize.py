"""``sv_localize`` — translate string-table files into Indic languages.

Reads a source i18n file (JSON or simple `key=value` text), translates the
string values via Sarvam-Translate, and writes a localized variant beside
the source. Picks Sarvam-Translate v1 by default for the wider 22-language
coverage; use Mayura via the `model` arg if you need colloquial mode.
"""

from __future__ import annotations

import asyncio
import json
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Any, get_args

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp._annotations import DESTRUCTIVE
from sarvam_mcp.http.errors import SarvamAPIError
from sarvam_mcp.observability import measure_tool
from sarvam_mcp.tools._common import LanguageCode, ready_ctx
from sarvam_mcp.workflows._helpers import translate_text

# Cap protects against runaway translation cost on a misuse.
MAX_STRINGS = 500
_LOCALE_SUFFIXES = {
    suffix for code in get_args(LanguageCode) if code.endswith("-IN") for suffix in (code.lower(), code[:-3])
}


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="sarvam_tools_localize",
        title="Localize String File",
        annotations=DESTRUCTIVE,
        description=(
            "Runtime tool — calls Sarvam API now. For code-writing help, use sarvam_code_* tools.\n\n"
            "Translate a JSON or `key=value` string-table file into another "
            "language. Walks all string values (nested JSON supported), runs "
            "each through Sarvam-Translate, and writes a sibling file with "
            "the language code as suffix (e.g. `messages.en.json` → "
            "`messages.hi-IN.json`).\n\n"
            "For repos with many files, call this tool once per locale file. "
            "Skips non-string leaves (numbers, booleans, etc.) untouched.\n\n"
            "One /translate call per string, so a big file can hit your plan's rate limit "
            "(Pay-as-you-go: 60 req/min). Set `requests_per_minute` to pace the calls. If the API "
            "still fails partway, the strings translated so far are written anyway (the rest stay "
            "in the source language) and the result says where it stopped."
        ),
    )
    async def sv_localize(
        ctx: Context,
        source_path: str = Field(
            description="Absolute path to a JSON file or `key=value` text file.",
        ),
        target_language_code: LanguageCode = Field(
            description="Language to translate strings into.",
        ),
        source_language_code: LanguageCode = Field(
            default="en-IN",
            description="Language of the source strings.",
        ),
        output_path: str | None = Field(
            default=None,
            description=(
                "Destination for a new file. Defaults to a sibling with the target language suffix. "
                "The source file and symbolic links cannot be replaced."
            ),
        ),
        model: str = Field(
            default="sarvam-translate:v1",
            description="`sarvam-translate:v1` (22 langs) or `mayura:v1`.",
        ),
        max_strings: int = Field(
            default=MAX_STRINGS,
            ge=1,
            le=2000,
            description="Hard cap on values translated per call.",
        ),
        requests_per_minute: int | None = Field(
            default=None,
            ge=1,
            le=4000,
            description=(
                "Pace /translate calls to stay under your plan's limit (e.g. 60 on Pay-as-you-go). "
                "Omit to send as fast as responses come back."
            ),
        ),
        overwrite: bool = Field(
            default=False,
            description="Allow replacing an existing regular file only with an explicit output_path.",
        ),
    ) -> dict[str, Any]:
        sc = await ready_ctx(ctx)
        src = Path(source_path).expanduser()
        if not src.is_file():
            raise FileNotFoundError(f"Source file not found: {src}")

        out_path = (
            Path(output_path).expanduser() if output_path else _default_output_path(src, target_language_code)
        )
        if overwrite and not output_path:
            raise ValueError("overwrite=True requires an explicit output_path.")
        original = _check_destination(src, out_path, overwrite)
        if output_path and not out_path.parent.resolve().is_relative_to(src.resolve().parent):
            await ctx.warning(f"Writing outside the source directory: {out_path}")

        pace = _Pacer(requests_per_minute)
        failure: SarvamAPIError | None = None

        with measure_tool() as metrics:
            if src.suffix.lower() == ".json":
                data = json.loads(src.read_text())
                strings: list[tuple[list[str | int], str]] = []
                _collect_strings(data, [], strings)
                if len(strings) > max_strings:
                    raise ValueError(
                        f"File has {len(strings)} strings; max_strings={max_strings}. "
                        "Raise the cap or split the file."
                    )

                await ctx.info(f"Translating {len(strings)} strings…")
                count = 0
                for i, (path_parts, value) in enumerate(strings):
                    await pace.wait()
                    try:
                        translated = await translate_text(
                            sc,
                            value,
                            source_language_code=source_language_code,
                            target_language_code=target_language_code,
                            model=model,
                            metrics=metrics,
                        )
                    except SarvamAPIError as exc:
                        failure = exc
                        break
                    count = i + 1
                    if not path_parts:
                        data = translated  # top-level JSON string (#125)
                    else:
                        _set_path(data, path_parts, translated)
                    if (i + 1) % 25 == 0:
                        await ctx.report_progress(i + 1, len(strings))

                output = json.dumps(data, indent=2, ensure_ascii=False)
                total = len(strings)
            else:
                # Treat as `key=value` lines, preserving comments + blank lines.
                lines = src.read_text().splitlines()
                count = 0
                total = 0
                out_lines: list[str] = []
                for raw in lines:
                    if failure is not None:
                        out_lines.append(raw)  # keep the rest untranslated
                        continue
                    if "=" not in raw or raw.lstrip().startswith("#"):
                        out_lines.append(raw)
                        continue
                    key, _, value = raw.partition("=")
                    value = value.strip()
                    if not value:
                        out_lines.append(raw)
                        continue
                    if count >= max_strings:
                        out_lines.append(raw)
                        continue
                    total += 1
                    await pace.wait()
                    try:
                        translated = await translate_text(
                            sc,
                            value,
                            source_language_code=source_language_code,
                            target_language_code=target_language_code,
                            model=model,
                            metrics=metrics,
                        )
                    except SarvamAPIError as exc:
                        failure = exc
                        out_lines.append(raw)
                        continue
                    out_lines.append(f"{key}= {translated}")
                    count += 1
                output = "\n".join(out_lines) + "\n"

            _write_output(out_path, output, original)

        partial: dict[str, Any] = {}
        if failure is not None:
            partial = {
                "complete": False,
                "strings_remaining": total - count,
                "error": str(failure),
                "next_steps": (
                    "The output file holds the strings translated so far; the rest are still in the "
                    "source language. Once the limit refills, run again on the source file with "
                    "requests_per_minute set (e.g. 60 on Pay-as-you-go). Choose a new output_path "
                    "or explicitly set output_path and overwrite=True to replace the partial file."
                ),
            }
        return {
            "source_path": str(src),
            "output_path": str(out_path),
            "strings_translated": count,
            **partial,
            "source_language": source_language_code,
            "target_language": target_language_code,
            "model": model,
            "observability": metrics.to_response_block(),
        }


# ----- helpers -------------------------------------------------------------


class _Pacer:
    """Space calls evenly to stay under a requests-per-minute limit."""

    def __init__(self, per_minute: int | None) -> None:
        self.interval = 60.0 / per_minute if per_minute else 0.0
        self.last = 0.0

    async def wait(self) -> None:
        if not self.interval:
            return
        delay = self.last + self.interval - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        self.last = time.monotonic()


def _check_destination(src: Path, dst: Path, overwrite: bool) -> os.stat_result | None:
    try:
        original = dst.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(original.st_mode):
        raise ValueError("Cannot replace a symbolic link. Choose another output_path.")
    if not stat.S_ISREG(original.st_mode):
        raise ValueError("Choose a regular file for output_path.")
    if os.path.samestat(original, src.stat()):
        raise ValueError("Output already exists and is the source file. Choose another output_path.")
    if not overwrite:
        raise FileExistsError(
            f"Output already exists: {dst}. Choose another output_path or set an explicit "
            "output_path and overwrite=True."
        )
    return original


def _write_output(dst: Path, output: str, original: os.stat_result | None) -> None:
    if original is None:
        # Do not clobber a file created while the translation calls were running.
        with dst.open("x") as f:
            f.write(output)
        return

    # Replace the directory entry without ever opening the old destination for writing.
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=dst.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            temp.write(output)
        current = dst.lstat()
        if not os.path.samestat(original, current) or current.st_mtime_ns != original.st_mtime_ns:
            raise FileExistsError(f"Output changed during translation: {dst}")
        temp_path.replace(dst)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _default_output_path(src: Path, target: str) -> Path:
    """Replace a known locale suffix, or append the target to the full stem."""
    prefix, _, last = src.stem.rpartition(".")
    stem = prefix if prefix and last.lower() in _LOCALE_SUFFIXES else src.stem
    return src.with_name(f"{stem}.{target}{src.suffix}")


def _collect_strings(node: Any, path: list[str | int], out: list[tuple[list[str | int], str]]) -> None:
    """Walk a JSON tree and gather (path, string-value) pairs."""
    if isinstance(node, dict):
        for k, v in node.items():
            _collect_strings(v, [*path, k], out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _collect_strings(v, [*path, i], out)
    elif isinstance(node, str) and node.strip():
        out.append((path, node))


def _set_path(root: Any, path: list[str | int], value: str) -> None:
    if not path:  # root document is itself a string (#125)
        raise ValueError("_set_path called with an empty path; handle root strings in the caller")
    cursor = root
    for key in path[:-1]:
        cursor = cursor[key]
    cursor[path[-1]] = value
