"""Live upstream Minecraft version & loader build discovery with TTL caching."""
import json
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CACHE_TTL = 1800  # 30 minutes

ENGINE_BUILD_EXAMPLES = {
    'VANILLA': {
        'label': 'Server build',
        'placeholder': 'Not used for Vanilla (leave empty)',
        'example': '',
        'required': False,
        'hint': 'Vanilla uses the official Mojang server JAR for the selected Minecraft version.',
    },
    'PAPER': {
        'label': 'Paper build number',
        'placeholder': 'Optional: latest (e.g. 130)',
        'example': '130',
        'required': False,
        'hint': 'Leave empty for the latest stable Paper build, or enter a PaperMC build number such as 130.',
    },
    'FABRIC': {
        'label': 'Fabric Loader version',
        'placeholder': 'Optional: latest (e.g. 0.20.1)',
        'example': '0.20.1',
        'required': False,
        'hint': 'Leave empty for the latest stable Fabric Loader, or enter a loader version such as 0.20.1.',
    },
    'QUILT': {
        'label': 'Quilt Loader version',
        'placeholder': 'Optional: latest (e.g. 0.28.1)',
        'example': '0.28.1',
        'required': False,
        'hint': 'Leave empty for the latest Quilt Loader, or enter a version such as 0.28.1.',
    },
    'FORGE': {
        'label': 'Forge build version',
        'placeholder': 'Optional: recommended (e.g. 52.1.0 or 47.4.28)',
        'example': '52.1.0',
        'required': False,
        'hint': 'Leave empty for recommended/latest Forge, or enter the Forge version only (e.g. 52.1.0 for 1.21.1, 47.4.28 for 1.20.1 — without the MC prefix).',
    },
    'NEOFORGE': {
        'label': 'NeoForge build version',
        'placeholder': 'Optional: latest (e.g. 21.1.268)',
        'example': '21.1.268',
        'required': False,
        'hint': 'Leave empty for the latest NeoForge release, or enter an explicit build such as 21.1.268.',
    },
    'SPONGEVANILLA': {
        'label': 'SpongeVanilla distribution version (Required)',
        'placeholder': 'Required: e.g. 1.21.1-12.0.3',
        'example': '1.21.1-12.0.3',
        'required': True,
        'hint': 'Required for Sponge: enter <mc>-<api_version> such as 1.21.1-12.0.3 or 1.21.4-14.0.0.',
    },
}


def _ver_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for seg in v.split('.'):
        if not seg.isdigit():
            return ()
        parts.append(int(seg))
    return tuple(parts)


def recommended_java_for_mc(mc: str) -> int:
    t = _ver_tuple(mc)
    if not t:
        return 21
    if t[0] >= 26:
        return 25
    if t[0] == 1:
        if t >= (1, 20, 5):
            return 21
        if t >= (1, 18):
            return 17
        if t >= (1, 17):
            return 17
        return 8
    return 21


def _fetch_json(url: str, timeout: float = 6.0):
    req = urllib.request.Request(url, headers={'User-Agent': 'MinePanel/0.2.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


class VersionFeed:
    def __init__(self, root: Path):
        self.cache_file = Path(root) / 'versions-cache.json'
        self._lock = threading.Lock()
        self._mem: dict | None = None
        self._mem_ts = 0.0

    def peek_cached(self) -> dict:
        with self._lock:
            if self._mem:
                return self._mem
            if self.cache_file.is_file():
                try:
                    cached = json.loads(self.cache_file.read_text())
                    self._mem = cached
                    self._mem_ts = float(cached.get('fetched_at', 0))
                    return cached
                except Exception:
                    pass
        return {}

    def get_catalog(self, force_refresh: bool = False) -> dict:
        now = time.time()
        with self._lock:
            if not force_refresh and self._mem and (now - self._mem_ts) < CACHE_TTL:
                return self._mem
            if not force_refresh and self.cache_file.is_file():
                try:
                    cached = json.loads(self.cache_file.read_text())
                    if now - float(cached.get('fetched_at', 0)) < CACHE_TTL:
                        self._mem = cached
                        self._mem_ts = now
                        return cached
                except Exception:
                    pass

        data = self._refresh_upstream()
        with self._lock:
            self._mem = data
            self._mem_ts = time.time()
            try:
                self.cache_file.write_text(json.dumps(data))
            except OSError:
                pass
        return data

    def _refresh_upstream(self) -> dict:
        releases: list[dict] = []
        latest_release = '1.21.4'
        try:
            manifest = _fetch_json('https://piston-meta.mojang.com/mc/game/version_manifest_v2.json')
            latest_release = (manifest.get('latest') or {}).get('release') or latest_release
            for item in manifest.get('versions') or []:
                if item.get('type') != 'release':
                    continue
                vid = item.get('id', '')
                vt = _ver_tuple(vid)
                # Include modern & classic Java releases >= 1.12
                if not vt or (vt[0] == 1 and len(vt) >= 2 and vt[1] < 12):
                    continue
                releases.append({
                    'id': vid,
                    'released': (item.get('releaseTime') or '')[:10],
                    'java': recommended_java_for_mc(vid),
                })
        except Exception:
            # Offline fallback list
            for vid in ('26.4', '1.21.11', '1.21.4', '1.21.3', '1.21.1', '1.20.6', '1.20.4', '1.20.1'):
                releases.append({'id': vid, 'released': '', 'java': recommended_java_for_mc(vid)})

        # Paper supported MC versions
        paper_versions: list[str] = []
        try:
            p_proj = _fetch_json('https://api.papermc.io/v2/projects/paper')
            paper_versions = list(reversed(p_proj.get('versions') or []))
        except Exception:
            pass

        # Fabric stable game versions & latest loader
        fabric_versions: list[str] = []
        fabric_loader_latest = '0.20.1'
        try:
            f_games = _fetch_json('https://meta.fabricmc.net/v2/versions/game')
            fabric_versions = [g['version'] for g in f_games if g.get('stable') and _ver_tuple(g.get('version', ''))]
            f_loaders = _fetch_json('https://meta.fabricmc.net/v2/versions/loader')
            stable_loaders = [l['version'] for l in f_loaders if l.get('stable')]
            if stable_loaders:
                fabric_loader_latest = stable_loaders[0]
        except Exception:
            pass

        # Forge recommended / latest builds per MC version
        forge_builds: dict[str, str] = {}
        try:
            promos = (_fetch_json('https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json').get('promos') or {})
            for key, build in promos.items():
                if '-' not in key:
                    continue
                mc_v, tag = key.rsplit('-', 1)
                if not _ver_tuple(mc_v):
                    continue
                if tag == 'recommended' or (tag == 'latest' and mc_v not in forge_builds):
                    forge_builds[mc_v] = str(build)
        except Exception:
            pass

        # SpongeVanilla recommended distribution versions per MC version
        sponge_builds: dict[str, str] = {}
        try:
            sv = _fetch_json('https://dl-api.spongepowered.org/v2/groups/org.spongepowered/artifacts/spongevanilla/versions?recommended=true&limit=60')
            for ver_key in (sv.get('artifacts') or {}).keys():
                m = re.fullmatch(r'(\d+\.\d+(?:\.\d+)?)-(\d+)\.\d+\.\d+.*', ver_key)
                if m:
                    mc_v = m.group(1)
                    sponge_builds.setdefault(mc_v, ver_key)
        except Exception:
            pass

        # NeoForge stable versions mapped to MC versions
        neoforge_builds: dict[str, str] = {}
        try:
            nf_req = urllib.request.Request(
                'https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml',
                headers={'User-Agent': 'MinePanel/0.2.0'},
            )
            with urllib.request.urlopen(nf_req, timeout=6.0) as resp:
                nf_xml = ET.fromstring(resp.read())
            for vel in nf_xml.findall('.//versions/version'):
                nv = (vel.text or '').strip()
                if not nv or '-' in nv:
                    continue
                segs = nv.split('.')
                if len(segs) < 3 or not all(s.isdigit() for s in segs):
                    continue
                maj, minor = int(segs[0]), int(segs[1])
                if maj in (20, 21):
                    mc_v = f'1.{maj}' if minor == 0 else f'1.{maj}.{minor}'
                elif maj >= 26:
                    patch = int(segs[2]) if len(segs) >= 4 else 0
                    mc_v = f'{maj}.{minor}' if patch == 0 else f'{maj}.{minor}.{patch}'
                else:
                    continue
                neoforge_builds[mc_v] = nv
        except Exception:
            pass

        # Fabric & Quilt client installers
        fabric_installer = {
            'version': '1.1.2',
            'url': 'https://maven.fabricmc.net/net/fabricmc/fabric-installer/1.1.2/fabric-installer-1.1.2.jar',
        }
        try:
            fi_list = _fetch_json('https://meta.fabricmc.net/v2/versions/installer')
            for item in fi_list:
                if item.get('stable') and item.get('url') and item.get('version'):
                    fabric_installer = {'version': str(item['version']), 'url': str(item['url'])}
                    break
        except Exception:
            pass

        quilt_installer = {
            'version': '0.15.1',
            'url': 'https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer/0.15.1/quilt-installer-0.15.1.jar',
        }
        try:
            q_req = urllib.request.Request(
                'https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer/maven-metadata.xml',
                headers={'User-Agent': 'MinePanel/0.2.0'},
            )
            with urllib.request.urlopen(q_req, timeout=6.0) as resp:
                q_xml = ET.fromstring(resp.read())
            qv = (q_xml.findtext('.//release') or '').strip()
            if not qv:
                q_vers = [el.text.strip() for el in q_xml.findall('.//version') if el.text]
                if q_vers:
                    qv = q_vers[-1]
            if qv:
                quilt_installer = {
                    'version': qv,
                    'url': f'https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer/{qv}/quilt-installer-{qv}.jar',
                }
        except Exception:
            pass

        examples = {k: dict(v) for k, v in ENGINE_BUILD_EXAMPLES.items()}
        examples['FABRIC']['example'] = fabric_loader_latest
        examples['FABRIC']['placeholder'] = f'Optional: latest (e.g. {fabric_loader_latest})'

        return {
            'fetched_at': time.time(),
            'latest_release': latest_release,
            'releases': releases,
            'by_engine': {
                'PAPER': paper_versions,
                'FABRIC': fabric_versions,
                'QUILT': fabric_versions,
                'FORGE': sorted(forge_builds.keys(), key=_ver_tuple, reverse=True),
                'NEOFORGE': sorted(neoforge_builds.keys(), key=_ver_tuple, reverse=True),
                'SPONGEVANILLA': sorted(sponge_builds.keys(), key=_ver_tuple, reverse=True),
            },
            'recommended_builds': {
                'FABRIC': {'*': fabric_loader_latest},
                'FORGE': forge_builds,
                'NEOFORGE': neoforge_builds,
                'SPONGEVANILLA': sponge_builds,
            },
            'installers': {
                'FABRIC': fabric_installer,
                'QUILT': quilt_installer,
            },
            'engine_examples': examples,
        }
