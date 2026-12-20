# Changelog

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
