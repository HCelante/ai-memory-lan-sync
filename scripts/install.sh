#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CFG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/ai-memory-lan-sync"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT_SRC="$ROOT/systemd/ai-memory-lan-sync.service"
UNIT_DST="$UNIT_DIR/ai-memory-lan-sync.service"

echo "==> projeto: $ROOT"

if [[ ! -d "$ROOT/.venv" ]]; then
  echo "==> criando venv (--system-site-packages para dbus/gi)"
  python3 -m venv --system-site-packages "$ROOT/.venv"
fi

echo "==> instalando dependências Python"
"$ROOT/.venv/bin/pip" install -q -U pip
"$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"

mkdir -p "$CFG_DIR"
if [[ ! -f "$CFG_DIR/config.toml" ]]; then
  cp "$ROOT/config.example.toml" "$CFG_DIR/config.toml"
  echo "==> config criado em $CFG_DIR/config.toml — edite remote.host/port"
else
  echo "==> config já existe: $CFG_DIR/config.toml"
fi

# Garante ícone
if [[ ! -f "$ROOT/assets/icon.png" && -f "$HOME/Documentos/White Octopus Vector Emblem.png" ]]; then
  mkdir -p "$ROOT/assets"
  cp "$HOME/Documentos/White Octopus Vector Emblem.png" "$ROOT/assets/icon.png"
fi

# Reescreve ExecStart/WorkingDirectory absolutos no unit instalado
mkdir -p "$UNIT_DIR"
python3 - <<PY
from pathlib import Path
root = Path("$ROOT")
src = Path("$UNIT_SRC").read_text()
src = src.replace("%h/Documentos/ai-memory-lan-sync", str(root))
Path("$UNIT_DST").write_text(src)
print(f"==> unit: $UNIT_DST")
PY

systemctl --user daemon-reload
systemctl --user enable --now ai-memory-lan-sync.service
systemctl --user status --no-pager ai-memory-lan-sync.service || true

echo
echo "Pronto. Logs: journalctl --user -u ai-memory-lan-sync -f"
echo "Config: $CFG_DIR/config.toml"
echo
echo "Hermes (MCP + skill compartilháveis):"
echo "  $ROOT/scripts/apply-hermes-ai-memory.sh"
echo
echo "Na máquina REMOTA, exponha o Docker na LAN (uma vez):"
echo "  $ROOT/scripts/expose-ai-memory-lan.sh"
