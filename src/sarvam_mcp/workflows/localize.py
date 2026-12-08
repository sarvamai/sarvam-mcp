"""``sv_localize`` — translate string-table files into Indic languages.

Reads a source i18n file (JSON or simple `key=value` text), translates the
string values via Sarvam-Translate, and writes a localized variant beside
the source. Picks Sarvam-Translate v1 by default for the wider 22-language
coverage; use Mayura via the `model` arg if you need colloquial mode.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from fastmcp import Context, FastMCP
from pydantic import Field

from sarvam_mcp.hosted.settings import is_hosted
from sarvam_mcp.http.errors import SarvamAPIError
from sarvam_mcp.observability import measure_tool
from sarvam_mcp.tools._common import (
    LanguageCode,
    ready_ctx,
    resolve_input_path,
    store_output_file,
)
from sarvam_mcp.workflows._helpers import translate_text

# Cap protects against runaway translation cost on a misuse.
MAX_STRINGS = 500


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="sarvam_tools_localize",
        description=(
            "Runtime tool — calls Sarvam API now. For code-writing help, use sarvam_code_* tools.\n\n"
            "Translate a JSON or `key=value` string-table file into another "
            "language. Walks all string values (nested JSON supported), runs "
            "each through Sarvam-Translate, and writes a sibling file with "
            "the language code as suffix (e.g. `messages.en.json` → "
            "`messages.hi.json`).\n\n"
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
                "Where to write the localized file. Defaults to the source path "
                "with the target language code injected before the extension."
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
        concurrency: int = Field(
            default=4, ge=1, le=16,
            description=(
                "Parallel /translate calls when requests_per_minute is not set. 429s are retried "
                "with backoff; lower this (or set requests_per_minute) on low-limit plans."
            ),
        ),
        requests_per_minute: int | None = Field(
            default=None, ge=1, le=4000,
            description=(
                "Pace /translate calls to stay under your plan's limit (e.g. 60 on Pay-as-you-go). "
                "Omit to send as fast as responses come back."
            ),
        ),
    ) -> dict[str, Any]:
        sc = await ready_ctx(ctx)
        hosted = is_hosted()
        if hosted and output_path:
            raise ValueError(
                "output_path is not supported on the hosted server — the localized file is "
                "returned as a download_url instead. Omit output_path."
            )
        src = await resolve_input_path(source_path)
        if not src.is_file():
            raise FileNotFoundError(f"Source file not found: {src}")

        if hosted:
            # Write next to a private temp name, then hand back a download link.
            out_name = _default_output_path(Path(src.name), target_language_code).name
            out_path = src.with_name(f".out-{out_name}")
        else:
            out_path = (
                Path(output_path).expanduser()
                if output_path
                else _default_output_path(src, target_language_code)
            )

        pace = _Pacer(requests_per_minute)
        failure: SarvamAPIError | None = None
        # Pacing implies one call at a time; otherwise run a few in parallel —
        # sequential calls made a 500-string file take ~6 minutes.
        workers = 1 if requests_per_minute else concurrency

        async def translate_many(values: list[str]) -> tuple[list[str | None], SarvamAPIError | None]:
            results: list[str | None] = [None] * len(values)
            stop: list[SarvamAPIError] = []
            done = 0
            queue: asyncio.Queue[int] = asyncio.Queue()
            for i in range(len(values)):
                queue.put_nowait(i)

            async def worker() -> None:
                nonlocal done
                while not stop:
                    try:
                        i = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    await pace.wait()
                    try:
                        results[i] = await translate_text(
                            sc,
                            values[i],
                            source_language_code=source_language_code,
                            target_language_code=target_language_code,
                            model=model,
                            metrics=metrics,
                        )
                    except SarvamAPIError as exc:
                        stop.append(exc)  # stop handing out work; keep what's done
                        return
                    done += 1
                    if done % 25 == 0:
                        await ctx.report_progress(done, len(values))

            await asyncio.gather(*(worker() for _ in range(max(1, min(workers, len(values) or 1)))))
            return results, (stop[0] if stop else None)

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
                results, failure = await translate_many([v for _, v in strings])
                count = 0
                for (path_parts, _), translated in zip(strings, results, strict=True):
                    if translated is None:
                        continue  # left in the source language (partial failure)
                    count += 1
                    if not path_parts:
                        data = translated  # top-level JSON string (#125)
                    else:
                        _set_path(data, path_parts, translated)

                out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
                total = len(strings)
            else:
                # Treat as `key=value` lines, preserving comments + blank lines.
                lines = src.read_text().splitlines()
                # (line index, key, value) for every translatable `key=value` line.
                todo: list[tuple[int, str, str]] = []
                for idx, raw in enumerate(lines):
                    if "=" not in raw or raw.lstrip().startswith("#"):
                        continue
                    key, _, value = raw.partition("=")
                    if value.strip() and len(todo) < max_strings:
                        todo.append((idx, key, value.strip()))
                total = len(todo)
                results, failure = await translate_many([v for _, _, v in todo])
                out_lines = list(lines)
                count = 0
                for (idx, key, _), translated in zip(todo, results, strict=True):
                    if translated is not None:
                        out_lines[idx] = f"{key}= {translated}"
                        count += 1
                out_path.write_text("\n".join(out_lines) + "\n")

        partial: dict[str, Any] = {}
        if failure is not None:
            partial = {
                "complete": False,
                "strings_remaining": total - count,
                "error": str(failure),
                "next_steps": (
                    "The output file holds the strings translated so far; the rest are still in the "
                    "source language. Once the limit refills, run again on the source file with "
                    "requests_per_minute set (e.g. 60 on Pay-as-you-go)."
                ),
            }
        location: dict[str, Any] = {"output_path": str(out_path)}
        if hosted:
            location = await store_output_file(
                sc,
                out_path.read_bytes(),
                filename=out_name,
                mime_type="application/json" if src.suffix.lower() == ".json" else "text/plain",
            )
            out_path.unlink(missing_ok=True)
        return {
            "source_path": source_path if hosted else str(src),
            **location,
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


def _default_output_path(src: Path, target: str) -> Path:
    """`messages.en.json` + 'hi-IN' → `messages.hi-IN.json`. Fall back to .out."""
    stem = src.stem
    parts = stem.split(".")
    if len(parts) >= 2:
        parts[-1] = target
        new_stem = ".".join(parts)
    else:
        new_stem = f"{stem}.{target}"
    return src.with_name(f"{new_stem}{src.suffix}")


def _collect_strings(
    node: Any, path: list[str | int], out: list[tuple[list[str | int], str]]
) -> None:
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
