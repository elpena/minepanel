#!/usr/bin/env bash
# MinePanel interactive migration script.
#
# Run on the OLD MinePanel host to migrate the control plane, database, worlds,
# backups, mod library, and (optionally) Cloudflare Tunnel config to a new Linux host.
#
# Usage:
#   sudo bash scripts/migrate.sh
#   sudo bash scripts/migrate.sh --to user@new-host --port 22 --yes
set -euo pipefail

DEST=""
SSH_PORT="22"
SRC_DIR=""
SRC_DATA=""
DEST_DIR="/opt/minepanel"
DEST_DATA="/srv/minepanel"
NEW_GAME_HOST=""
NEW_PUBLIC_URL=""
NEW_PANEL_PORT=""
NET_MODE=""
MIGRATE_CF=""
SETUP_CF=""
CF_HOSTNAME=""
CF_TUNNEL_NAME="minepanel"
ASSUME_YES=0
REPO="${MINEPANEL_REPO:-elpena/minepanel}"

while [ $# -gt 0 ]; do
  case "$1" in
    --to) DEST="$2"; shift 2 ;;
    --port) SSH_PORT="$2"; shift 2 ;;
    --src-dir) SRC_DIR="$2"; shift 2 ;;
    --src-data) SRC_DATA="$2"; shift 2 ;;
    --dest-dir) DEST_DIR="$2"; shift 2 ;;
    --dest-data) DEST_DATA="$2"; shift 2 ;;
    --game-host) NEW_GAME_HOST="$2"; shift 2 ;;
    --public-url) NEW_PUBLIC_URL="$2"; shift 2 ;;
    --panel-port) NEW_PANEL_PORT="$2"; shift 2 ;;
    --net-mode) NET_MODE="$2"; shift 2 ;;
    --migrate-cloudflare) MIGRATE_CF="y"; shift ;;
    --no-cloudflare) MIGRATE_CF="n"; shift ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

log()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[32m ✓\033[0m %s\n' "$*"; }
warn() { printf '\033[33m !\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

for tool in ssh rsync python3; do
  command -v "$tool" >/dev/null || die "Missing required tool: $tool (install it with apt install $tool)"
done

# Detect source installation
UNIT=/etc/systemd/system/minepanel.service
if [ -z "$SRC_DIR" ] && [ -f "$UNIT" ]; then
  SRC_DIR="$(sed -n 's/^WorkingDirectory=//p' "$UNIT" | head -n1)"
fi
if [ -z "$SRC_DIR" ] && [ -f "./.env" ] && [ -f "./compose.yaml" ]; then
  SRC_DIR="$PWD"
fi
SRC_DIR="${SRC_DIR:-/opt/minepanel}"
[ -f "$SRC_DIR/.env" ] || die "Could not find $SRC_DIR/.env. Pass --src-dir <path>."

if [ -z "$SRC_DATA" ]; then
  SRC_DATA="$(sed -n 's/^PANEL_DATA=//p' "$SRC_DIR/.env" | head -n1)"
fi
SRC_DATA="${SRC_DATA:-/srv/minepanel}"
[ -d "$SRC_DATA" ] || die "Could not find data directory $SRC_DATA. Pass --src-data <path>."

CF_ID="$(sed -n 's/^CLOUDFLARED_TUNNEL_ID=//p' "$SRC_DIR/.env" | head -n1 || true)"
CF_DIR="$(sed -n 's/^CLOUDFLARED_DIRECTORY=//p' "$SRC_DIR/.env" | head -n1 || true)"

# Interactive prompts
if [ -z "$DEST" ]; then
  read -r -p "Destination SSH target (user@host): " DEST
fi
[ -n "$DEST" ] || die "Destination user@host is required."

if [ "$ASSUME_YES" -eq 0 ]; then
  read -r -p "Destination SSH port [$SSH_PORT]: " ans; SSH_PORT="${ans:-$SSH_PORT}"
  read -r -p "Destination app directory [$DEST_DIR]: " ans; DEST_DIR="${ans:-$DEST_DIR}"
  read -r -p "Destination data directory [$DEST_DATA]: " ans; DEST_DATA="${ans:-$DEST_DATA}"
  CUR_PORT="$(sed -n 's/^PANEL_PORT=//p' "$SRC_DIR/.env" | head -n1 || echo 8080)"
  CUR_PORT="${CUR_PORT:-8080}"
  read -r -p "Destination dashboard port (PANEL_PORT) [$CUR_PORT]: " ans; NEW_PANEL_PORT="${ans:-$CUR_PORT}"
  read -r -p "Is the destination a NATted VM or Bridged/LAN? [bridged/nat] (default bridged): " ans
  case "${ans:-bridged}" in [Nn]*) NET_MODE="nat" ;; *) NET_MODE="bridged" ;; esac
  read -r -p "New PUBLIC_GAME_HOST (blank to keep current): " NEW_GAME_HOST
  read -r -p "New PANEL_PUBLIC_URL (blank to keep current): " NEW_PUBLIC_URL
  if [ -n "$CF_ID" ] && [ -z "$MIGRATE_CF" ]; then
    read -r -p "Cloudflare Tunnel detected. Migrate tunnel config from $CF_DIR? [Y/n]: " ans
    case "${ans:-Y}" in [Nn]*) MIGRATE_CF="n" ;; *) MIGRATE_CF="y" ;; esac
  fi
  if { [ -z "$CF_ID" ] || [ "$MIGRATE_CF" = "n" ]; } && [ -z "$SETUP_CF" ]; then
    read -r -p "Would you like to set up a new Cloudflare Tunnel on the destination? [y/N]: " ans
    case "${ans:-N}" in [Yy]*) SETUP_CF="y" ;; *) SETUP_CF="n" ;; esac
  fi
  if [ "$SETUP_CF" = "y" ]; then
    read -r -p "Public HTTPS hostname for Cloudflare Tunnel (e.g. panel.example.com): " CF_HOSTNAME
    [ -n "$CF_HOSTNAME" ] || die "Cloudflare Tunnel hostname is required."
    read -r -p "Cloudflare Tunnel name [$CF_TUNNEL_NAME]: " ans; CF_TUNNEL_NAME="${ans:-$CF_TUNNEL_NAME}"
    NEW_PUBLIC_URL="https://$CF_HOSTNAME"
  fi
fi

SSH_OPTS=(-p "$SSH_PORT" -o StrictHostKeyChecking=accept-new)
RSYNC_SSH="ssh -p $SSH_PORT -o StrictHostKeyChecking=accept-new"

echo
log "Migration summary:"
echo "  Source      : $SRC_DIR  (data: $SRC_DATA)"
echo "  Destination : $DEST:$SSH_PORT  (app: $DEST_DIR, data: $DEST_DATA)"
[ -n "$NEW_PANEL_PORT" ] && echo "  Panel port  : $NEW_PANEL_PORT"
[ -n "$NET_MODE" ] && echo "  Network mode: $NET_MODE"
[ -n "$NEW_GAME_HOST" ] && echo "  Game host   : $NEW_GAME_HOST"
[ -n "$NEW_PUBLIC_URL" ] && echo "  Public URL  : $NEW_PUBLIC_URL"
[ "$MIGRATE_CF" = "y" ] && echo "  Cloudflare  : migrate $CF_DIR"
[ "$SETUP_CF" = "y" ] && echo "  Cloudflare  : set up new tunnel '$CF_TUNNEL_NAME' -> https://$CF_HOSTNAME"
echo
if [ "$ASSUME_YES" -eq 0 ]; then
  read -r -p "Stop MinePanel and game servers on THIS machine and proceed? [y/N]: " confirm
  case "$confirm" in [Yy]*) ;; *) echo "Aborted."; exit 0 ;; esac
fi

log "Checking SSH connection to $DEST..."
ssh "${SSH_OPTS[@]}" "$DEST" "echo ok >/dev/null" || die "Cannot SSH to $DEST on port $SSH_PORT"
ok "SSH connected"

# Ensure MinePanel is installed on destination
log "Checking if MinePanel is installed on destination..."
if ! ssh "${SSH_OPTS[@]}" "$DEST" "sudo test -f '$DEST_DIR/.env'"; then
  log "Installing MinePanel on $DEST..."
  ssh -t "${SSH_OPTS[@]}" "$DEST" \
    "curl -fsSL https://github.com/$REPO/releases/latest/download/install.sh | sudo bash -s -- --yes --dir '$DEST_DIR' --data '$DEST_DATA' --port '${NEW_PANEL_PORT:-8080}'"
  ok "MinePanel installed on destination"
else
  ok "Existing installation found at $DEST_DIR"
fi

# Stop source containers cleanly
log "Stopping Minecraft game servers and MinePanel on source..."
if command -v docker >/dev/null; then
  for c in $(docker ps -q --filter label=dev.minepanel.server); do
    docker stop -t 60 "$c" >/dev/null 2>&1 || true
  done
fi
if command -v systemctl >/dev/null && systemctl is-active --quiet minepanel; then
  sudo systemctl stop minepanel || systemctl stop minepanel || true
fi
ok "Source services stopped"

# Prepare destination directories
ssh -t "${SSH_OPTS[@]}" "$DEST" "sudo mkdir -p '$DEST_DATA' '$DEST_DIR' && sudo systemctl stop minepanel 2>/dev/null || true"

# Sync data directory
log "Syncing $SRC_DATA -> $DEST:$DEST_DATA..."
rsync -avz --numeric-ids --progress \
  --exclude='tmp/' \
  -e "$RSYNC_SSH" \
  --rsync-path="sudo rsync" \
  "$SRC_DATA/" "$DEST:$DEST_DATA/"
ok "Data synced"

# Prepare updated .env locally in temp file
TMP_ENV="$(mktemp)"
trap 'rm -f "$TMP_ENV"' EXIT
python3 - "$SRC_DIR/.env" "$TMP_ENV" "$DEST_DATA" "$NEW_GAME_HOST" "$NEW_PUBLIC_URL" "$MIGRATE_CF" "$DEST_DIR" "$NEW_PANEL_PORT" <<'PY'
import re, sys
src, dst, dest_data, game_host, pub_url, migrate_cf, dest_dir, panel_port = sys.argv[1:]
text = open(src).read()
def set_kv(k, v):
    global text
    if re.search(rf'^{k}=', text, re.M):
        text = re.sub(rf'^{k}=.*$', f'{k}={v}', text, flags=re.M)
    else:
        text += f'\n{k}={v}\n'
set_kv('PANEL_DATA', dest_data)
if panel_port:
    set_kv('PANEL_PORT', panel_port)
if game_host:
    set_kv('PUBLIC_GAME_HOST', game_host)
if pub_url:
    set_kv('PANEL_PUBLIC_URL', pub_url.rstrip('/'))
if migrate_cf == 'n':
    set_kv('CLOUDFLARED_TUNNEL_ID', '')
elif migrate_cf == 'y':
    set_kv('CLOUDFLARED_DIRECTORY', '/etc/cloudflared')
open(dst, 'w').write(text)
PY

log "Uploading .env to destination..."
rsync -avz -e "$RSYNC_SSH" --rsync-path="sudo rsync" "$TMP_ENV" "$DEST:$DEST_DIR/.env"
ssh -t "${SSH_OPTS[@]}" "$DEST" "sudo chmod 600 '$DEST_DIR/.env'"
ok ".env updated on destination"

# Optional Cloudflare Tunnel migration
if [ "$MIGRATE_CF" = "y" ] && [ -n "$CF_DIR" ] && [ -d "$CF_DIR" ]; then
  log "Migrating Cloudflare Tunnel config..."
  ssh -t "${SSH_OPTS[@]}" "$DEST" "sudo mkdir -p /etc/cloudflared"
  rsync -avz -e "$RSYNC_SSH" --rsync-path="sudo rsync" \
    "$CF_DIR/minepanel-config.yml" "$CF_DIR/${CF_ID}.json" \
    "$DEST:/etc/cloudflared/"
  ssh -t "${SSH_OPTS[@]}" "$DEST" "sudo sed -i 's|$CF_DIR|/etc/cloudflared|g' /etc/cloudflared/minepanel-config.yml 2>/dev/null || true"
  ok "Cloudflare Tunnel config migrated"
fi

# Optional new Cloudflare Tunnel setup on destination
if [ "$SETUP_CF" = "y" ] && [ -n "$CF_HOSTNAME" ]; then
  log "Setting up new Cloudflare Tunnel '$CF_TUNNEL_NAME' for $CF_HOSTNAME on $DEST..."
  DEST_PORT="$(grep '^PANEL_PORT=' "$TMP_ENV" | cut -d= -f2 || echo 8080)"
  DEST_PORT="${DEST_PORT:-8080}"
  ssh -t "${SSH_OPTS[@]}" "$DEST" "set -euo pipefail
    sudo mkdir -p /etc/cloudflared
    sudo docker run --rm -it -v /etc/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:2026.12.0 tunnel login
    CREATE_OUT=\$(sudo docker run --rm -v /etc/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:2026.12.0 tunnel create '$CF_TUNNEL_NAME')
    echo \"\$CREATE_OUT\"
    TID=\$(echo \"\$CREATE_OUT\" | grep -oE '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' | head -n1)
    [ -n \"\$TID\" ] || { echo 'Could not detect tunnel ID' >&2; exit 1; }
    sudo docker run --rm -v /etc/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:2026.12.0 tunnel route dns '$CF_TUNNEL_NAME' '$CF_HOSTNAME'
    sudo tee /etc/cloudflared/minepanel-config.yml >/dev/null <<EOF
tunnel: \$TID
credentials-file: /etc/cloudflared/\$TID.json
ingress:
  - hostname: $CF_HOSTNAME
    service: http://127.0.0.1:$DEST_PORT
  - service: http_status:404
EOF
    sudo python3 - '$DEST_DIR/.env' \"\$TID\" '$CF_HOSTNAME' <<'PY'
import re, sys
path, tid, host = sys.argv[1:]
text = open(path).read()
def set_kv(k, v):
    global text
    if re.search(rf'^{k}=', text, re.M):
        text = re.sub(rf'^{k}=.*$', f'{k}={v}', text, flags=re.M)
    else:
        text += f'\n{k}={v}\n'
set_kv('CLOUDFLARED_TUNNEL_ID', tid)
set_kv('CLOUDFLARED_DIRECTORY', '/etc/cloudflared')
set_kv('PANEL_PUBLIC_URL', f'https://{host}')
set_kv('COOKIE_SECURE', 'true')
open(path, 'w').write(text)
PY
    sudo chmod 600 '$DEST_DIR/.env'"
  ok "New Cloudflare Tunnel configured for https://$CF_HOSTNAME"
fi

# Start MinePanel on destination
log "Starting MinePanel on $DEST..."
ssh -t "${SSH_OPTS[@]}" "$DEST" "sudo systemctl restart minepanel"

DEST_PORT="$(grep '^PANEL_PORT=' "$TMP_ENV" | cut -d= -f2 || echo 8080)"
DEST_PORT="${DEST_PORT:-8080}"
log "Waiting for health check on destination..."
if ssh "${SSH_OPTS[@]}" "$DEST" "for i in \$(seq 1 30); do curl -fsS http://127.0.0.1:$DEST_PORT/api/health && exit 0; sleep 2; done; exit 1"; then
  echo
  ok "Migration complete! MinePanel is healthy on $DEST (port $DEST_PORT)."
else
  warn "MinePanel did not answer health check in time. Check on $DEST: sudo docker logs minepanel"
fi

echo
echo "Next steps:"
echo "  1. Open the dashboard on the new server and verify all servers/players appear."
echo "  2. For each server, click Manage -> Retry (or Start) to recreate its container & network."
if [ "$NET_MODE" = "nat" ]; then
  echo "  3. [NATted VM] Forward these ports from your host/hypervisor to the VM:"
  echo "       - TCP $SSH_PORT (SSH), TCP $DEST_PORT (panel, if not using Cloudflare Tunnel)"
  echo "       - TCP 25565 (Minecraft Java), UDP 24454 (Simple Voice Chat), TCP 2022 (SFTP)"
  echo "       And make sure PUBLIC_GAME_HOST points to the host/router address players connect to."
else
  echo "  3. [Bridged/LAN] Allow your game ports (e.g. 25565/tcp, 24454/udp, 2022/tcp) in the VM firewall/router."
fi
echo "  4. Once verified, you can decommission the old server."
