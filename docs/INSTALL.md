# Installation & configuration

## 1. Install

```bash
curl -fsSL https://github.com/elpena/minepanel/releases/latest/download/install.sh | sudo bash
```

Or download `install.sh` from the [latest release](https://github.com/elpena/minepanel/releases/latest), review it, and run `sudo bash install.sh`.

### Installer options

| Option | Env var | Default | Description |
| --- | --- | --- | --- |
| `--version <tag>` | `MINEPANEL_VERSION` | release the script came from | Version to install, or `latest` |
| `--dir <path>` | `MINEPANEL_DIR` | `/opt/minepanel` | Application directory |
| `--data <path>` | `MINEPANEL_DATA` | `/srv/minepanel` | Worlds, database, backups, mod library |
| `--domain <host>` | `MINEPANEL_DOMAIN` | *(prompt)* | Public HTTPS hostname. Enables secure cookies and the login mod |
| `--port <n>` | `MINEPANEL_PORT` | `8080` | Dashboard port on the host |
| `--bind <ip>` | `MINEPANEL_BIND` | `0.0.0.0` | Dashboard bind address (`127.0.0.1` when behind a local reverse proxy) |
| `--game-host <host>` | `MINEPANEL_GAME_HOST` | domain or primary IP | Join address shown to players |
| `--no-docker-install` | | | Fail instead of installing Docker |
| `--skip-build` | | | Do not rebuild images |
| `-y`, `--yes` | | | Non-interactive |

What the installer does:

1. Checks for root, systemd, curl, tar; installs Docker Engine + Compose (get.docker.com) and python3 if missing.
2. Downloads `minepanel-<version>.tar.gz` and `minepanel-auth-artifacts-<version>.tar.gz` from the release and verifies them against `SHA256SUMS`.
3. Fresh install: copies the app to `--dir`, generates `.env` with a random admin password and session secret.
4. Extracts the prebuilt login-mod adapters into `<data>/artifacts`.
5. Builds `minepanel-manager:local` and `minepanel-gateway:local`, installs and enables `minepanel.service`, starts the panel and waits for `/api/health`.

## 2. Configuration (`/opt/minepanel/.env`)

| Key | Purpose |
| --- | --- |
| `ADMIN_PASSWORD` | Initial admin password (can be changed in **Settings & Access**) |
| `PANEL_SESSION_SECRET` | Cookie signing key (keep secret) |
| `PANEL_DATA` | Data directory |
| `PANEL_PUBLIC_URL` | Public URL of the panel. Must be `https://…` for the login mod |
| `COOKIE_SECURE` | `true` when served over HTTPS |
| `PANEL_BIND_IP` / `PANEL_PORT` | Where the dashboard listens on the host |
| `GAME_BIND_IP` | Host address game/SFTP ports are published on |
| `PUBLIC_GAME_HOST` | Join address shown to players (blank = host of `PANEL_PUBLIC_URL`) |
| `CLOUDFLARED_TUNNEL_ID` / `CLOUDFLARED_DIRECTORY` | Optional Cloudflare Tunnel (see below) |
| `METRICS_COLLECTOR` | `1` enables the Monitoring tab sampler |
| `BACKUP_SCHEDULER` | `1` enables scheduled backups |
| `UPLOAD_MAX_MB`, `RESTORE_MAX_GB` | Upload / restore limits |
| `MC_IMAGE_JAVA*`, `SFTP_IMAGE` | Container images (pin digests for production) |

Apply changes with `sudo systemctl restart minepanel` (or `docker compose up -d manager` in the app directory).

## 3. HTTPS (required for the login mod)

The in-game login mod talks to the panel's `/api/auth/*` endpoints and requires an HTTPS origin. Pick one:

### Option A — Cloudflare Tunnel (no open inbound ports)

```bash
# On the host, as the user that will own the tunnel files
sudo mkdir -p /etc/cloudflared && sudo chown "$USER" /etc/cloudflared
docker run --rm -it -v /etc/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:latest tunnel login
docker run --rm -it -v /etc/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:latest tunnel create minepanel
docker run --rm -it -v /etc/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:latest tunnel route dns minepanel panel.example.com
```

Create `/etc/cloudflared/minepanel-config.yml`:

```yaml
tunnel: <TUNNEL_ID>
credentials-file: /etc/cloudflared/tunnel.json
ingress:
  - hostname: panel.example.com
    service: http://127.0.0.1:8080
  - service: http_status:404
```

Then set in `.env`: `CLOUDFLARED_TUNNEL_ID=<TUNNEL_ID>`, `CLOUDFLARED_DIRECTORY=/etc/cloudflared`, `PANEL_PUBLIC_URL=https://panel.example.com`, `COOKIE_SECURE=true`, and re-run the installer (or `sudo systemctl restart minepanel`) — the service automatically includes `compose.cloudflare.yaml` when a tunnel ID is set.

> Cloudflare Tunnel only carries HTTP(S). Minecraft (TCP), voice chat (UDP) and SFTP still connect directly to the host's IP / forwarded ports. Cloudflare's free plan limits request bodies to 100 MB — use SFTP for larger uploads.

### Option B — Caddy reverse proxy (ports 80/443 open)

Install with `--bind 127.0.0.1 --port 8000 --domain panel.example.com`, edit `deploy/Caddyfile` to your hostname, then:

```bash
sudo docker run -d --name minepanel-https --restart unless-stopped --network host \
  -v /opt/minepanel/deploy/Caddyfile:/etc/caddy/Caddyfile:ro \
  -v minepanel-caddy-data:/data -v minepanel-caddy-config:/config caddy:2
```

## 4. Ports to open / forward

| Purpose | Protocol | Default |
| --- | --- | --- |
| Dashboard (if not behind a proxy/tunnel) | TCP | 8080 |
| Minecraft Java | TCP | 25565 (one per server) |
| Simple Voice Chat | UDP | 24454 |
| Bedrock / Geyser | UDP | 19132 |
| SFTP per server | TCP | 2022+ |

Only ports you add to a server are published. If the host is a VM behind NAT, forward the same ports from the hypervisor/router.

## 5. Updating

```bash
curl -fsSL https://github.com/elpena/minepanel/releases/latest/download/install.sh | sudo bash
```

Update mode is automatic when an installation is found. It keeps `.env` and data, writes backups to `<data>/upgrade-backups/` (last 5 kept), merges new `.env` keys, refreshes login-mod adapters and recreates only the `minepanel` container. Game servers keep running.

### Rollback

```bash
cd /opt/minepanel
sudo tar -xzf /srv/minepanel/upgrade-backups/app-<old-version>-<stamp>.tar.gz -C /opt/minepanel
sudo systemctl stop minepanel
sudo cp /srv/minepanel/upgrade-backups/panel-<old-version>-<stamp>.sqlite /srv/minepanel/panel.sqlite
sudo docker compose --profile build build manager gateway && sudo systemctl start minepanel
```

## 6. Uninstall

```bash
sudo systemctl disable --now minepanel
sudo rm /etc/systemd/system/minepanel.service && sudo systemctl daemon-reload
# Remove game servers (containers + networks) created by MinePanel
sudo docker ps -aq --filter label=dev.minepanel.server | xargs -r sudo docker rm -f
sudo docker network ls -q --filter label=dev.minepanel.server | xargs -r sudo docker network rm
sudo docker rm -f minepanel minepanel-tunnel 2>/dev/null
sudo rm -rf /opt/minepanel          # app
# sudo rm -rf /srv/minepanel        # data: worlds, backups, database (irreversible!)
```

## 7. Troubleshooting

| Symptom | Check |
| --- | --- |
| Dashboard unreachable | `systemctl status minepanel`, `docker logs minepanel`, firewall / port forward for `PANEL_PORT` |
| "Mod authentication requires PANEL_PUBLIC_URL to be an HTTPS origin" | Configure HTTPS (section 3) and set `PANEL_PUBLIC_URL=https://…` |
| Login cookie not kept | `COOKIE_SECURE=true` requires HTTPS; set `false` for plain-HTTP LAN use |
| Server stuck in `error: provisioning` | **Diagnostics** page, `docker logs mp-<id>-game`, then **Retry** |
| Disk filling up | **Diagnostics → Storage watchdog**, prune Docker caches, reduce backup retention |
| Monitoring shows no tick latency | Requires MC 1.20.3+ (`/tick query`) or Paper (`/mspt`); CPU/RAM/disk/network work on all versions |
