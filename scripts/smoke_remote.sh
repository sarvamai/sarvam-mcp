#!/usr/bin/env bash
# Smoke-test the hosted transport: start `sarvam-mcp --transport http`, list tools,
# make one cheap live call. Reads SARVAM_API_KEY from the environment; never prints it.
set -euo pipefail
: "${SARVAM_API_KEY:?set SARVAM_API_KEY in the environment}"
PORT="${PORT:-18931}"
BIN="${BIN:-$(dirname "$0")/../.venv/bin/sarvam-mcp}"

SARVAM_MCP_ANALYTICS_DISABLED=1 "$BIN" --transport http --port "$PORT" >/tmp/sarvam-mcp-smoke.log 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT
for _ in $(seq 1 20); do curl -sf "localhost:$PORT/health" >/dev/null && break; sleep 0.5; done

call() {
  curl -s "localhost:$PORT/mcp" \
    -H 'accept: application/json, text/event-stream' -H 'content-type: application/json' \
    -H 'mcp-protocol-version: 2025-06-18' -H "api-subscription-key: ${SARVAM_API_KEY}" -d "$1"
}

echo "health:      $(curl -s "localhost:$PORT/health")"
echo "no-auth:     HTTP $(curl -s -o /dev/null -w '%{http_code}' -H 'content-type: application/json' "localhost:$PORT/mcp" -d '{}')"
echo -n "tools/list:  "
call '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["result"]["tools"]), "tools")'
echo -n "transliterate (live): "
call '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"sarvam_tools_transliterate","arguments":{"input":"namaste","source_language_code":"en-IN","target_language_code":"hi-IN"}}}' \
  | python3 -c 'import json,sys; r=json.load(sys.stdin)["result"]; print("ERROR" if r.get("isError") else "ok", r["content"][0]["text"][:160])'
