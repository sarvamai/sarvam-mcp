# Contributing

Thanks for wanting to contribute! This guide gets you from zero to a running dev environment and merged PR.

## Prerequisites

- Python 3.11+
- uv (recommended) or pip
- A Sarvam API key from `indus.sarvam.ai/key-management`

## Setup

```bash
git clone https://github.com/sarvamai/sarvam-mcp.git
cd sarvam-mcp
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

Store your API key so tests that hit the live API can authenticate:

```bash
mkdir -p ~/.sarvam
echo "api_key = sk_..." > ~/.sarvam/credentials
```

## Running tests

```bash
pytest -q
```

All tests must pass before opening a PR.

## When the upstream spec check fails

`tests/test_upstream_specs.py` compares our enums with the Sarvam specs in `upstream/`. The daily `upstream-diff.yml` workflow does the same with the specs published today, and looks for breaking changes with oasdiff.

If the workflow failed, first refresh the specs and read the diff. Never edit the specs by hand:

```bash
python scripts/update_upstream_specs.py
git diff upstream/
```

Then, depending on the message:

- **Breaking change (oasdiff):** adapt the tool, and commit the refreshed specs in the same PR.
- **Value only in the spec, or only in our code:** update the `Literal` in `tools/` together with `code/_data.py` and `code/_snippets.py`. If the difference has to stay for now, add it to `differences` in `upstream/known-drift.json` with a reason. If the enum is compared with several schemas and only one differs, add the optional `schema` key with that schema's name to limit the entry to it.
- **Known difference no longer exists:** delete it from `upstream/known-drift.json`. If it still exists in another schema of the same enum, limit the entry to that one with `schema` instead.
- **Schema renamed or removed:** find its new name in the spec and update the mapping in `tests/test_upstream_specs.py`.
- **New `Literal` is not checked:** add it to that mapping, or to `not_in_spec` in `upstream/known-drift.json` with a reason.

To check against specs in another folder, without touching `upstream/`:

```bash
python scripts/update_upstream_specs.py --out /tmp/current-specs
SARVAM_SPEC_DIR=/tmp/current-specs pytest -q tests/test_upstream_specs.py
```

## Code style

We use Ruff for linting and formatting:

```bash
ruff check .
ruff format .
```

Key settings (from `pyproject.toml`):

- Line length: 110
- Target: Python 3.11
- Selected rules: E, F, I, B, UP, N, SIM

## Project structure

```
src/sarvam_mcp/
├── server.py          # FastMCP entry point
├── config.py          # Env vars + credentials
├── _registry.py       # ServerContext dataclass
├── auth/              # API key management
├── http/              # SarvamClient (httpx wrapper)
├── audio/             # AudioSink strategy
├── observability.py   # Latency + cost tracking
├── tools/             # Atomic tools (one API call each)
├── workflows/         # Composite tools (chained calls)
└── code/              # Builder tools (docs, snippets)
```

## Adding a new tool

1. Create a module in `src/sarvam_mcp/tools/` (or `workflows/` for composite tools).
2. Export a `register(mcp: FastMCP)` function.
3. Start the tool body with `sc = await ready_ctx(ctx)`.
4. Include an `observability` dict in the response.
5. Add tests in `tests/`.

## Running the server locally

Before opening a PR, run the MCP server locally to verify your changes work end-to-end:

```bash
mcp dev src/sarvam_mcp/server.py
```

This starts the server with the MCP Inspector so you can invoke tools interactively.

## Commit conventions

- Keep commits focused — one logical change per commit.
- Use short, lowercase commit messages describing the change.

## Opening a PR

1. Fork the repo and create a feature branch from `main`.
2. Make your changes and ensure `pytest -q` passes.
3. Run `ruff check . && ruff format --check .` to verify style.
4. Run the server locally with `mcp dev` and verify your changes work.
5. Push and open a PR against `main`.

## Releasing

Publishing a GitHub Release publishes the package to PyPI. Maintainers:

1. Bump the version in `pyproject.toml` (and in `server.json`) and merge it to `main`.
2. Publish a GitHub Release from `main` whose tag is that version with a `v`, for example `v0.4.0`.

The workflow stops before publishing if the tag doesn't match the version, the commit isn't on `main`, or a test fails. Prereleases aren't published.

## Questions?

Open an issue or reach out at `support@sarvam.ai`.
