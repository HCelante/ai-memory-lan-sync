#!/usr/bin/env bash
# Rebinda o container ai-memory de 127.0.0.1 para 0.0.0.0 na porta 49374
# e libera AI_MEMORY_ALLOWED_HOSTS para a LAN.
# Rode na máquina que SERVE o memory (a outra puxa via sync).
set -euo pipefail

NAME="${AI_MEMORY_CONTAINER:-ai-memory}"
PORT="${AI_MEMORY_PORT:-49374}"
IMAGE="${AI_MEMORY_IMAGE:-akitaonrails/ai-memory:latest}"
VOLUME="${AI_MEMORY_VOLUME:-ai-memory-data}"
# Preferir o Docker do host (/var/run/docker.sock); Docker Desktop costuma travar a porta.
DOCKER=(docker)
if docker --context default info >/dev/null 2>&1; then
  DOCKER=(docker --context default)
elif [[ -n "${AI_MEMORY_DOCKER_CONTEXT:-}" ]]; then
  DOCKER=(docker --context "$AI_MEMORY_DOCKER_CONTEXT")
fi

if ! "${DOCKER[@]}" inspect "$NAME" >/dev/null 2>&1; then
  echo "container '$NAME' não encontrado (context: ${DOCKER[*]})" >&2
  exit 1
fi

# preserva env existentes (exceto ALLOWED_HOSTS / DATA_DIR / IN_CONTAINER / PATH)
mapfile -t ENV_ARGS < <("${DOCKER[@]}" inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$NAME" \
  | grep -v '^AI_MEMORY_ALLOWED_HOSTS=' \
  | grep -v '^AI_MEMORY_DATA_DIR=' \
  | grep -v '^AI_MEMORY_IN_CONTAINER=' \
  | grep -v '^PATH=' \
  | grep -v '^$' || true)

EXTRA_HOSTS="localhost,127.0.0.1,::1,host.docker.internal"
# adiciona IPs locais da máquina (somente LAN, evita docker bridges)
LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
[[ -n "$LAN_IP" ]] && EXTRA_HOSTS+=",$LAN_IP"

echo "==> parando $NAME (${DOCKER[*]})"
"${DOCKER[@]}" stop "$NAME" >/dev/null || true
"${DOCKER[@]}" rm -f "$NAME" >/dev/null || true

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
  [[ -z "$e" ]] && continue
  [[ "$e" != *=* ]] && continue
  ARGS+=(-e "$e")
done

ARGS+=("$IMAGE")

echo "==> recriando $NAME em 0.0.0.0:${PORT}"
"${DOCKER[@]}" "${ARGS[@]}"

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "AI Memory acessível na LAN em: http://${LAN_IP}:${PORT}"
echo "Na outra máquina, configure remote.host=${LAN_IP} remote.port=${PORT}"
echo
echo "Firewall (ufw), se ativo:"
echo "  sudo ufw allow ${PORT}/tcp comment 'ai-memory-lan'"
