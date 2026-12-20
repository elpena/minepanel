# Releasing

Every GitHub release contains four assets:

| Asset | Content |
| --- | --- |
| `install.sh` | Installer **and** updater, pinned to that release's tag |
| `minepanel-<tag>.tar.gz` | Application source (`git archive` of the tag) |
| `minepanel-auth-artifacts-<tag>.tar.gz` | Prebuilt login-mod adapters (`catalog.json` + `jars/`) |
| `SHA256SUMS` | Checksums verified by the installer |

`https://github.com/elpena/minepanel/releases/latest/download/install.sh` always points at the newest release, so the same one-liner installs fresh or updates an existing host.

## Cutting a release

1. Update `manager/__init__.py` (`__version__`) and `CHANGELOG.md`, commit.
2. Make sure the login-mod adapters are current: `bash deploy/build-auth.sh` (writes to `$PANEL_DATA/artifacts`).
3. Run the tests: `bash deploy/dev-test.sh`.
4. Publish (requires an authenticated `gh`):

   ```bash
   PANEL_DATA=/srv/minepanel bash scripts/make-release.sh v0.3.1 --notes-file notes.md
   ```

The script verifies the version and a clean tree, builds `dist/`, tags, pushes the tag and creates the GitHub release.

## Updater compatibility rules

- Never rename or remove keys in `.env.example` without a migration — the updater only *adds* missing keys.
- `deploy/minepanel.service` is a template (`@INSTALL_DIR@`, `@DATA_DIR@`, `@COMPOSE_FILES@`, `@SERVICES@`); the updater re-renders it on every run.
- Database migrations must be idempotent and run at manager start-up.
- Game containers must keep running across a panel update (only `minepanel` / `minepanel-tunnel` are recreated).
