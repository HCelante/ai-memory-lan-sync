#!/usr/bin/env bash
# Aplica a config Hermes ↔ AI Memory (MCP + hooks + skill) nesta máquina.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="http://127.0.0.1:49374/mcp"
AUTH_TOKEN=""
INCLUDE_PROFILES=1
INCLUDE_HOOKS=1
INCLUDE_SKILL=1
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --url) URL="$2"; shift 2 ;;
    --auth-token) AUTH_TOKEN="$2"; shift 2 ;;
    --no-profiles) INCLUDE_PROFILES=0; shift ;;
    --no-hooks) INCLUDE_HOOKS=0; shift ;;
    --no-skill) INCLUDE_SKILL=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      sed -n '1,40p' "$ROOT/agents/hermes/README.md"
      exit 0
      ;;
    *) echo "flag desconhecida: $1" >&2; exit 2 ;;
  esac
done

export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
PY="$ROOT/.venv/bin/python"
[[ -x "$PY" ]] || PY="$(command -v python3)"

"$PY" - <<PY
from ai_memory_lan_sync.hermes_apply import apply_hermes_ai_memory, read_hermes_ai_memory_status

result = apply_hermes_ai_memory(
    mcp_url=${URL@Q},
    auth_token=${AUTH_TOKEN@Q},
    include_profiles=bool($INCLUDE_PROFILES),
    include_hooks=bool($INCLUDE_HOOKS),
    include_skill=bool($INCLUDE_SKILL),
    dry_run=bool($DRY_RUN),
)
print(result.summary())
for p in result.updated:
    print("  +", p)
for p in result.skipped:
    print("  =", p)
for p in result.backups:
    print("  ~ backup", p)

st = read_hermes_ai_memory_status()
print()
print("status:", st.get("root_url"), "enabled=", st.get("root_enabled"),
      "skill=", st.get("skill_installed"), "profiles=", len(st.get("profiles") or []))
print("Reinicie a sessão do Hermes para carregar o MCP.")
PY
