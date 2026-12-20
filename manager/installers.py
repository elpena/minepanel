"""Download, cache, and document matching client mod-engine installers per server."""
from __future__ import annotations

import logging
import re
import secrets
import urllib.request
import zipfile
from pathlib import Path

SAFE_INSTALLER_RE = re.compile(r'^[A-Za-z0-9._+-]+\.jar$')


class ClientInstallerCache:
    def __init__(self, root: Path, catalog, version_feed):
        self.dir = Path(root) / 'installers'
        self.dir.mkdir(parents=True, exist_ok=True)
        self.catalog = catalog
        self.version_feed = version_feed

    def resolve(self, spec: dict, has_client_mods: bool = False, allow_network: bool = False) -> dict | None:
        engine = (spec.get('engine') or 'VANILLA').upper()
        mc = (spec.get('version') or '1.21.1').strip()
        ev = (spec.get('engine_version') or '').strip()

        if engine == 'VANILLA':
            return None
        if engine in {'PAPER', 'SPONGEVANILLA'}:
            if not spec.get('require_mod') and not has_client_mods:
                return None
            client_loader = 'FABRIC'
            ev = ''
        elif engine in {'FABRIC', 'QUILT', 'FORGE', 'NEOFORGE'}:
            client_loader = engine
        else:
            return None

        feed = self.version_feed.get_catalog() if allow_network else self.version_feed.peek_cached()

        loader_ver = ''
        filename = ''
        url = ''
        label = ''

        if client_loader == 'FABRIC':
            inst = (feed.get('installers') or {}).get('FABRIC') or {
                'version': '1.1.2',
                'url': 'https://maven.fabricmc.net/net/fabricmc/fabric-installer/1.1.2/fabric-installer-1.1.2.jar',
            }
            loader_ver = ev
            if not loader_ver:
                try:
                    loader_ver = str(self.catalog.resolve('FABRIC', mc).get('loader_version') or '')
                except ValueError:
                    loader_ver = ''
            if not loader_ver:
                loader_ver = str(((feed.get('recommended_builds') or {}).get('FABRIC') or {}).get('*', '0.20.1'))
            filename = f"fabric-installer-{inst['version']}.jar"
            url = str(inst['url'])
            label = f"Fabric Installer ({mc} · Loader {loader_ver})"

        elif client_loader == 'QUILT':
            inst = (feed.get('installers') or {}).get('QUILT') or {
                'version': '0.15.1',
                'url': 'https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer/0.15.1/quilt-installer-0.15.1.jar',
            }
            loader_ver = ev or 'latest'
            filename = f"quilt-installer-{inst['version']}.jar"
            url = str(inst['url'])
            label = f"Quilt Installer ({mc})"

        elif client_loader == 'FORGE':
            fver = ev[len(mc) + 1:] if ev.startswith(mc + '-') else ev
            if not fver:
                fver = str(((feed.get('recommended_builds') or {}).get('FORGE') or {}).get(mc, ''))
            if not fver:
                try:
                    fver = str(self.catalog.resolve('FORGE', mc).get('loader_version') or '')
                except ValueError:
                    fver = ''
            loader_ver = fver
            if fver:
                filename = f"forge-{mc}-{fver}-installer.jar"
                url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{mc}-{fver}/{filename}"
                label = f"Forge {mc}-{fver} Installer"
            else:
                filename = f"forge-{mc}-installer.jar"
                url = ''
                label = f"Forge Installer ({mc})"

        elif client_loader == 'NEOFORGE':
            nfver = ev
            if not nfver:
                nfver = str(((feed.get('recommended_builds') or {}).get('NEOFORGE') or {}).get(mc, ''))
            if not nfver:
                try:
                    nfver = str(self.catalog.resolve('NEOFORGE', mc).get('loader_version') or '')
                except ValueError:
                    nfver = ''
            loader_ver = nfver
            if nfver:
                filename = f"neoforge-{nfver}-installer.jar"
                url = f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{nfver}/{filename}"
                label = f"NeoForge {nfver} Installer ({mc})"
            else:
                filename = f"neoforge-{mc}-installer.jar"
                url = ''
                label = f"NeoForge Installer ({mc})"

        if not filename or not SAFE_INSTALLER_RE.fullmatch(filename):
            return None

        return {
            'client_loader': client_loader,
            'mc_version': mc,
            'loader_version': loader_ver,
            'filename': filename,
            'url': url,
            'label': label,
        }

    def ensure_cached(self, meta: dict | None) -> Path | None:
        if not meta:
            return None
        dst = self.dir / meta['filename']
        if dst.is_file() and dst.stat().st_size > 0:
            return dst
        url = meta.get('url') or ''
        if not url:
            return None
        tmp = self.dir / f'.dl-{secrets.token_hex(6)}.jar'
        limit = 64 * 1024**2
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'MinePanel/0.2.0'})
            with urllib.request.urlopen(req, timeout=25) as resp, tmp.open('wb') as out_f:
                total = 0
                while chunk := resp.read(65536):
                    total += len(chunk)
                    if total > limit:
                        raise ValueError('Installer archive exceeds 64 MiB safety limit')
                    out_f.write(chunk)
            if not zipfile.is_zipfile(tmp):
                raise ValueError('Downloaded installer is not a valid JAR archive')
            tmp.replace(dst)
            return dst
        except Exception as err:
            logging.warning('Failed to cache installer %s: %s', meta.get('filename'), type(err).__name__)
            tmp.unlink(missing_ok=True)
            return None

    def build_readme(
        self,
        server_name: str,
        address: str,
        spec: dict,
        installer_meta: dict | None,
        mod_filenames: list[str],
    ) -> str:
        mc = spec.get('version', '1.21.1')
        lines = [
            f"MinePanel Player Pack — {server_name}",
            "=" * (23 + len(server_name)),
            f"Server Address : {address}",
            f"Minecraft      : {mc}",
        ]
        if installer_meta:
            lver = installer_meta.get('loader_version') or 'recommended'
            lines.append(f"Client Engine  : {installer_meta['client_loader']} ({lver})")
        lines.append("")
        lines.append("STEP 1 — Install the Minecraft Mod Engine")
        lines.append("-----------------------------------------")
        if installer_meta:
            lines.append(f"1. Run installer/{installer_meta['filename']} (requires Java installed).")
            if installer_meta['client_loader'] in {'FABRIC', 'QUILT'}:
                lver = installer_meta.get('loader_version') or 'latest'
                lines.append(
                    f"2. In the installer window, select Minecraft Version '{mc}' "
                    f"and Loader Version '{lver}', keep 'Create profile' checked, and click Install."
                )
            else:
                lines.append("2. Select 'Install client' and click OK.")
        else:
            lines.append(f"Install the matching client mod loader for {spec.get('engine', '')} {mc}.")
        lines.append("")
        lines.append("STEP 2 — Install Client Mods (Do NOT copy installer JAR here)")
        lines.append("------------------------------------------------------------")
        lines.append("Copy all .jar files inside the mods/ folder of this zip into your .minecraft/mods folder:")
        lines.append("  - Windows : %APPDATA%\\.minecraft\\mods")
        lines.append("  - macOS   : ~/Library/Application Support/minecraft/mods")
        lines.append("  - Linux   : ~/.minecraft/mods")
        lines.append("")
        lines.append("Included mods:")
        for fname in mod_filenames:
            lines.append(f"  * mods/{fname}")
        lines.append("")
        lines.append("STEP 3 — Launch & Sign In")
        lines.append("-------------------------")
        lines.append("1. Open the official Minecraft Launcher and choose the newly installed mod profile.")
        lines.append(f"2. Go to Multiplayer -> Add Server / Direct Connection -> {address}")
        if spec.get('require_mod'):
            lines.append(
                "3. When prompted in-game, enter the Server Email and Server Password assigned by your administrator "
                "(never your Microsoft account password)."
            )
        else:
            lines.append("3. Join the server (your Minecraft username must be whitelisted).")
        lines.append("")
        return "\n".join(lines)
