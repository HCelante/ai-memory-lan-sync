#!/usr/bin/env bash
# Rebinda o container ai-memory de 127.0.0.1 para 0.0.0.0 na porta 49374
# e libera AI_MEMORY_ALLOWED_HOSTS para a LAN.
# Rode na máquina que SERVE o memory (a outra puxa via sync).
set -euo pipefail

NAME="${AI_MEMORY_CONTAINER:-ai-memory}"
PORT="${AI_MEMORY_PORT:-49374}"
IMAGE="${AI_MEMORY_IMAGE:-akitaonrails/ai-memory:latest}"
VOLUME="${AI_MEMORY_VOLUME:-ai-memory-data}"

if ! docker inspect "$NAME" >/dev/null 2>&1; then
  echo "container '$NAME' não encontrado" >&2
  exit 1
fi

# preserva env existentes (exceto ALLOWED_HOSTS que vamos ajustar)
mapfile -t ENV_ARGS < <(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$NAME" \
  | grep -v '^AI_MEMORY_ALLOWED_HOSTS=' || true)

EXTRA_HOSTS="localhost,127.0.0.1,::1,host.docker.internal"
# adiciona IPs locais da máquina
while read -r ip; do
  [[ -n "$ip" ]] && EXTRA_HOSTS+=",$ip"
done < <(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9.]+$' || true)

echo "==> parando $NAME"
docker stop "$NAME" >/dev/null
docker rm "$NAME" >/dev/null

ARGS=(
  run -d --name "$NAME"
  --restart unless-stopped
  -p "0.0.0.0:${PORT}:49374"
  -v "${VOLUME}:/data"
  -e "AI_MEMORY_ALLOWED_HOSTS=${EXTRA_HOSTS}"
  -e "AI_MEMORY_DATA_DIR=/data"
  -e "AI_MEMORY_IN_CONTAINER=1"
)

for e in "${ENV_ARGS[@]}"; do
  case "$e" in
    AI_MEMORY_DATA_DIR=*|AI_MEMORY_IN_CONTAINER=*|PATH=*) continue ;;
    *) ARGS+=(-e "$e") ;;
  esac
done

ARGS+=("$IMAGE")

echo "==> recriando $NAME em 0.0.0.0:${PORT}"
docker "${ARGS[@]}"

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "AI Memory acessível na LAN em: http://${LAN_IP}:${PORT}"
echo "Na outra máquina, configure remote.host=${LAN_IP} remote.port=${PORT}"
echo
echo "Firewall (ufw), se ativo:"
echo "  sudo ufw allow ${PORT}/tcp comment 'ai-memory-lan'"
