#!/usr/bin/env bash
# Rebuild and restart the control plane from the current checkout (developer helper).
set -euo pipefail
cd "$(dirname "$0")/.."
FILES="-f compose.yaml"
SERVICES="manager"
if grep -q '^CLOUDFLARED_TUNNEL_ID=..*' .env 2>/dev/null; then
  FILES="$FILES -f compose.cloudflare.yaml"
  SERVICES="manager tunnel"
fi
PORT="$(sed -n 's/^PANEL_PORT=//p' .env 2>/dev/null | head -n1)"
PORT="${PORT:-8000}"
docker compose --profile build build manager gateway
# shellcheck disable=SC2086
docker compose $FILES up -d $SERVICES
for i in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$PORT/api/health"; then
    echo ""
    exit 0
  fi
  sleep 2
done
echo "Health check timed out" >&2
exit 1
