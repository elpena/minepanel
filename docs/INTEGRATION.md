# Host & Client Integration Checklist

Use this checklist when validating a new installation or a new Minecraft release with a desktop launcher. Replace `panel.example.com` with your `PANEL_PUBLIC_URL` host and `203.0.113.10` with your `PUBLIC_GAME_HOST`.

## Desktop client join & player pack

1. **Download the Player Pack (`.zip`)** from `https://panel.example.com/join.html` (no admin login) or the server card.
   - Run `installer/<engine-installer>.jar` to install the matching client loader (Fabric client for Fabric/Quilt/Paper/Sponge servers; Forge or NeoForge client for those servers), then copy `mods/*.jar` into `.minecraft/mods` (see `HOW-TO-INSTALL.txt`).
2. **Positive flow**
   - Launch Minecraft with a whitelisted account and connect to `203.0.113.10:25565`.
   - The MinePanel login screen shows `https://panel.example.com`, accepts the player's email and server password, and enters the world.
3. **Negative / fail-closed checks**
   - An unmodified client is disconnected before world entry.
   - A wrong password or non-whitelisted account is rejected; challenges are single-use.
   - On Paper, unauthenticated players stay in the auth lobby with movement, chat, commands, inventory and damage blocked until ticket redemption.

## Network & SFTP

- `sftp -P 2022 minecraft@203.0.113.10` works with the configured password or SSH key, both while the game runs and after **Stop (game)**.
- A temporary deny rule in **Settings & Access → Global network access** drops matching connections within ~2 seconds and appears as `deny` in **Diagnostics → Edge gateway connection logs**.

## Monitoring

- **Manage → Monitoring** shows non-zero CPU, RAM and disk values within a few seconds of opening; tick latency appears on MC 1.20.3+ / Paper.
- `docker logs mp-<id>-game` shows at most one `Thread RCON Client … started` line from the collector (persistent connection).
