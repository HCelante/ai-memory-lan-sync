#!/usr/bin/env bash
# Publica agents/hermes/* no AI Memory (default/hermes) para o lan-sync
# levar a config à outra máquina.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE_URL="${AI_MEMORY_URL:-http://127.0.0.1:49374}"

export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
PY="$ROOT/.venv/bin/python"
[[ -x "$PY" ]] || PY="$(command -v python3)"

"$PY" - <<PY
from ai_memory_lan_sync.hermes_memory import publish_hermes_pack_to_memory
r = publish_hermes_pack_to_memory(base_url=${BASE_URL@Q})
print(r.summary())
for p in r.written:
    print("  +", p)
for e in r.errors:
    print("  !", e)
if r.errors and not r.written:
    raise SystemExit(1)
print()
print("Na outra máquina, após o lan-sync:")
print("  ./scripts/apply-hermes-from-ai-memory.sh")
PY
