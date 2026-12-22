# Changelog

## v0.3.2

- **Live Map & Player Quick Actions (`Manage → Map`):**
  - Shaded terrain map viewer (`GET /api/servers/{sid}/map/terrain.png`) with `minepanel-map` Fabric/Quilt `1.21.1` & Paper `1.20.1+` server-side scanner sources (`map-mod/`, `map-mod-paper/`).
  - Live player positions, 7-day coordinate history with automatic & manual purge, **clamped edge markers** for out-of-bounds players, **`Zoom to player`**, and **`−` / `＋` / `Reset`** zoom controls.
  - **Bed / respawn locations** (`🛏️`) read directly from player NBT (`SpawnX`/`SpawnY`/`SpawnZ`) shown on the map and player list.
  - **Quick actions:** searchable **Give item** picker with icons, interactive **Teleport (`tp`)** to player or coordinates, and **Kick**.
- **MinePanel CLI (`/usr/local/bin/minepanel`, `scripts/minepanel-cli.py`):**
  - `minepanel admin passwd reset`
  - `minepanel user passwd change <username>`
  - `minepanel server list` / `start` / `stop` / `restart`
- **File content search (`Manage → Files`):** recursive text search across server config/log files (`GET /api/servers/{sid}/files/search`).
- **Console command & player autocompletion:** custom themed dropdown with `↑`/`↓`, `Tab` (keeps focus), and online/registered player completion.
- **Multi-user panel accounts & RBAC:** `panel_users` storage and `GET/POST/PUT/DELETE /api/users` with scoped permissions & server allowlists.
- **Server Experience Templates:** *Survival + Voice*, *Industrial / Tech*, *Horror*, *Psychological / Atmospheric*, and *Vanilla+* presets in **Create server**.
- **Per-server card personalization & search:** live-editable `tags`, `card_color` (tinted fill + auto-contrast text/buttons), `tag_color`, engine icons, descriptive port labels, and live server search bar.
- **UI & Branding:** custom logo/favicon, **Settings & Access ▾** cascade menu with separate **Connection info** and **Theme & Appearance** pages, background image upload, and Liquid Glass opacity/tint/glow fixes.

## v0.3.1

- **Force stop (`kill`) action** next to **Stop (game)** for immediately stopping unresponsive game containers.
- **In-place Overview updates:** no longer flashes/rebuilds the whole `Manage` card every 7 seconds; quick follow-up polls (`1.5s` / `3.5s`) after server actions.
- **Inline login error handling:** clear error messages inside the sign-in card for `401`, `403` origin mismatch, `429` rate limit, and `COOKIE_SECURE=true` over plain HTTP.
- **Interactive graph hover tooltips:** mouse-following tooltip bubble and crosshair on all **Monitoring** charts.
- **Themes & customization:** **Liquid Glass** theme, **High contrast** mode for Light/Dark/Glass, dark `<select>` dropdown fixes, smooth section/page transitions, and color pickers for **Main accent**, **Background** (with automatic readable text contrast), **Text**, and **Card / glass surface tint**.
- **Interactive migration script** (`scripts/migrate.sh`) with custom `PANEL_PORT`, NAT/bridged network prompts, and Cloudflare Tunnel migration/setup.

## v0.3.0

- **Monitoring tab** under *Manage*: live and 30-minute history graphs for CPU, RAM, disk capacity & block I/O, network RX/TX, tick/frame latency (MSPT, P95/P99, TPS) and ticket/ping latency (`GET /api/servers/{id}/metrics`).
- Persistent RCON connection for telemetry (no console spam) and Server List Ping probes.
- Auth ticket latency instrumentation for `/api/auth/*`.
- **Installer / updater** (`install.sh`) published with every release; release assets include prebuilt login-mod adapters and checksums.
- Generic deployment defaults (`PUBLIC_GAME_HOST` falls back to the panel hostname; templated systemd unit).

## v0.2.0

- Dashboard redesign (top bar, tabs, light/dark theme).
- Multi-version login-mod matrix (Paper, Sponge API 11–17, Fabric/Quilt, Forge, NeoForge; MC 1.20.1 → 1.21.x).
- Mod library with JAR inspection and cascading compatible-mod selector.
- Player Pack `.zip` with matching client loader installer; public `/join.html`.
- Live Minecraft/loader version feed, storage watchdog, inline player editing (username/UUID/email/password).

## v0.1.0

- Initial release: Docker provisioning, isolated networks, edge gateway with IP rules, SFTP, backups, systemd service.
