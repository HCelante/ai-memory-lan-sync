#!/usr/bin/env bash
# Baixa hermes/* do AI Memory local e aplica em ~/.hermes
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE_URL="${AI_MEMORY_URL:-http://127.0.0.1:49374}"
MCP_URL="${HERMES_MCP_URL:-${BASE_URL%/}/mcp}"

export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
PY="$ROOT/.venv/bin/python"
[[ -x "$PY" ]] || PY="$(command -v python3)"

"$PY" - <<PY
from ai_memory_lan_sync.hermes_memory import apply_hermes_from_memory

pull, applied = apply_hermes_from_memory(
    base_url=${BASE_URL@Q},
    mcp_url=${MCP_URL@Q},
)
print("pull:", pull.summary())
for p in pull.written:
    print("  +", p)
for e in pull.errors:
    print("  !", e)
if applied is None:
    raise SystemExit(1)
print("apply:", applied.summary())
for p in applied.updated:
    print("  +", p)
print()
print("Reinicie a sessão do Hermes.")
PY
