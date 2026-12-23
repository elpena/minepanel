<p align="center">
  <img src="manager/static/logo.png" alt="MinePanel logo" width="140">
</p>

<h1 align="center">MinePanel</h1>

A self-hosted control panel for **Minecraft Java servers on Docker** — create isolated Vanilla, Paper, Fabric, Quilt, Forge, NeoForge and SpongeVanilla servers from a web dashboard, manage mods and players, monitor performance, and protect your servers with an in-game **email + password login mod**.

![version](https://img.shields.io/github/v/release/elpena/minepanel?label=release) ![platform](https://img.shields.io/badge/platform-Linux%20%2B%20Docker-blue)

---

## UI Showroom

### In-Game Authentication Mod
Players are prompted for their server-scoped email and password directly inside Minecraft before entering the world. Unauthenticated or unmodified clients are disconnected automatically.
![In-game authentication mod](docs/images/auth-mod.jpg)

### Servers Dashboard (Dark Theme)
![Servers dashboard](docs/images/servers.png)

### Liquid Glass Theme & Custom Wallpaper
![Liquid Glass theme](docs/images/liquid-glass.jpg)

### Live Monitoring (CPU, RAM, Disk, Network, Tick & Ticket Latency)
![Live monitoring graphs](docs/images/monitoring.jpg)

### Create Server Dialog
![Create server dialog](docs/images/create-server.jpg)

### Players & Whitelist Management
![Players management](docs/images/players.png)

### Built-in File Manager
![File manager](docs/images/files.jpg)

---

## Features

| Area | What you get |
| --- | --- |
| **Server provisioning** | One container per server (`itzg/minecraft-server`), selectable engine + Minecraft version (live release feed) + loader build, Java 8/11/17/21/25, RAM and CPU limits, dynamic or fixed-size (ext4 loopback) storage. |
| **Isolation & networking** | Each server gets its own Docker bridge network and an edge gateway that publishes only the ports you choose (TCP/UDP), with allow/deny lists for IPs, CIDRs and ranges (`10.0.0.10-10.0.0.50`), globally or per server. |
| **Login mod** | Optional in-game email/password prompt (Fabric, Quilt, Forge, NeoForge, Paper, Sponge; MC 1.20.1 → 1.21.x). Players without the mod or without valid credentials are disconnected before entering the world. |
| **Mod library** | Upload a `.jar` once, MinePanel detects loader + versions, and offers it in a cascading checkbox menu for compatible servers. |
| **Player pack** | One-click `.zip` per server with the matching client loader installer + all client mods, plus a public `/join.html` page for players. |
| **Monitoring** | Live and 30-minute history graphs for CPU, RAM, disk capacity & block I/O, network RX/TX, tick/frame latency (MSPT, P95/P99, TPS) and ticket/ping latency. |
| **Operations** | RCON console, file manager (upload, edit, rename, extract), SFTP per server (key and/or password), online backups with schedule + retention, restore, storage watchdog, diagnostics, systemd boot service. |

## Requirements

- Linux host with **systemd** (Ubuntu 22.04/24.04 and Debian 12 tested), x86_64
- 2+ CPU cores, 4 GB+ RAM (plus whatever your Minecraft servers need), 20 GB+ disk
- Docker Engine + Compose v2 (the installer installs them if missing)
- Optional: a domain for HTTPS (required for the login mod), e.g. via Cloudflare Tunnel or Caddy

## Quick install

```bash
curl -fsSL https://github.com/elpena/minepanel/releases/latest/download/install.sh | sudo bash
```

The installer asks for an optional public HTTPS hostname, then prints the dashboard URL and the generated **admin password** (also saved to `/opt/minepanel/.admin-password`).

Non-interactive example:

```bash
curl -fsSL https://github.com/elpena/minepanel/releases/latest/download/install.sh \
  | sudo bash -s -- --yes --domain panel.example.com --port 8080
```

## Updating

Run the **same command** again. The installer detects the existing installation (via `/etc/systemd/system/minepanel.service` or `/opt/minepanel/.env`) and switches to update mode:

- keeps `.env`, all data, worlds and backups;
- snapshots the current app and database to `<data>/upgrade-backups/`;
- adds new settings from `.env.example` without changing existing values;
- refreshes the login-mod adapters, rebuilds the images and recreates only the panel container — **running Minecraft servers are not restarted**.

Install a specific version with `--version v0.3.0`.

## Documentation

- [Installation & configuration guide](docs/INSTALL.md) — options, HTTPS (Cloudflare Tunnel / Caddy), ports, updating, rollback, uninstall, troubleshooting
- [Using MinePanel](docs/USAGE.md) — creating servers, mods, players & login mod, monitoring, backups
- [Client integration checklist](docs/INTEGRATION.md)
- [Releasing](docs/RELEASING.md) — how release assets and the installer are produced
- [Changelog](CHANGELOG.md)

## Development

```bash
bash deploy/dev-test.sh      # pytest suite + JS syntax checks (in Docker)
bash deploy/redeploy.sh      # rebuild & restart the panel from this checkout
bash deploy/build-auth.sh    # compile login-mod adapters into $PANEL_DATA/artifacts
```

Project layout: `manager/` (FastAPI backend + static UI), `gateway/` (edge TCP/UDP proxy with IP rules), `auth/` (login mod sources for each loader), `deploy/` (systemd unit, helper scripts), `tests/`.


## Credits & Acknowledgments

MinePanel builds on the shoulders of many great open-source projects and communities:

- **[Docker](https://www.docker.com/)** & **[Docker Compose](https://docs.docker.com/compose/)** — containerization and isolated per-server networking.
- **[itzg/docker-minecraft-server](https://github.com/itzg/docker-minecraft-server)** — Minecraft Java server container image.
- **[PrismarineJS](https://github.com/PrismarineJS)** — **[mineflayer](https://github.com/PrismarineJS/mineflayer)** and **[prismarine-viewer](https://github.com/PrismarineJS/prismarine-viewer)** powering the optional 3D CCTV spectator view.
- **[Fabric](https://fabricmc.net/)** & **[Fabric API](https://github.com/FabricMC/fabric)** — lightweight modding toolchain.
- **[Quilt](https://quiltmc.org/)**, **[Minecraft Forge](https://files.minecraftforge.net/)**, **[NeoForge](https://neoforged.net/)**, **[PaperMC](https://papermc.io/)**, and **[SpongePowered / SpongeVanilla](https://www.spongepowered.org/)** — supported server engines and ecosystems.
- **[FastAPI](https://fastapi.tiangolo.com/)** & **[Uvicorn](https://www.uvicorn.org/)** — Python backend and ASGI server.
- **[Three.js](https://threejs.org/)** — WebGL 3D rendering in the browser.
- **[Simple Voice Chat](https://modrepo.de/minecraft/voicechat)** & **[BlueMap](https://bluemap.bluecolored.de/)** — optional server mods/integrations.
- **[Cloudflare Tunnel (`cloudflared`)](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)** — optional zero-config HTTPS tunneling.
