#!/usr/bin/env bash
# MinePanel installer & updater.
#
# Fresh install:
#   curl -fsSL https://github.com/@REPO@/releases/latest/download/install.sh | sudo bash
# Update an existing install (auto-detected, keeps .env, data and running game servers):
#   curl -fsSL https://github.com/@REPO@/releases/latest/download/install.sh | sudo bash
#
# Options (also settable as environment variables):
#   --version <tag>      Release to install (default: the release this script came from, or latest)
#   --dir <path>         Application directory          (MINEPANEL_DIR,  default /opt/minepanel)
#   --data <path>        Persistent data directory      (MINEPANEL_DATA, default /srv/minepanel)
#   --domain <host>      Public HTTPS hostname, e.g. panel.example.com (enables secure cookies)
#   --port <n>           Dashboard port on the host     (default 8080)
#   --bind <ip>          Dashboard bind address         (default 0.0.0.0)
#   --game-host <host>   Address shown to players for joining (default: domain or primary IP)
#   --no-docker-install  Fail instead of installing Docker when it is missing
#   --skip-build         Do not rebuild images (advanced)
#   -y, --yes            Non-interactive; accept defaults
set -euo pipefail

REPO="${MINEPANEL_REPO:-@REPO@}"
BAKED_VERSION="@VERSION@"
VERSION="${MINEPANEL_VERSION:-}"
DIR="${MINEPANEL_DIR:-}"
DATA="${MINEPANEL_DATA:-}"
DOMAIN="${MINEPANEL_DOMAIN:-}"
PORT="${MINEPANEL_PORT:-8080}"
BIND="${MINEPANEL_BIND:-0.0.0.0}"
GAME_HOST="${MINEPANEL_GAME_HOST:-}"
INSTALL_DOCKER=1
SKIP_BUILD=0
ASSUME_YES=0
LOCAL_TARBALL="${MINEPANEL_TARBALL:-}"
LOCAL_ARTIFACTS="${MINEPANEL_ARTIFACTS:-}"

while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --dir) DIR="$2"; shift 2 ;;
    --data) DATA="$2"; shift 2 ;;
    --domain) DOMAIN="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --bind) BIND="$2"; shift 2 ;;
    --game-host) GAME_HOST="$2"; shift 2 ;;
    --tarball) LOCAL_TARBALL="$2"; shift 2 ;;
    --artifacts) LOCAL_ARTIFACTS="$2"; shift 2 ;;
    --no-docker-install) INSTALL_DOCKER=0; shift ;;
    --skip-build) SKIP_BUILD=1; shift ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    -h|--help) sed -n '2,22p' "$0" 2>/dev/null || true; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

c_bold=$'\033[1m'; c_green=$'\033[32m'; c_yellow=$'\033[33m'; c_red=$'\033[31m'; c_off=$'\033[0m'
log()  { printf '%s==>%s %s\n' "$c_bold" "$c_off" "$*"; }
ok()   { printf '%s ✓%s %s\n' "$c_green" "$c_off" "$*"; }
warn() { printf '%s !%s %s\n' "$c_yellow" "$c_off" "$*" >&2; }
die()  { printf '%s ✗%s %s\n' "$c_red" "$c_off" "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "Run as root (e.g. curl ... | sudo bash)"
[ "$(uname -s)" = "Linux" ] || die "MinePanel requires Linux (Docker Engine with systemd)"
command -v systemctl >/dev/null || die "systemd is required"

for tool in curl tar sha256sum; do
  command -v "$tool" >/dev/null || die "Missing required tool: $tool"
done

# ---------------------------------------------------------------- detect mode
UNIT=/etc/systemd/system/minepanel.service
MODE=install
if [ -z "$DIR" ] && [ -f "$UNIT" ]; then
  DIR="$(sed -n 's/^WorkingDirectory=//p' "$UNIT" | head -n1)"
fi
DIR="${DIR:-/opt/minepanel}"
if [ -f "$DIR/.env" ]; then
  MODE=update
  existing_data="$(sed -n 's/^PANEL_DATA=//p' "$DIR/.env" | head -n1)"
  DATA="${DATA:-${existing_data:-/srv/minepanel}}"
fi
DATA="${DATA:-/srv/minepanel}"
OLD_VERSION="$(cat "$DIR/VERSION" 2>/dev/null || echo unknown)"

# ---------------------------------------------------------------- resolve version
if [ -z "$VERSION" ]; then
  case "$BAKED_VERSION" in
    @*@|"") VERSION=latest ;;
    *) VERSION="$BAKED_VERSION" ;;
  esac
fi
if [ "$VERSION" = "latest" ] && [ -z "$LOCAL_TARBALL" ]; then
  VERSION="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
    | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n1)"
  [ -n "$VERSION" ] || die "Could not resolve the latest release of $REPO"
fi

log "MinePanel ${VERSION} — mode: ${c_bold}${MODE}${c_off}"
log "App dir: $DIR    Data dir: $DATA"
[ "$MODE" = update ] && log "Updating from version: $OLD_VERSION"

# ---------------------------------------------------------------- docker
if ! command -v docker >/dev/null; then
  [ "$INSTALL_DOCKER" -eq 1 ] || die "Docker is not installed"
  log "Installing Docker Engine (get.docker.com)…"
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker >/dev/null 2>&1 || true
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 plugin is required (apt install docker-compose-plugin)"
ok "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null) with $(docker compose version --short)"
command -v python3 >/dev/null || { log "Installing python3…"; (apt-get update -qq && apt-get install -y -qq python3) >/dev/null || die "python3 is required"; }

# ---------------------------------------------------------------- download
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
BASE="https://github.com/$REPO/releases/download/$VERSION"
APP_TGZ="$WORK/minepanel.tar.gz"
ART_TGZ="$WORK/artifacts.tar.gz"
if [ -n "$LOCAL_TARBALL" ]; then
  cp "$LOCAL_TARBALL" "$APP_TGZ"
  [ -n "$LOCAL_ARTIFACTS" ] && cp "$LOCAL_ARTIFACTS" "$ART_TGZ"
else
  log "Downloading release assets…"
  curl -fL --progress-bar -o "$APP_TGZ" "$BASE/minepanel-$VERSION.tar.gz"
  curl -fL --progress-bar -o "$ART_TGZ" "$BASE/minepanel-auth-artifacts-$VERSION.tar.gz" || { warn "No prebuilt auth artifacts in this release"; rm -f "$ART_TGZ"; }
  if curl -fsSL -o "$WORK/SHA256SUMS" "$BASE/SHA256SUMS"; then
    ( cd "$WORK"
      want_app="$(awk -v f="minepanel-$VERSION.tar.gz" '$2==f{print $1}' SHA256SUMS)"
      [ -z "$want_app" ] || echo "$want_app  minepanel.tar.gz" | sha256sum -c --quiet - || exit 1
      if [ -f artifacts.tar.gz ]; then
        want_art="$(awk -v f="minepanel-auth-artifacts-$VERSION.tar.gz" '$2==f{print $1}' SHA256SUMS)"
        [ -z "$want_art" ] || echo "$want_art  artifacts.tar.gz" | sha256sum -c --quiet - || exit 1
      fi ) || die "Checksum verification failed"
    ok "Checksums verified"
  else
    warn "SHA256SUMS not found; skipping checksum verification"
  fi
fi
mkdir -p "$WORK/src"
tar -xzf "$APP_TGZ" -C "$WORK/src"
SRC="$WORK/src/minepanel"
[ -f "$SRC/compose.yaml" ] || die "Release archive is malformed"

# ---------------------------------------------------------------- install / update files
mkdir -p "$DATA"
if [ "$MODE" = update ]; then
  owner="$(stat -c '%u:%g' "$DIR")"
  backup_dir="$DATA/upgrade-backups"
  mkdir -p "$backup_dir"
  stamp="$(date +%Y%m%d-%H%M%S)"
  log "Backing up current app to $backup_dir/app-$OLD_VERSION-$stamp.tar.gz"
  tar --exclude='./.venv' --exclude='./.gradle' --exclude='./auth/**/build' -czf "$backup_dir/app-$OLD_VERSION-$stamp.tar.gz" -C "$DIR" .
  if [ -f "$DATA/panel.sqlite" ]; then
    python3 - "$DATA/panel.sqlite" "$backup_dir/panel-$OLD_VERSION-$stamp.sqlite" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1]); dst = sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
PY
    ok "Database snapshot saved"
  fi
  # Keep only the 5 newest backups of each kind.
  ls -1t "$backup_dir"/app-*.tar.gz 2>/dev/null | tail -n +6 | xargs -r rm -f
  ls -1t "$backup_dir"/panel-*.sqlite 2>/dev/null | tail -n +6 | xargs -r rm -f
  # Replace code directories so removed files do not linger; keep .env and local overrides.
  for d in manager gateway auth deploy docs tests scripts; do rm -rf "${DIR:?}/$d"; done
  cp -a "$SRC/." "$DIR/"
  chown -R "$owner" "$DIR"
  # Add any new settings from .env.example without touching existing values.
  added=0
  while IFS= read -r line; do
    case "$line" in ''|'#'*) continue ;; esac
    key="${line%%=*}"
    if ! grep -q "^${key}=" "$DIR/.env"; then
      case "$key" in ADMIN_PASSWORD|PANEL_SESSION_SECRET) continue ;; esac
      echo "$line" >> "$DIR/.env"; added=$((added+1))
    fi
  done < "$DIR/.env.example"
  [ "$added" -gt 0 ] && ok "Added $added new setting(s) to .env"
else
  mkdir -p "$DIR"
  cp -a "$SRC/." "$DIR/"
  primary_ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  primary_ip="${primary_ip:-127.0.0.1}"
  if [ -z "$DOMAIN" ] && [ "$ASSUME_YES" -eq 0 ] && [ -r /dev/tty ]; then
    printf 'Public HTTPS hostname for the panel (blank for LAN-only http://%s:%s): ' "$primary_ip" "$PORT" > /dev/tty
    read -r DOMAIN < /dev/tty || true
  fi
  GAME_HOST="${GAME_HOST:-${DOMAIN:-$primary_ip}}"
  if [ -n "$DOMAIN" ]; then PUBLIC_URL="https://$DOMAIN"; SECURE=true; else PUBLIC_URL="http://$primary_ip:$PORT"; SECURE=false; fi
  ADMIN_PW="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
  SESSION_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
  umask 077
  python3 - "$DIR" <<PY
from pathlib import Path
import re, sys
d = Path(sys.argv[1])
text = (d / '.env.example').read_text()
values = {
    'ADMIN_PASSWORD': '$ADMIN_PW',
    'PANEL_SESSION_SECRET': '$SESSION_SECRET',
    'PANEL_DATA': '$DATA',
    'PANEL_PUBLIC_URL': '$PUBLIC_URL',
    'COOKIE_SECURE': '$SECURE',
    'PANEL_BIND_IP': '$BIND',
    'PANEL_PORT': '$PORT',
    'PUBLIC_GAME_HOST': '$GAME_HOST',
}
for k, v in values.items():
    text = re.sub(rf'^{k}=.*$', f'{k}={v}', text, flags=re.M)
(d / '.env').write_text(text)
PY
  umask 022
  chmod 600 "$DIR/.env"
  printf '%s\n' "$ADMIN_PW" > "$DIR/.admin-password"
  chmod 600 "$DIR/.admin-password"
fi
echo "$VERSION" > "$DIR/VERSION"

# ---------------------------------------------------------------- auth mod artifacts
if [ -f "$ART_TGZ" ]; then
  mkdir -p "$DATA/artifacts"
  tar -xzf "$ART_TGZ" -C "$DATA/artifacts"
  ok "Installed login-mod adapters ($(ls "$DATA/artifacts/jars" 2>/dev/null | wc -l) jars)"
fi

# ---------------------------------------------------------------- build & service
cd "$DIR"
if [ "$SKIP_BUILD" -eq 0 ]; then
  log "Building images (first run can take a few minutes)…"
  docker compose --profile build build manager gateway
fi

COMPOSE_FILES="-f compose.yaml"
SERVICES="manager"
if grep -q '^CLOUDFLARED_TUNNEL_ID=..*' .env; then
  COMPOSE_FILES="$COMPOSE_FILES -f compose.cloudflare.yaml"
  SERVICES="manager tunnel"
fi
sed -e "s#@INSTALL_DIR@#$DIR#g" -e "s#@DATA_DIR@#$DATA#g" \
    -e "s#@COMPOSE_FILES@#$COMPOSE_FILES#g" -e "s#@SERVICES@#$SERVICES#g" \
    deploy/minepanel.service > "$UNIT"
systemctl daemon-reload
systemctl enable minepanel >/dev/null 2>&1
# Recreates only the control plane; Minecraft server containers keep running.
# shellcheck disable=SC2086
docker compose $COMPOSE_FILES up -d $SERVICES
systemctl start minepanel >/dev/null 2>&1 || true

panel_port="$(sed -n 's/^PANEL_PORT=//p' .env | head -n1)"; panel_port="${panel_port:-8000}"
log "Waiting for the panel to become healthy…"
healthy=0
for _ in $(seq 1 45); do
  if curl -fsS "http://127.0.0.1:$panel_port/api/health" >/dev/null 2>&1; then healthy=1; break; fi
  sleep 2
done
[ "$healthy" -eq 1 ] || die "Panel did not become healthy; check: docker logs minepanel"
ok "Panel healthy: $(curl -fsS "http://127.0.0.1:$panel_port/api/health")"

# Remove dangling build layers left behind by the rebuild.
docker image prune -f >/dev/null 2>&1 || true

public_url="$(sed -n 's/^PANEL_PUBLIC_URL=//p' .env | head -n1)"
echo
if [ "$MODE" = install ]; then
  printf '%sMinePanel %s installed.%s\n' "$c_green" "$VERSION" "$c_off"
  echo "  Dashboard : $public_url  (local: http://127.0.0.1:$panel_port)"
  echo "  Admin password: $(cat "$DIR/.admin-password")   (stored in $DIR/.admin-password, mode 600)"
  echo "  Forward/allow your game ports (e.g. 25565/tcp, 24454/udp for voice chat, 2022/tcp for SFTP)."
else
  printf '%sMinePanel updated %s → %s.%s Game servers were not restarted.\n' "$c_green" "$OLD_VERSION" "$VERSION" "$c_off"
  echo "  Dashboard : $public_url"
  echo "  Rollback  : backups in $DATA/upgrade-backups"
fi
