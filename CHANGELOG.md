# Changelog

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
