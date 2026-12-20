# Using MinePanel

## Create a server

1. **Servers → + Create server**.
2. Pick the **Engine** (Vanilla, Paper, Fabric, Quilt, Forge, NeoForge, SpongeVanilla) and **Minecraft version** from the live list (or type one, e.g. `1.21.1`). The **Engine / loader build** field is optional — leave blank for the recommended build, or enter e.g. Fabric `0.16.10`, Forge `52.0.45`, NeoForge `21.1.77`, Paper build `130`.
3. Set **RAM** (MiB), **CPU cores**, and storage: *Dynamic* (grows on the host disk) or *Fixed capacity* (dedicated ext4 volume of N GiB).
4. **Published ports**: TCP `25565` for Java; add UDP `24454` for Simple Voice Chat.
5. **Players & Authentication**: tick *Require MinePanel login mod* to prompt players for email + password in-game, and add players (username, email, password ≥ 12 chars; UUID is resolved automatically).
6. Select compatible mods from the **Mod library** checkbox list, then **Create**.

## Mods

- **Mod library** (top bar): upload `.jar` files once; MinePanel reads loader metadata and supported versions. Edit the engines / versions / side (client, server, both) if needed.
- On a server, **Manage → Mods** attaches or detaches library mods. Server-side jars are copied into `mods/` or `plugins/`.
- **Files** tab or **SFTP** for anything else (configs, datapacks, large modpacks).

## Players and the login mod

- **Manage → Players**: add, edit (username, UUID, email, password) or remove players at any time; the whitelist reloads live.
- Share `https://<panel>/join.html` or the **Download Player Pack (.zip)** button. The pack contains the matching loader installer and all client mods plus `HOW-TO-INSTALL.txt`.
- Players run the installer, copy `mods/*.jar` into `.minecraft/mods`, join, and enter their email + password when prompted.

## Monitoring

**Manage → Monitoring** shows live (3 s) graphs with 5 / 15 / 30 minute windows:

| Graph | Meaning |
| --- | --- |
| CPU | % of the server's allocated cores (plus cores used and throttled periods) |
| RAM | Container working set vs. the memory limit |
| Disk | World size vs. capacity (fixed volume or host disk) and block read/write rate |
| Network | RX/TX bytes per second and totals |
| Tick & frame latency | Average tick time (MSPT), P95/P99 spikes, TPS — 50 ms is the 20 TPS budget |
| Ticket & ping latency | Server List Ping / RCON round-trip and login-mod ticket verification time |

Telemetry uses one persistent RCON connection per server, so the console is not flooded.

## Backups

**Manage → Backups**: back up now (online, using `save-off` / `save-all flush`), restore, download, delete. Set an automatic interval and retention under **Settings** of each server, or defaults in **Settings & Access**.

## Access rules

**Manage → Access** (per server) and **Settings & Access → Global network access**: allow/deny IPv4/IPv6 addresses, CIDRs and ranges. Deny wins; an empty server allow list inherits the global allow list. Connections are logged in **Diagnostics**.
