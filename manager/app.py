import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import stat
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from itertools import islice
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.background import BackgroundTask

from . import __version__
from .catalog import Catalog
from .installers import ClientInstallerCache
from .library import ModLibrary, inspect_jar_bytes, mod_is_compatible, sanitize_jar_filename
from .metrics import MetricsCollector
from .middleware import BodyLimitMiddleware
from .models import BackupConfig, LibraryModUpdate, Player, PlayerUpdate, Rules, ServerModsUpdate, ServerSpec, ServerUpdate, StorageWatchdogConfig
from .runtime import Runtime, hash_sftp_password
from .security import RateLimiter, hash_password, open_directory, open_regular, safe_path, verify_password
from .store import Store
from .versions import VersionFeed

NAME_RE = re.compile(r'^[A-Za-z0-9_]{3,16}$')
SLOT_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
JAR_RE = re.compile(r'^[A-Za-z0-9._+-]+\.jar$')


class Credentials(BaseModel):
    password: str = Field(max_length=256)


class AdminPasswordChange(BaseModel):
    current: str = Field(max_length=256)
    new: str = Field(min_length=16, max_length=256)


class Login(BaseModel):
    server_id: str = Field(max_length=32)
    uuid: str = Field(max_length=36)
    challenge: str = Field(max_length=128)
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class Challenge(BaseModel):
    uuid: str = Field(max_length=36)


class Redeem(BaseModel):
    uuid: str = Field(max_length=36)
    challenge: str = Field(max_length=128)
    ticket: str = Field(max_length=128)


class ConsoleCommand(BaseModel):
    command: str = Field(min_length=1, max_length=512)


class RenameBody(BaseModel):
    source: str = Field(min_length=1, max_length=512)
    target: str = Field(min_length=1, max_length=512)


class TextBody(BaseModel):
    path: str = Field(min_length=1, max_length=512)
    content: str = Field(max_length=2 * 1024 * 1024)


class SlotCreate(BaseModel):
    name: str = Field(pattern=r'^[a-z0-9][a-z0-9-]{0,63}$')
    gb: int = Field(ge=2, le=10000)


def lookup_uuid(name: str) -> dict:
    if not NAME_RE.fullmatch(name):
        raise HTTPException(400, 'Invalid Minecraft username')
    urls = [
        f'https://api.mojang.com/users/profiles/minecraft/{name}',
        f'https://api.minecraftservices.com/minecraft/profile/lookup/name/{name}',
    ]
    last_error = None
    for url in urls:
        req = urllib.request.Request(url, headers={'User-Agent': f'MinePanel/{__version__}'})
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                raw = res.read().decode('utf-8')
                if not raw:
                    continue
                data = json.loads(raw)
                raw_id = data.get('id', '')
                if not raw_id:
                    continue
                return {'name': data.get('name', name), 'uuid': str(UUID(raw_id))}
        except urllib.error.HTTPError as err:
            if err.code in (204, 404):
                continue
            last_error = err
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            last_error = err
    if last_error is not None:
        raise HTTPException(502, 'Mojang profile lookup unavailable')
    raise HTTPException(404, f'Minecraft username "{name}" was not found')


def _chown_1000(path: Path) -> None:
    try:
        os.chown(path, 1000, 1000)
    except PermissionError:
        pass


def _mkdir_1000(path: Path, data_root: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    root_resolved = data_root.resolve()
    cur = path
    while cur != data_root and cur.resolve() != root_resolved:
        _chown_1000(cur)
        cur = cur.parent


def public_game_host() -> str:
    configured = os.getenv('PUBLIC_GAME_HOST', '').strip()
    if configured:
        return configured
    return urlsplit(os.getenv('PANEL_PUBLIC_URL', '')).hostname or 'localhost'


def _read_proc_meminfo() -> dict:
    total = available = swap_total = 0
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemTotal:'):
                total = int(line.split()[1]) * 1024
            elif line.startswith('MemAvailable:'):
                available = int(line.split()[1]) * 1024
            elif line.startswith('SwapTotal:'):
                swap_total = int(line.split()[1]) * 1024
    except OSError:
        pass
    return {'total_bytes': total, 'available_bytes': available, 'swap_total_bytes': swap_total}


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    try:
        for dirpath, _, filenames in os.walk(path, followlinks=False):
            for fname in filenames:
                fp = Path(dirpath) / fname
                try:
                    st = fp.lstat()
                    if stat.S_ISREG(st.st_mode):
                        total += st.st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def create_app(root=None, runtime=None):
    root = Path(root or os.getenv('PANEL_DATA', '/srv/minepanel')).resolve()
    store = Store(root)
    runtime = runtime or Runtime(root)
    runtime.global_rules = lambda: store.get_setting('global_rules', {'allow': [], 'deny': []})
    catalog = Catalog(root / 'artifacts')
    library = ModLibrary(root, store)
    version_feed = VersionFeed(root)
    installers = ClientInstallerCache(root, catalog, version_feed)
    metrics = MetricsCollector(root, store, runtime)

    scripts_dir = root / 'scripts'
    scripts_dir.mkdir(parents=True, exist_ok=True)
    for script_name in ('fixed-volume.sh', 'fixed-volume-remove.sh'):
        src_script = Path('/app/deploy') / script_name
        if src_script.is_file():
            dst_script = scripts_dir / script_name
            shutil.copyfile(src_script, dst_script)
            dst_script.chmod(0o700)

    admin_password = os.environ.get('ADMIN_PASSWORD', '')
    session_key = os.environ.get('PANEL_SESSION_SECRET', '')
    if len(admin_password) < 16 or len(session_key) < 32 or admin_password.startswith('replace-with-') or session_key.startswith('replace-with-'):
        raise RuntimeError('Set ADMIN_PASSWORD (16+ characters) and PANEL_SESSION_SECRET (32+)')
    env_admin_hash = hash_password(admin_password)
    dummy_hash = hash_password(secrets.token_urlsafe(24))
    limiter = RateLimiter()
    locks = {}
    locks_guard = threading.Lock()
    executor = ThreadPoolExecutor(max_workers=4)
    stop_scheduler = threading.Event()
    scheduler_thread = None

    def current_admin_hash() -> str:
        return store.get_setting('admin_hash') or env_admin_hash

    def session_hmac_key() -> bytes:
        epoch = int(store.get_setting('session_epoch', 0))
        return f'{session_key}:{epoch}'.encode()

    def issue_session_cookie(response: Response) -> None:
        value = f'{int(time.time())}.{secrets.token_hex(16)}'
        signature = hmac.new(session_hmac_key(), value.encode(), hashlib.sha256).hexdigest()
        response.set_cookie(
            'panel_session',
            value + '.' + signature,
            httponly=True,
            secure=os.getenv('COOKIE_SECURE', 'true').lower() == 'true',
            samesite='strict',
            max_age=28800,
        )

    def lock(sid):
        with locks_guard:
            return locks.setdefault(sid, threading.Lock())

    def get(sid):
        try:
            return store.get(sid)
        except KeyError:
            raise HTTPException(404, 'Server not found')

    def origin(request):
        supplied = request.headers.get('origin')
        configured = os.getenv('PANEL_PUBLIC_URL', '').rstrip('/')
        own = str(request.base_url).rstrip('/')
        if supplied not in {own, configured} or not supplied:
            raise HTTPException(403, 'A matching Origin header is required')

    def session(request: Request):
        value = request.cookies.get('panel_session', '')
        try:
            stamp, nonce, signature = value.split('.')
            expected = hmac.new(session_hmac_key(), f'{stamp}.{nonce}'.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature) or not 0 <= time.time() - int(stamp) < 28800:
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(401, 'Sign in required')
        if request.method not in {'GET', 'HEAD'}:
            origin(request)

    def server_auth(sid, request):
        row = get(sid)
        if not row['spec']['require_mod'] or not hmac.compare_digest(request.headers.get('x-server-key', ''), row['secret']):
            raise HTTPException(401, 'Invalid server credentials')
        return row

    def rate(request, prefix, limit=10):
        if not limiter.check((prefix, request.client.host if request.client else 'unknown'), limit):
            raise HTTPException(429, 'Too many requests; try again later')

    def resolve_client_modpack_sources(row) -> list[tuple[str, Path]]:
        """Return deduplicated (filename, host_path) pairs of client-installable JARs for a server."""
        sid = row['id']
        spec = row['spec']
        seen_names: set[str] = set()
        sources: list[tuple[str, Path]] = []

        if spec.get('require_mod'):
            try:
                for jar_name in catalog.client_jars(spec['engine'], spec['version']):
                    src = catalog.jars_dir / jar_name
                    if src.is_file() and jar_name not in seen_names:
                        seen_names.add(jar_name)
                        sources.append((jar_name, src))
            except ValueError:
                pass

        server_only_names: set[str] = set()
        for mid in (spec.get('library_mods') or []):
            try:
                mod = library.get(mid)
            except KeyError:
                continue
            if mod['side'] == 'server':
                server_only_names.add(mod['filename'])
                continue
            src = library.jar_path(mod)
            if src.is_file() and mod['filename'] not in seen_names:
                seen_names.add(mod['filename'])
                sources.append((mod['filename'], src))

        # Also include any additional regular .jar files uploaded directly into /data/mods/
        if spec.get('engine') not in {'VANILLA', 'PAPER', 'SPONGEVANILLA'}:
            try:
                mods_dir = safe_path(runtime.data_path(sid, spec), 'mods')
                if mods_dir.is_dir() and not mods_dir.is_symlink():
                    for child in sorted(mods_dir.iterdir(), key=lambda p: p.name):
                        if (
                            child.is_file()
                            and not child.is_symlink()
                            and JAR_RE.fullmatch(child.name)
                            and child.name not in seen_names
                            and child.name not in server_only_names
                        ):
                            seen_names.add(child.name)
                            sources.append((child.name, child))
            except Exception:
                pass

        return sources

    def validate_library_mods(mod_ids: list[str], engine: str, mc: str) -> list[dict]:
        if not mod_ids:
            return []
        if engine == 'VANILLA':
            raise HTTPException(400, 'Vanilla servers cannot load mods or plugins')
        resolved = []
        for mid in mod_ids:
            try:
                mod = library.get(mid)
            except KeyError:
                raise HTTPException(400, f'Library mod "{mid}" was not found')
            if not mod_is_compatible(mod, engine, mc):
                raise HTTPException(
                    400,
                    f'Mod "{mod["name"]}" is not compatible with {engine} {mc}',
                )
            if not library.jar_path(mod).is_file():
                raise HTTPException(400, f'Missing library JAR file for "{mod["name"]}"')
            resolved.append(mod)
        return resolved

    def installer_public_dict(sid: str, spec: dict, has_client_mods: bool) -> dict | None:
        meta = installers.resolve(spec, has_client_mods=has_client_mods, allow_network=False)
        if not meta:
            return None
        return {
            'loader': meta['client_loader'],
            'version': meta['loader_version'],
            'mc': meta['mc_version'],
            'filename': meta['filename'],
            'label': meta['label'],
            'url': f'/api/servers/{sid}/installer',
        }

    def public(row):
        result = {k: v for k, v in row.items() if k != 'secret'}
        spec = dict(row['spec'])
        spec['has_sftp_password'] = bool(spec.pop('sftp_password_hash', ''))
        spec.pop('sftp_password', None)
        spec['players'] = [{k: v for k, v in p.items() if k not in {'password', 'email'}} for p in spec.get('players', [])]
        spec.setdefault('library_mods', [])
        result['spec'] = spec
        try:
            result['container_status'] = runtime.status(row['id'])
        except Exception:
            result['container_status'] = 'unavailable'
        game_port = next((p['host'] for p in spec.get('ports', []) if p['target'] == 25565 and p['protocol'] == 'tcp'), 25565)
        game_host = public_game_host()
        client_jars = []
        if spec.get('require_mod'):
            try:
                client_jars = catalog.client_jars(spec['engine'], spec['version'])
            except ValueError:
                client_jars = []
        resolved_mods = []
        for mid in spec.get('library_mods', []):
            try:
                resolved_mods.append(library.get(mid))
            except KeyError:
                pass
        result['resolved_mods'] = resolved_mods
        pack_sources = resolve_client_modpack_sources(row)
        pack_names = [n for n, _ in pack_sources]
        result['join'] = {
            'address': f'{game_host}:{game_port}',
            'client_jars': client_jars,
            'modpack_jars': pack_names,
            'has_modpack': len(pack_names) > 0,
            'modpack_url': f"/api/servers/{row['id']}/modpack.zip" if pack_names else None,
            'installer': installer_public_dict(row['id'], spec, len(pack_names) > 0),
            'loader': spec.get('engine', ''),
            'mc': spec.get('version', ''),
        }
        return result

    def write_whitelist(sid, spec):
        path = safe_path(runtime.data_path(sid, spec), 'whitelist.json')
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps([{'uuid': p['uuid'], 'name': p['name']} for p in spec['players']]))
        _chown_1000(tmp)
        tmp.replace(path)

    def sync_whitelist(sid, spec, kick_name=None):
        write_whitelist(sid, spec)
        try:
            if runtime.status(sid) == 'running':
                runtime.console(sid, 'whitelist reload')
                if kick_name:
                    runtime.console(sid, f'kick {kick_name} Removed from whitelist')
        except Exception as err:
            logging.warning('Whitelist console sync skipped for %s: %s', sid, type(err).__name__)

    def store_players(db, sid, players):
        db.execute('DELETE FROM players WHERE server=?', (sid,))
        for p in players:
            db.execute('INSERT INTO players VALUES(?,?,?,?,?)', (sid, p.uuid, p.name, p.email, hash_password(p.password)))

    def offline_uuid(name: str) -> str:
        digest = bytearray(hashlib.md5(f'OfflinePlayer:{name}'.encode('utf-8')).digest())
        digest[6] = (digest[6] & 0x0F) | 0x30
        digest[8] = (digest[8] & 0x3F) | 0x80
        return str(UUID(bytes=bytes(digest)))

    def resolve_player_uuid(p: Player) -> Player:
        if p.uuid:
            return p
        if getattr(p, 'offline', False):
            return p.model_copy(update={'uuid': offline_uuid(p.name)})
        resolved = lookup_uuid(p.name)
        return p.model_copy(update={'uuid': resolved['uuid']})

    def validate_mod_support(engine: str, version: str, java: int, engine_version: str) -> str:
        url = os.getenv('PANEL_PUBLIC_URL', '')
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path not in {'', '/'} or parsed.query or parsed.fragment:
            raise HTTPException(400, 'Mod authentication requires PANEL_PUBLIC_URL to be an HTTPS origin without a path')
        try:
            entry = catalog.resolve(engine, version)
        except ValueError as err:
            raise HTTPException(400, str(err))
        min_java = int(entry.get('min_java', 17))
        if java < min_java:
            raise HTTPException(400, f'Minecraft {version} ({engine}) requires Java {min_java} or newer')
        for jar_name in entry.get('jars', []):
            if not (catalog.jars_dir / jar_name).is_file():
                raise HTTPException(400, f'Install {jar_name} in artifacts/jars first')
        if not engine_version and entry['loader'] in {'fabric', 'forge', 'neoforge'} and entry.get('loader_version'):
            return entry['loader_version']
        return engine_version

    def schedule(sid, state, operation):
        mutex = lock(sid)
        if not mutex.acquire(blocking=False):
            raise HTTPException(409, 'Another operation is in progress')
        with store.db() as db:
            db.execute('UPDATE servers SET state=? WHERE id=?', (state, sid))

        def work():
            try:
                operation()
                with store.db() as db:
                    row = db.execute('SELECT 1 FROM servers WHERE id=?', (sid,)).fetchone()
                    if row:
                        db.execute('UPDATE servers SET state=? WHERE id=?', ('ready', sid))
            except Exception as error:
                logging.error('Operation %s failed for %s: %s', state, sid, type(error).__name__)
                with store.db() as db:
                    row = db.execute('SELECT 1 FROM servers WHERE id=?', (sid,)).fetchone()
                    if row:
                        msg = 'error: ' + state + (' — ' + str(error)[:240] if isinstance(error, ValueError) else ' — ' + type(error).__name__)
                        db.execute('UPDATE servers SET state=? WHERE id=?', (msg, sid))
            finally:
                mutex.release()

        executor.submit(work)
        return {'state': state}

    def recover():
        for row in store.list():
            if row['state'] != 'ready' and not row['state'].startswith('error'):
                with store.db() as db:
                    db.execute('UPDATE servers SET state=? WHERE id=?', ('error: interrupted operation; inspect containers', row['id']))
            try:
                runtime.connect_panel(row['id'])
            except Exception:
                pass

    def _protected_image_refs() -> set[str]:
        refs = {
            os.getenv('MANAGER_IMAGE', 'minepanel-manager:local'),
            os.getenv('GATEWAY_IMAGE', 'minepanel-gateway:local'),
            os.getenv('SFTP_IMAGE', 'atmoz/sftp:alpine'),
        }
        for j in (8, 11, 17, 21, 25):
            refs.add(os.getenv(f'MC_IMAGE_JAVA{j}') or f'itzg/minecraft-server:java{j}')
        return {r for r in refs if r}

    def _is_protected_image(tags: list[str]) -> bool:
        protected_refs = _protected_image_refs()
        protected_prefixes = ('minepanel-', 'cloudflare/cloudflared:', 'itzg/minecraft-server:', 'atmoz/sftp:')
        for tag in tags or []:
            if tag in protected_refs or tag.startswith(protected_prefixes):
                return True
        return False

    def get_watchdog_config() -> dict:
        return store.get_setting('storage_watchdog', {'warn_free_gb': 6.0, 'crit_free_gb': 3.0, 'auto_prune_docker': False})

    def prune_docker_caches() -> dict:
        reclaimed = 0
        removed_images = 0
        removed_volumes = 0
        if not hasattr(runtime, 'client'):
            return {'reclaimed_bytes': 0, 'removed_images': 0, 'removed_volumes': 0}
        try:
            p_cont = runtime.client.containers.prune() or {}
            reclaimed += int(p_cont.get('SpaceReclaimed') or 0)
        except Exception:
            pass
        try:
            p_dangling = runtime.client.api.prune_images(filters={'dangling': True}) or {}
            reclaimed += int(p_dangling.get('SpaceReclaimed') or 0)
            removed_images += len(p_dangling.get('ImagesDeleted') or [])
        except Exception:
            pass
        try:
            for img in list(runtime.client.images.list()):
                tags = getattr(img, 'tags', None) or []
                if _is_protected_image(tags):
                    continue
                sz = int((getattr(img, 'attrs', None) or {}).get('Size') or 0)
                try:
                    runtime.client.images.remove(img.id, force=False)
                    reclaimed += sz
                    removed_images += 1
                except Exception:
                    pass
        except Exception:
            pass
        try:
            for vol in list(runtime.client.volumes.list()):
                if vol.name.startswith('mp-gradle-') or len(vol.name) == 64:
                    try:
                        vol.remove(force=False)
                        removed_volumes += 1
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            p_build = runtime.client.api.prune_builds() or {}
            reclaimed += int(p_build.get('SpaceReclaimed') or 0)
        except Exception:
            pass
        return {
            'reclaimed_bytes': reclaimed,
            'removed_images': removed_images,
            'removed_volumes': removed_volumes,
        }

    def compute_storage_breakdown(du) -> dict:
        wcfg = get_watchdog_config()
        free_gb = du.free / (1024**3)
        if free_gb <= float(wcfg['crit_free_gb']):
            state = 'critical'
        elif free_gb <= float(wcfg['warn_free_gb']):
            state = 'warning'
        else:
            state = 'healthy'

        docker_images_total = 0
        docker_images_reclaimable = 0
        docker_volumes_total = 0
        docker_volumes_reclaimable = 0
        docker_build_cache = 0
        image_items = []
        if hasattr(runtime, 'client'):
            try:
                df_data = runtime.client.api.df() or {}
                for img in (df_data.get('Images') or []):
                    sz = int(img.get('Size') or 0)
                    shared = int(img.get('SharedSize') or 0)
                    unique = max(0, sz - max(0, shared))
                    containers_cnt = int(img.get('Containers') or 0)
                    tags = img.get('RepoTags') or ['<untagged>']
                    docker_images_total += unique or sz
                    if containers_cnt == 0 and not _is_protected_image(tags):
                        docker_images_reclaimable += unique or sz
                    image_items.append({
                        'tag': tags[0],
                        'bytes': sz,
                        'in_use': containers_cnt > 0,
                    })
                # Normalize total to unique image sum if Docker reported overlapping layer sizes
                imgs_raw = df_data.get('LayersSize')
                if isinstance(imgs_raw, int) and imgs_raw > 0:
                    docker_images_total = imgs_raw
                    docker_images_reclaimable = min(docker_images_reclaimable, docker_images_total)
                for vol in (df_data.get('Volumes') or []):
                    v_usage = vol.get('UsageData') or {}
                    v_sz = max(0, int(v_usage.get('Size') or 0))
                    v_ref = int(v_usage.get('RefCount') or 0)
                    docker_volumes_total += v_sz
                    if v_ref == 0:
                        docker_volumes_reclaimable += v_sz
                for bc in (df_data.get('BuildCache') or []):
                    if not bc.get('InUse'):
                        docker_build_cache += max(0, int(bc.get('Size') or 0))
            except Exception:
                pass

        servers_bytes = _dir_bytes(root / 'servers')
        disks_bytes = _dir_bytes(root / 'disks')
        backups_bytes = _dir_bytes(root / 'backups')
        artifacts_bytes = _dir_bytes(root / 'artifacts') + _dir_bytes(root / 'library')
        panel_total = servers_bytes + disks_bytes + backups_bytes + artifacts_bytes

        mem_info = _read_proc_meminfo()
        swap_bytes = int(mem_info.get('swap_total_bytes') or 0)
        docker_total = docker_images_total + docker_volumes_total + docker_build_cache
        os_other_bytes = max(0, du.used - docker_total - panel_total - swap_bytes)
        reclaimable_bytes = docker_images_reclaimable + docker_volumes_reclaimable + docker_build_cache

        categories = [
            {'key': 'os', 'label': 'Ubuntu OS, Packages & System Logs', 'bytes': os_other_bytes, 'reclaimable': 0},
            {'key': 'swap', 'label': 'Linux Swap File (/swap.img)', 'bytes': swap_bytes, 'reclaimable': 0},
            {'key': 'docker_images', 'label': 'Docker Images (Runtime + Build Toolchains)', 'bytes': docker_images_total, 'reclaimable': docker_images_reclaimable},
            {'key': 'docker_volumes', 'label': 'Docker Volumes & Build Cache', 'bytes': docker_volumes_total + docker_build_cache, 'reclaimable': docker_volumes_reclaimable + docker_build_cache},
            {'key': 'servers', 'label': 'Minecraft Worlds & Fixed Disks', 'bytes': servers_bytes + disks_bytes, 'reclaimable': 0},
            {'key': 'backups', 'label': 'Server Backups', 'bytes': backups_bytes, 'reclaimable': 0},
            {'key': 'library', 'label': 'Mod Library & Auth Catalog JARs', 'bytes': artifacts_bytes, 'reclaimable': 0},
        ]

        return {
            'state': state,
            'config': wcfg,
            'reclaimable_bytes': reclaimable_bytes,
            'categories': categories,
            'images': sorted(image_items, key=lambda x: x['bytes'], reverse=True)[:15],
        }

    def scheduler_loop():
        while not stop_scheduler.wait(60):
            try:
                du = shutil.disk_usage(root)
                wcfg = get_watchdog_config()
                free_gb = du.free / (1024**3)
                if wcfg.get('auto_prune_docker') and free_gb <= float(wcfg.get('warn_free_gb', 6.0)):
                    prune_docker_caches()
                # Skip automatic scheduled backups if free disk is below critical threshold
                if free_gb <= float(wcfg.get('crit_free_gb', 3.0)):
                    logging.warning('Storage watchdog critical (%.2f GiB free); deferring scheduled backups', free_gb)
                    continue
                for row in store.list():
                    if row['state'] != 'ready':
                        continue
                    sid = row['id']
                    spec = row['spec']
                    bcfg = spec.get('backup') or {}
                    interval = int(bcfg.get('interval_hours', 0))
                    if interval <= 0:
                        continue
                    folder = root / 'backups' / sid
                    archives = list(folder.glob('*.tar.gz')) if folder.is_dir() else []
                    newest = max((p.stat().st_mtime for p in archives), default=0.0)
                    if time.time() - newest >= interval * 3600:
                        keep = int(bcfg.get('keep', 10))
                        try:
                            schedule(sid, 'backup', lambda sid=sid, spec=spec, keep=keep: runtime.backup(sid, spec, keep=keep))
                        except HTTPException:
                            pass
            except Exception as err:
                logging.warning('Backup scheduler tick error: %s', type(err).__name__)

    @asynccontextmanager
    async def lifespan(app):
        nonlocal scheduler_thread
        recover()
        if os.getenv('BACKUP_SCHEDULER', '1') == '1':
            scheduler_thread = threading.Thread(target=scheduler_loop, name='minepanel-backup-scheduler', daemon=True)
            scheduler_thread.start()
        if os.getenv('METRICS_COLLECTOR', '1') == '1':
            metrics.start()
        yield
        metrics.stop()
        stop_scheduler.set()
        if scheduler_thread is not None:
            scheduler_thread.join(timeout=2)
        executor.shutdown(wait=True)

    app = FastAPI(title='MinePanel', docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.store = store
    app.state.runtime = runtime
    app.state.executor = executor
    app.state.metrics = metrics

    @app.get('/api/health')
    def health():
        return {'status': 'ok', 'version': __version__}

    @app.get('/api/downloads')
    def downloads():
        return catalog.load()

    @app.get('/downloads/{file}')
    def download_jar(file: str):
        if not JAR_RE.fullmatch(file):
            raise HTTPException(404, 'Artifact not found')
        allowed_jars = {j for entry in catalog.load()['entries'] for j in entry.get('jars', [])}
        if file not in allowed_jars:
            raise HTTPException(404, 'Artifact not found')
        target = catalog.jars_dir / file
        if not target.is_file():
            raise HTTPException(404, 'Artifact not found')
        return FileResponse(target, filename=file)

    @app.get('/api/public/servers')
    def public_servers(request: Request):
        rate(request, 'public-servers', 60)
        game_host = public_game_host()
        out = []
        for row in store.list():
            sp = row['spec']
            try:
                c_status = runtime.status(row['id'])
            except Exception:
                c_status = 'unavailable'
            game_port = next((p['host'] for p in sp.get('ports', []) if p['target'] == 25565 and p['protocol'] == 'tcp'), 25565)
            pack_sources = resolve_client_modpack_sources(row)
            pack_names = [n for n, _ in pack_sources]
            out.append({
                'id': row['id'],
                'name': sp.get('name', ''),
                'engine': sp.get('engine', ''),
                'version': sp.get('version', ''),
                'status': c_status,
                'address': f'{game_host}:{game_port}',
                'require_mod': bool(sp.get('require_mod')),
                'client_jar_count': len(pack_names),
                'client_jars': pack_names,
                'modpack_url': f"/api/servers/{row['id']}/modpack.zip" if pack_names else None,
                'installer': installer_public_dict(row['id'], sp, len(pack_names) > 0),
            })
        return out

    @app.get('/api/servers/{sid}/installer')
    def download_installer(sid: str, request: Request):
        rate(request, 'installer-dl', 30)
        row = get(sid)
        sources = resolve_client_modpack_sources(row)
        meta = installers.resolve(row['spec'], has_client_mods=len(sources) > 0, allow_network=True)
        if not meta:
            raise HTTPException(404, 'No mod engine installer is required for this server')
        cached = installers.ensure_cached(meta)
        if not cached:
            raise HTTPException(502, f"Could not download {meta['filename']} from upstream repository")
        return FileResponse(cached, media_type='application/java-archive', filename=meta['filename'])

    @app.get('/api/servers/{sid}/modpack.zip')
    def download_modpack_zip(sid: str, request: Request):
        rate(request, 'modpack-zip', 30)
        row = get(sid)
        sources = resolve_client_modpack_sources(row)
        if not sources:
            raise HTTPException(404, 'No client mods are installed on this server')
        sp = row['spec']
        inst_meta = installers.resolve(sp, has_client_mods=True, allow_network=True)
        inst_path = installers.ensure_cached(inst_meta) if inst_meta else None
        game_port = next((p['host'] for p in sp.get('ports', []) if p['target'] == 25565 and p['protocol'] == 'tcp'), 25565)
        address = f"{public_game_host()}:{game_port}"
        readme = installers.build_readme(sp.get('name', sid), address, sp, inst_meta if inst_path else None, [n for n, _ in sources])

        slug = re.sub(r'[^a-z0-9]+', '-', sp.get('name', sid).lower()).strip('-') or sid
        zip_filename = f"{slug}-{sp.get('version', 'mc')}-player-pack.zip"
        staging_dir = root / 'tmp'
        staging_dir.mkdir(parents=True, exist_ok=True)
        tmp_zip = staging_dir / f'.modpack-{sid}-{secrets.token_hex(6)}.zip'
        try:
            with zipfile.ZipFile(tmp_zip, 'w', compression=zipfile.ZIP_STORED) as zf:
                zf.writestr('HOW-TO-INSTALL.txt', readme)
                if inst_path and inst_path.is_file():
                    zf.write(inst_path, arcname=f"installer/{inst_meta['filename']}")
                for arc_name, src_path in sources:
                    if src_path.is_file():
                        zf.write(src_path, arcname=f'mods/{arc_name}')
        except Exception:
            tmp_zip.unlink(missing_ok=True)
            raise HTTPException(500, 'Failed to build modpack archive')
        return FileResponse(
            tmp_zip,
            media_type='application/zip',
            filename=zip_filename,
            background=BackgroundTask(lambda p=tmp_zip: p.unlink(missing_ok=True)),
        )

    @app.get('/api/library/mods', dependencies=[Depends(session)])
    def list_library_mods(engine: str = '', mc: str = ''):
        return library.list(engine=engine.strip().upper() or None, mc=mc.strip() or None)

    @app.post('/api/library/mods/inspect', dependencies=[Depends(session)])
    def inspect_library_mod(file: UploadFile = File(...)):
        fname = file.filename or ''
        max_bytes = min(int(os.getenv('UPLOAD_MAX_MB', '1024')), 512) * 1024**2
        buf = bytearray()
        while chunk := file.file.read(1024 * 1024):
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise HTTPException(413, 'JAR exceeds inspection size limit')
        try:
            return inspect_jar_bytes(bytes(buf), fname)
        except ValueError as err:
            raise HTTPException(400, str(err))

    @app.post('/api/library/mods', status_code=201, dependencies=[Depends(session)])
    def upload_library_mod(
        file: UploadFile = File(...),
        name: str = Form(''),
        engines: str = Form(''),
        mc_versions: str = Form('*'),
        side: str = Form('both'),
    ):
        fname = file.filename or ''
        try:
            sanitize_jar_filename(fname)
        except ValueError as err:
            raise HTTPException(400, str(err))
        max_mb = int(os.getenv('UPLOAD_MAX_MB', '1024'))
        limit_bytes = max_mb * 1024**2
        staging_dir = root / 'library' / '.staging'
        staging_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = staging_dir / f'.lib-{secrets.token_hex(8)}.jar'
        try:
            size = 0
            with tmp_path.open('xb') as out_f:
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit_bytes:
                        raise HTTPException(413, f'Upload exceeds {max_mb} MiB')
                    out_f.write(chunk)
            engine_list = [e.strip() for e in re.split(r'[,\s]+', engines) if e.strip()]
            mc_list = [v.strip() for v in re.split(r'[,\n]+', mc_versions) if v.strip()] or ['*']
            mod = library.add(tmp_path, fname, name, engine_list, mc_list, side.strip().lower())
            return mod
        except HTTPException:
            raise
        except ValueError as err:
            raise HTTPException(400, str(err))
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.patch('/api/library/mods/{mid}', dependencies=[Depends(session)])
    def patch_library_mod(mid: str, body: LibraryModUpdate):
        updates = body.model_dump(exclude_unset=True)
        try:
            return library.update(
                mid,
                name=updates.get('name'),
                engines=updates.get('engines'),
                mc_versions=updates.get('mc_versions'),
                side=updates.get('side'),
            )
        except KeyError:
            raise HTTPException(404, 'Library mod not found')
        except ValueError as err:
            raise HTTPException(400, str(err))

    @app.delete('/api/library/mods/{mid}', dependencies=[Depends(session)])
    def delete_library_mod(mid: str):
        for row in store.list():
            if mid in (row['spec'].get('library_mods') or []):
                raise HTTPException(409, f"Remove this mod from server \"{row['spec']['name']}\" before deleting it from the library")
        try:
            library.remove(mid)
        except KeyError:
            raise HTTPException(404, 'Library mod not found')
        return {'ok': True}

    @app.get('/api/library/mods/{mid}/jar', dependencies=[Depends(session)])
    def download_library_mod_jar(mid: str):
        try:
            mod = library.get(mid)
        except KeyError:
            raise HTTPException(404, 'Library mod not found')
        path = library.jar_path(mod)
        if not path.is_file():
            raise HTTPException(404, 'JAR file missing on disk')
        return FileResponse(path, filename=mod['filename'])

    @app.get('/api/versions', dependencies=[Depends(session)])
    def get_versions(refresh: bool = False):
        return version_feed.get_catalog(force_refresh=refresh)

    @app.put('/api/servers/{sid}/mods', dependencies=[Depends(session)])
    def put_server_mods(sid: str, body: ServerModsUpdate):
        get(sid)
        with lock(sid):
            row = get(sid)
            spec = dict(row['spec'])
            validate_library_mods(body.library_mods, spec['engine'], spec['version'])
            spec['library_mods'] = body.library_mods
            try:
                runtime.sync_managed_jars(sid, spec, row['secret'])
            except ValueError as err:
                raise HTTPException(400, str(err))
            with store.db() as db:
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(spec), sid))
        return public(get(sid))

    @app.post('/api/session')
    def sign_in(body: Credentials, request: Request, response: Response):
        origin(request)
        rate(request, 'admin', 5)
        if not verify_password(body.password, current_admin_hash()):
            raise HTTPException(401, 'Invalid password')
        issue_session_cookie(response)
        return {'ok': True}

    @app.delete('/api/session', dependencies=[Depends(session)])
    def sign_out(response: Response):
        response.delete_cookie('panel_session')
        return {'ok': True}

    @app.get('/api/mojang/{name}', dependencies=[Depends(session)])
    def mojang_profile(name: str):
        return lookup_uuid(name)

    @app.get('/api/servers', dependencies=[Depends(session)])
    def servers():
        return [public(row) for row in store.list()]

    @app.post('/api/servers', status_code=202, dependencies=[Depends(session)])
    def create(spec: ServerSpec, request: Request):
        engine_ver = spec.engine_version
        if spec.require_mod:
            engine_ver = validate_mod_support(spec.engine, spec.version, spec.java, engine_ver)
        validate_library_mods(spec.library_mods, spec.engine, spec.version)
        resolved_players = [resolve_player_uuid(p) for p in spec.players]
        if len({p.uuid for p in resolved_players}) != len(resolved_players):
            raise HTTPException(400, 'Players must have unique UUIDs')

        sid = secrets.token_hex(6)
        secret = secrets.token_urlsafe(32)
        payload = spec.model_dump()
        payload['engine_version'] = engine_ver
        payload['players'] = [p.model_dump(exclude={'password'}) for p in resolved_players]
        raw_sftp_pw = payload.pop('sftp_password', '')
        payload['sftp_password_hash'] = hash_sftp_password(raw_sftp_pw) if raw_sftp_pw else ''
        if 'backup' not in spec.model_fields_set:
            payload['backup'] = store.get_setting('backup_defaults', {'interval_hours': 0, 'keep': 10})
        if payload['storage'] == 'fixed' and not payload['fixed_slot']:
            payload['fixed_slot'] = f's-{sid}'
            payload['fixed_auto'] = True

        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            all_used = set()
            existing_rows = [json.loads(r['spec']) for r in db.execute('SELECT spec FROM servers')]
            for other in existing_rows:
                all_used.update((p['host'], p['protocol']) for p in other['ports'])
                if other.get('sftp_key') or other.get('sftp_password_hash'):
                    all_used.add((other['sftp_port'], 'tcp'))
            if payload.get('sftp_port') is None:
                taken = {p for p, proto in all_used if proto == 'tcp'} | {p['host'] for p in payload['ports'] if p['protocol'] == 'tcp'}
                payload['sftp_port'] = next((pt for pt in range(2022, 2100) if pt not in taken), 2022)
            for other in existing_rows:
                used = {(p['host'], p['protocol']) for p in other['ports']}
                if other.get('sftp_key') or other.get('sftp_password_hash'):
                    used.add((other['sftp_port'], 'tcp'))
                requested = {(p['host'], p['protocol']) for p in payload['ports']}
                if payload.get('sftp_key') or payload.get('sftp_password_hash'):
                    requested.add((payload['sftp_port'], 'tcp'))
                if used & requested:
                    raise HTTPException(409, 'Host port is already allocated')
                if payload['storage'] == 'fixed' and other['storage'] == 'fixed' and payload['fixed_slot'] == other['fixed_slot']:
                    raise HTTPException(409, 'Fixed slot is already allocated')
            db.execute('INSERT INTO servers VALUES(?,?,?,?)', (sid, json.dumps(payload), secret, 'queued'))
            store_players(db, sid, resolved_players)
        schedule(sid, 'provisioning', lambda: runtime.provision(sid, payload, secret))
        return {'id': sid}

    @app.get('/api/servers/{sid}', dependencies=[Depends(session)])
    def server(sid: str):
        return public(get(sid))

    @app.patch('/api/servers/{sid}', dependencies=[Depends(session)])
    def update_server(sid: str, body: ServerUpdate):
        row = get(sid)
        current = dict(row['spec'])
        updates = body.model_dump(exclude_unset=True)
        existing_pw_hash = current.get('sftp_password_hash', '')

        new_pw_hash = existing_pw_hash
        if updates.get('clear_sftp_password') or updates.get('sftp_password') == '':
            new_pw_hash = ''
        elif updates.get('sftp_password'):
            if len(updates['sftp_password']) < 8:
                raise HTTPException(422, 'SFTP password must be at least 8 characters')
            new_pw_hash = hash_sftp_password(updates['sftp_password'])

        merged = dict(current)
        for field in ('name', 'memory_mb', 'cpus', 'java', 'version', 'engine_version', 'ports', 'sftp_user', 'sftp_key', 'sftp_port', 'backup', 'online_mode', 'library_mods', 'tags', 'card_color', 'tag_color'):
            if field in updates and updates[field] is not None:
                merged[field] = updates[field]
        merged.pop('sftp_password_hash', None)
        merged.pop('sftp_password', None)
        try:
            validated = ServerSpec.model_validate({**merged, 'players': [], 'eula': True})
        except ValidationError as err:
            raise HTTPException(422, err.errors())

        if validated.require_mod:
            merged_ev = validate_mod_support(validated.engine, validated.version, validated.java, validated.engine_version)
        else:
            merged_ev = validated.engine_version
        validate_library_mods(validated.library_mods, validated.engine, validated.version)

        final_spec = dict(current)
        v_dump = validated.model_dump()
        for field in ('name', 'memory_mb', 'cpus', 'java', 'version', 'ports', 'sftp_user', 'sftp_key', 'sftp_port', 'backup', 'online_mode', 'library_mods', 'tags', 'card_color', 'tag_color'):
            final_spec[field] = v_dump[field]
        final_spec['engine_version'] = merged_ev
        final_spec['sftp_password_hash'] = new_pw_hash

        has_sftp = bool(final_spec.get('sftp_key') or final_spec.get('sftp_password_hash'))
        requested = {(p['host'], p['protocol']) for p in final_spec['ports']}
        if has_sftp:
            if (final_spec['sftp_port'], 'tcp') in requested:
                raise HTTPException(422, 'SFTP port conflicts with game ports')
            requested.add((final_spec['sftp_port'], 'tcp'))

        def _norm_cf(k, v):
            return (v or 'minecraft') if k == 'sftp_user' else v

        container_fields = ('memory_mb', 'cpus', 'java', 'version', 'engine_version', 'ports', 'sftp_user', 'sftp_key', 'sftp_port', 'online_mode')
        needs_reconfigure = (
            any(_norm_cf(k, final_spec.get(k)) != _norm_cf(k, current.get(k)) for k in container_fields)
            or new_pw_hash != existing_pw_hash
        )
        mods_changed = (final_spec.get('library_mods') or []) != (current.get('library_mods') or [])

        reconfigure_needed = needs_reconfigure
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for other_row in db.execute('SELECT id, spec FROM servers WHERE id!=?', (sid,)):
                other = json.loads(other_row['spec'])
                used = {(p['host'], p['protocol']) for p in other['ports']}
                if other.get('sftp_key') or other.get('sftp_password_hash'):
                    used.add((other['sftp_port'], 'tcp'))
                if used & requested:
                    raise HTTPException(409, 'Host port is already allocated')
            if not reconfigure_needed:
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(final_spec), sid))
            else:
                if runtime.status(sid) not in {'exited', 'created', 'not-created'}:
                    raise HTTPException(409, 'Stop the server first')
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(final_spec), sid))

        if not reconfigure_needed:
            if mods_changed:
                try:
                    runtime.sync_managed_jars(sid, final_spec, row['secret'])
                except ValueError as err:
                    raise HTTPException(400, str(err))
            return JSONResponse(status_code=200, content=public(get(sid)))

        # Auto-sync player offline UUIDs when switching to online_mode=False
        if final_spec.get('online_mode') is False and current.get('online_mode', True) is not False:
            with store.db() as db:
                prows = db.execute('SELECT uuid, name FROM players WHERE server=?', (sid,)).fetchall()
                for old_uuid, pname in prows:
                    d = bytearray(hashlib.md5(f'OfflinePlayer:{pname}'.encode('utf-8')).digest())
                    d[6] = (d[6] & 0x0f) | 0x30
                    d[8] = (d[8] & 0x3f) | 0x80
                    new_uuid = str(UUID(bytes=bytes(d)))
                    if old_uuid != new_uuid:
                        db.execute('UPDATE OR IGNORE players SET uuid=? WHERE server=? AND uuid=?', (new_uuid, sid, old_uuid))

        def reconfig():
            runtime.stop_all(sid)
            runtime.cleanup(sid)
            runtime.provision(sid, final_spec, row['secret'], auto_start=False)

        return JSONResponse(status_code=202, content=schedule(sid, 'reconfiguring', reconfig))

    @app.delete('/api/servers/{sid}', status_code=202, dependencies=[Depends(session)])
    def delete_server(sid: str, keep_backups: bool = True):
        row = get(sid)
        spec = row['spec']

        def run_delete():
            metrics.remove(sid)
            runtime.stop_all(sid)
            runtime.cleanup(sid)
            shutil.rmtree(root / 'servers' / sid, ignore_errors=True)
            if spec.get('fixed_auto') and spec.get('fixed_slot'):
                try:
                    runtime.host_exec('fixed-volume-remove.sh', spec['fixed_slot'], str(root), '--force')
                except Exception as err:
                    logging.warning('Could not remove auto fixed slot %s: %s', spec.get('fixed_slot'), err)
            if not keep_backups:
                shutil.rmtree(root / 'backups' / sid, ignore_errors=True)
            with store.db() as db:
                db.execute('DELETE FROM challenges WHERE server=?', (sid,))
                db.execute('DELETE FROM players WHERE server=?', (sid,))
                db.execute('DELETE FROM servers WHERE id=?', (sid,))

        return schedule(sid, 'deleting', run_delete)

    @app.post('/api/servers/{sid}/actions/{action}', status_code=202, dependencies=[Depends(session)])
    def action(sid: str, action: str):
        row = get(sid)
        if action not in {'start', 'stop', 'kill', 'restart', 'backup', 'retry'}:
            raise HTTPException(404, 'Unknown action')

        if action in {'stop', 'kill', 'restart', 'retry'}:
            metrics.close_rcon(sid)

        def run():
            if action == 'backup':
                keep = int((row['spec'].get('backup') or {}).get('keep', 10))
                runtime.backup(sid, row['spec'], keep=keep)
            elif action == 'restart':
                runtime.stop(sid)
                runtime.start(sid)
            elif action == 'retry':
                if not row['state'].startswith('error'):
                    raise ValueError('Retry is only available for failed operations')
                runtime.stop_all(sid)
                runtime.cleanup(sid)
                runtime.provision(sid, row['spec'], row['secret'])
            else:
                getattr(runtime, action)(sid)

        return schedule(sid, action, run)

    @app.get('/api/servers/{sid}/metrics', dependencies=[Depends(session)])
    def server_metrics(sid: str, window: int = 300):
        return metrics.get_metrics(get(sid), window=window)

    @app.get('/api/servers/{sid}/bluemap/{rel_path:path}', dependencies=[Depends(session)])
    def server_bluemap_file(sid: str, rel_path: str = 'index.html'):
        get(sid)
        base = (root / 'servers' / sid / 'data' / 'bluemap' / 'web').resolve()
        rel = (rel_path or 'index.html').lstrip('/')
        if rel == 'maps/world/live/players.json':
            players_out = []
            if runtime.status(sid) == 'running':
                try:
                    lcode, lout = runtime.console(sid, 'list')
                    names = []
                    if lcode == 0 and lout and ':' in lout:
                        part = lout.split(':', 1)[1].strip()
                        names = [n.strip() for n in re.split(r'[,\s]+', part) if n.strip() and NAME_RE.fullmatch(n.strip()) and n.strip() != 'MinePanelCCTV']
                    for name in names:
                        pcode, pout = runtime.console(sid, f'data get entity {name} Pos')
                        m = re.search(r'\[\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*\]', pout or '')
                        if pcode != 0 or not m:
                            continue
                        x, y, z = round(float(m.group(1)), 1), round(float(m.group(2)), 1), round(float(m.group(3)), 1)
                        dcode, dout = runtime.console(sid, f'data get entity {name} Dimension')
                        dm = re.search(r'"([^"]+)"', dout or '')
                        dim = dm.group(1) if dcode == 0 and dm else 'minecraft:overworld'
                        if dim != 'minecraft:overworld':
                            continue
                        yaw, pitch = 0.0, 0.0
                        try:
                            rcode, rout = runtime.console(sid, f'data get entity {name} Rotation')
                            rm = re.search(r'\[\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*\]', rout or '')
                            if rcode == 0 and rm:
                                yaw, pitch = float(rm.group(1)), float(rm.group(2))
                        except Exception:
                            pass
                        # Persist bed coordinates whenever available
                        try:
                            bxc, bxo = runtime.console(sid, f'data get entity {name} SpawnX')
                            byc, byo = runtime.console(sid, f'data get entity {name} SpawnY')
                            bzc, bzo = runtime.console(sid, f'data get entity {name} SpawnZ')
                            bxm = re.search(r':\s*(-?\d+)', bxo or '')
                            bym = re.search(r':\s*(-?\d+)', byo or '')
                            bzm = re.search(r':\s*(-?\d+)', bzo or '')
                            if bxc == 0 and byc == 0 and bzc == 0 and bxm and bym and bzm:
                                with store.db() as db:
                                    db.execute('CREATE TABLE IF NOT EXISTS player_beds (server TEXT, player TEXT, x INT, y INT, z INT, t REAL, PRIMARY KEY(server, player))')
                                    db.execute('INSERT OR REPLACE INTO player_beds VALUES (?,?,?,?,?,?)', (sid, name, int(bxm.group(1)), int(bym.group(1)), int(bzm.group(1)), time.time()))
                        except Exception:
                            pass
                        # Deterministic UUID for BlueMap skin lookup
                        d = bytearray(hashlib.md5(f'OfflinePlayer:{name}'.encode('utf-8')).digest())
                        d[6] = (d[6] & 0x0f) | 0x30
                        d[8] = (d[8] & 0x3f) | 0x80
                        players_out.append({
                            'uuid': str(UUID(bytes=bytes(d))),
                            'name': name,
                            'foreign': False,
                            'position': {'x': x, 'y': y, 'z': z},
                            'rotation': {'pitch': pitch, 'yaw': yaw, 'roll': 0},
                        })
                except Exception:
                    pass
            return JSONResponse({'players': players_out})

        if rel == 'maps/world/live/markers.json':
            bed_markers = {}
            death_markers = {}
            with store.db() as db:
                db.execute('CREATE TABLE IF NOT EXISTS player_beds (server TEXT, player TEXT, x INT, y INT, z INT, t REAL, PRIMARY KEY(server, player))')
                db.execute('CREATE TABLE IF NOT EXISTS death_events (id INTEGER PRIMARY KEY AUTOINCREMENT, server TEXT, player TEXT, reason TEXT, x REAL, y REAL, z REAL, t REAL)')
                for pname, bx, by, bz in db.execute('SELECT player, x, y, z FROM player_beds WHERE server=?', (sid,)).fetchall():
                    bed_markers[f'bed_{pname}'] = {
                        'type': 'poi',
                        'position': {'x': bx, 'y': by, 'z': bz},
                        'label': f"🛏 {pname}'s Bed",
                        'listed': True,
                    }
                for did, pname, reason, dx, dy, dz, dt in db.execute('SELECT id, player, reason, x, y, z, t FROM death_events WHERE server=? ORDER BY t DESC LIMIT 50', (sid,)).fetchall():
                    death_markers[f'death_{did}'] = {
                        'type': 'poi',
                        'position': {'x': dx, 'y': dy, 'z': dz},
                        'label': f"✖ {pname}: {reason}",
                        'listed': True,
                    }
            # Scan latest logs for new death messages and record last known position
            try:
                raw_logs = runtime.logs(sid, tail=120) if hasattr(runtime, 'logs') else ''
                death_kws = ('was slain by', 'was shot by', 'fell from', 'drowned', 'burned to death', 'tried to swim in lava', 'blew up', 'hit the ground too hard', 'suffocated', 'starved', 'was killed')
                with store.db() as db:
                    for line in (raw_logs or '').splitlines():
                        msg = re.sub(r'^\[[^\]]+\]\s*\[[^\]]+\]:\s*', '', line).strip()
                        if not msg or not any(kw in msg for kw in death_kws):
                            continue
                        pname = msg.split()[0]
                        if not NAME_RE.fullmatch(pname):
                            continue
                        exists = db.execute('SELECT 1 FROM death_events WHERE server=? AND player=? AND reason=?', (sid, pname, msg)).fetchone()
                        if exists:
                            continue
                        coord = db.execute('SELECT x, y, z FROM player_coords WHERE server=? AND player=? ORDER BY t DESC LIMIT 1', (sid, pname)).fetchone()
                        dx, dy, dz = coord if coord else (0, 80, 0)
                        cur = db.execute('INSERT INTO death_events (server, player, reason, x, y, z, t) VALUES (?,?,?,?,?,?,?)', (sid, pname, msg, dx, dy, dz, time.time()))
                        death_markers[f'death_{cur.lastrowid}'] = {
                            'type': 'poi',
                            'position': {'x': dx, 'y': dy, 'z': dz},
                            'label': f"✖ {msg}",
                            'listed': True,
                        }
            except Exception:
                pass
            # Optional nearby mobs around online players (toggleable in BlueMap markers menu)
            mob_markers = {}
            if runtime.status(sid) == 'running':
                try:
                    lcode, lout = runtime.console(sid, 'list')
                    names = []
                    if lcode == 0 and lout and ':' in lout:
                        part = lout.split(':', 1)[1].strip()
                        names = [n.strip() for n in re.split(r'[,\s]+', part) if n.strip() and NAME_RE.fullmatch(n.strip()) and n.strip() != 'MinePanelCCTV']
                    seen_mobs = 0
                    for name in names:
                        mcode, mout = runtime.console(sid, f'execute at {name} run data get entity @e[type=!player,distance=..32,limit=12,sort=nearest] Pos')
                        if mcode == 0 and mout:
                            for mm in re.finditer(r'([A-Za-z0-9_ ]+?) has the following entity data:\s*\[\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*\]', mout):
                                seen_mobs += 1
                                mob_markers[f'mob_{seen_mobs}'] = {
                                    'type': 'poi',
                                    'position': {'x': round(float(mm.group(2)), 1), 'y': round(float(mm.group(3)), 1), 'z': round(float(mm.group(4)), 1)},
                                    'label': mm.group(1).strip(),
                                    'listed': True,
                                }
                except Exception:
                    pass
            return JSONResponse({
                'beds': {'label': 'Beds', 'toggleable': True, 'defaultHidden': False, 'sorting': 1, 'markers': bed_markers},
                'deaths': {'label': 'Deaths / Kills', 'toggleable': True, 'defaultHidden': False, 'sorting': 2, 'markers': death_markers},
                'mobs': {'label': 'Nearby Mobs', 'toggleable': True, 'defaultHidden': True, 'sorting': 3, 'markers': mob_markers},
            })

        target = (base / rel).resolve()
        if not target.is_relative_to(base):
            raise HTTPException(404, 'BlueMap asset not found')
        is_gz = False
        if not target.is_file():
            gz_target = target.with_name(target.name + '.gz')
            if gz_target.is_relative_to(base) and gz_target.is_file():
                target = gz_target
                is_gz = True
            else:
                raise HTTPException(404, 'BlueMap asset not found')
        headers = {}
        media_type = None
        orig_name = target.name[:-3] if is_gz else target.name
        if is_gz or target.name.endswith('.gz'):
            headers['Content-Encoding'] = 'gzip'
        if orig_name.endswith('.json'):
            media_type = 'application/json'
        elif orig_name.endswith('.prbm'):
            media_type = 'application/octet-stream'
        return FileResponse(target, media_type=media_type, headers=headers)

    @app.get('/api/servers/{sid}/map/terrain.png', dependencies=[Depends(session)])
    def server_map_terrain(sid: str):
        row = get(sid)
        png = runtime.data_path(sid, row['spec']) / 'minepanel-map' / 'overworld.png'
        if not png.is_file():
            raise HTTPException(404, 'Terrain map snapshot not generated yet')
        return FileResponse(png, media_type='image/png')

    @app.get('/api/servers/{sid}/map', dependencies=[Depends(session)])
    def server_map(sid: str):
        row = get(sid)
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS player_coords (server TEXT, player TEXT, dim TEXT, x REAL, y REAL, z REAL, t REAL)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_pcoords_st ON player_coords(server, t)')
            # Auto-purge coordinate logs older than 7 days
            cutoff = time.time() - 7 * 86400
            db.execute('DELETE FROM player_coords WHERE server=? AND t<?', (sid, cutoff))
        live = []
        if runtime.status(sid) == 'running':
            try:
                lcode, lout = runtime.console(sid, 'list')
                names = []
                if lcode == 0 and lout and ':' in lout:
                    part = lout.split(':', 1)[1].strip()
                    names = [n.strip() for n in re.split(r'[,\s]+', part) if n.strip() and NAME_RE.fullmatch(n.strip())]
                now = time.time()
                for name in names:
                    pcode, pout = runtime.console(sid, f'data get entity {name} Pos')
                    m = re.search(r'\[\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*,\s*([-\d.]+)[dDfF]?\s*\]', pout or '')
                    if pcode != 0 or not m:
                        continue
                    x, y, z = round(float(m.group(1)), 1), round(float(m.group(2)), 1), round(float(m.group(3)), 1)
                    dcode, dout = runtime.console(sid, f'data get entity {name} Dimension')
                    dm = re.search(r'"([^"]+)"', dout or '')
                    dim = dm.group(1) if dcode == 0 and dm else 'minecraft:overworld'
                    bed = None
                    try:
                        bxc, bxo = runtime.console(sid, f'data get entity {name} SpawnX')
                        byc, byo = runtime.console(sid, f'data get entity {name} SpawnY')
                        bzc, bzo = runtime.console(sid, f'data get entity {name} SpawnZ')
                        bxm = re.search(r':\s*(-?\d+)', bxo or '')
                        bym = re.search(r':\s*(-?\d+)', byo or '')
                        bzm = re.search(r':\s*(-?\d+)', bzo or '')
                        if bxc == 0 and byc == 0 and bzc == 0 and bxm and bym and bzm:
                            bed = {'x': int(bxm.group(1)), 'y': int(bym.group(1)), 'z': int(bzm.group(1))}
                    except Exception:
                        bed = None
                    live.append({'player': name, 'dim': dim, 'x': x, 'y': y, 'z': z, 't': now, 'bed': bed})
                    with store.db() as db:
                        db.execute('INSERT INTO player_coords VALUES(?,?,?,?,?,?,?)', (sid, name, dim, x, y, z, now))
            except Exception:
                pass
        with store.db() as db:
            rows = db.execute(
                'SELECT player, dim, x, y, z, t FROM player_coords WHERE server=? ORDER BY t DESC LIMIT 500',
                (sid,),
            ).fetchall()
        history = [dict(r) for r in rows]
        terrain = None
        try:
            meta_p = runtime.data_path(sid, row['spec']) / 'minepanel-map' / 'meta.json'
            if meta_p.is_file():
                terrain = json.loads(meta_p.read_text())
        except Exception:
            terrain = None
        return {'players': live, 'history': history, 'retention_days': 7, 'terrain': terrain}

    def log_action(server: str, actor: str, actor_type: str, action: str, target: str = '', details: str = ''):
        try:
            with store.db() as db:
                db.execute(
                    'CREATE TABLE IF NOT EXISTS action_logs ('
                    'id INTEGER PRIMARY KEY AUTOINCREMENT, server TEXT, actor TEXT, '
                    'actor_type TEXT, action TEXT, target TEXT, details TEXT, t REAL)'
                )
                db.execute(
                    'INSERT INTO action_logs (server, actor, actor_type, action, target, details, t) '
                    'VALUES (?,?,?,?,?,?,?)',
                    (server, actor[:64], actor_type[:16], action[:64], target[:128], details[:500], time.time()),
                )
        except Exception:
            pass

    def _cctv_name(sid: str) -> str:
        return f'mp-{sid}-cctv'

    def _cctv_port(sid: str) -> int:
        # Deterministic per-server port in 3100-3899 range to avoid collisions
        return 3100 + (int(hashlib.sha1(sid.encode()).hexdigest()[:6], 16) % 800)

    @app.get('/api/servers/{sid}/cctv', dependencies=[Depends(session)])
    def server_cctv_status(sid: str):
        get(sid)
        cname = _cctv_name(sid)
        port = _cctv_port(sid)
        running = False
        try:
            import docker
            client = docker.from_env()
            c = client.containers.get(cname)
            running = (c.status == 'running')
        except Exception:
            running = False
        online = []
        if runtime.status(sid) == 'running':
            try:
                code, out = runtime.console(sid, 'list')
                if code == 0 and ':' in out:
                    names = out.split(':', 1)[1].strip()
                    online = [n.strip() for n in names.split(',') if n.strip() and n.strip() != 'MinePanelCCTV']
            except Exception:
                pass
        return {'enabled': running, 'container': cname, 'port': port, 'players': online, 'bot_name': 'MinePanelCCTV'}

    @app.post('/api/servers/{sid}/cctv/start', dependencies=[Depends(session)])
    def server_cctv_start(sid: str, body: dict | None = None):
        row = get(sid)
        if runtime.status(sid) != 'running':
            raise HTTPException(409, 'Start the Minecraft server first')
        first_person = True
        if isinstance(body, dict) and 'first_person' in body:
            first_person = bool(body.get('first_person'))
        cname = _cctv_name(sid)
        port = _cctv_port(sid)
        mc_version = str(row['spec'].get('version') or '1.21.1')
        game_container = f'mp-{sid}-game'
        try:
            import docker
            client = docker.from_env()
            # Ensure image exists or fail with clear message
            try:
                client.images.get('minepanel-spectator:local')
            except Exception:
                raise HTTPException(
                    409,
                    'Spectator image minepanel-spectator:local is not built yet. '
                    'Run: docker compose -f docker-compose.spectator.yml build'
                )
            try:
                old = client.containers.get(cname)
                old.remove(force=True)
            except Exception:
                pass
            # Attach to game container network if possible
            net = None
            try:
                gc = client.containers.get(game_container)
                nets = list((gc.attrs.get('NetworkSettings', {}).get('Networks') or {}).keys())
                net = nets[0] if nets else None
            except Exception:
                net = None
            env = {
                'MC_HOST': game_container if net else 'host.docker.internal',
                'MC_PORT': '25565',
                'MC_USER': 'MinePanelCCTV',
                'MC_VERSION': mc_version,
                'VIEWER_PORT': '3007',
                'VIEW_DISTANCE': '4',
                'FIRST_PERSON': 'true' if first_person else 'false',
            }
            kwargs = {
                'name': cname,
                'detach': True,
                'restart_policy': {'Name': 'unless-stopped'},
                'environment': env,
                'ports': {'3007/tcp': port},
            }
            if net:
                kwargs['network'] = net
            else:
                kwargs['extra_hosts'] = {'host.docker.internal': 'host-gateway'}
            client.containers.run('minepanel-spectator:local', **kwargs)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(500, f'Failed to start CCTV container: {exc}')
        # Auto-whitelist the CCTV bot so it can join without manual file editing
        try:
            runtime.console(sid, 'whitelist add MinePanelCCTV')
            runtime.console(sid, 'whitelist reload')
        except Exception:
            pass
        log_action(sid, 'admin', 'admin', 'cctv_start', cname, f'port {port} (auto-whitelisted MinePanelCCTV)')
        return {'ok': True, 'enabled': True, 'container': cname, 'port': port}

    _cctv_follow_state: dict[str, dict] = {}

    def _start_cctv_follow(sid: str, player: str, first_person: bool = True):
        # Write target for the 20-TPS server-side follow handler in minepanel-map (zero RCON spam!)
        row = get(sid)
        cfg_dir = runtime.data_path(sid, row['spec']) / 'minepanel-map'
        cfg_dir.mkdir(parents=True, exist_ok=True)
        mode = 'first' if first_person else 'third'
        (cfg_dir / 'cctv.txt').write_text(f'{player}|{mode}', encoding='utf-8')

    @app.post('/api/servers/{sid}/cctv/stop', dependencies=[Depends(session)])
    def server_cctv_stop(sid: str):
        row = get(sid)
        try:
            cfg = runtime.data_path(sid, row['spec']) / 'minepanel-map' / 'cctv.txt'
            if cfg.is_file():
                cfg.unlink()
        except Exception:
            pass
        cname = _cctv_name(sid)
        try:
            import docker
            client = docker.from_env()
            c = client.containers.get(cname)
            c.remove(force=True)
        except Exception:
            pass
        log_action(sid, 'admin', 'admin', 'cctv_stop', cname, '')
        return {'ok': True, 'enabled': False, 'container': cname}

    @app.get('/api/mc-icon/{item_id}')
    def mc_icon(item_id: str):
        clean = re.sub(r'[^a-z0-9_]', '', item_id.lower().replace('minecraft:', ''))
        base = Path(__file__).parent / 'static' / 'mc-icons'
        for folder in ('item', 'block', 'hud'):
            cand = base / folder / f'{clean}.png'
            if cand.is_file():
                return FileResponse(cand, media_type='image/png', headers={'Cache-Control': 'public, max-age=86400'})
        # Common suffix fallback (e.g. oak_log -> oak_log_top or planks)
        for cand in (base / 'block' / f'{clean}_side.png', base / 'block' / f'{clean}_top.png', base / 'block' / f'{clean}_front.png', base / 'item' / 'barrier.png'):
            if cand.is_file():
                return FileResponse(cand, media_type='image/png', headers={'Cache-Control': 'public, max-age=86400'})
        raise HTTPException(404, 'Icon not found')

    @app.get('/api/servers/{sid}/player/{player}/hud', dependencies=[Depends(session)])
    def server_player_hud(sid: str, player: str):
        get(sid)
        if not NAME_RE.fullmatch(player):
            raise HTTPException(400, 'Invalid player username')
        if runtime.status(sid) != 'running':
            return {'online': False, 'player': player, 'health': 0, 'food': 0, 'xp': 0, 'gamemode': 'unknown', 'selected_slot': 0, 'inventory': []}
        def _num(field: str, default=0.0):
            try:
                c, out = runtime.console(sid, f'data get entity {player} {field}')
                m = re.search(r':\s*(-?[\d.]+)', out or '')
                if c == 0 and m:
                    return float(m.group(1))
            except Exception:
                pass
            return default
        health = round(_num('Health', 20.0), 1)
        food = int(_num('foodLevel', 20))
        xp = int(_num('XpLevel', 0))
        gm_num = int(_num('playerGameType', 0))
        gm_map = {0: 'survival', 1: 'creative', 2: 'adventure', 3: 'spectator'}
        sel = int(_num('SelectedItemSlot', 0))
        inv = []
        try:
            c, out = runtime.console(sid, f'data get entity {player} Inventory')
            if c == 0 and out and '[' in out:
                body = out[out.find('[') + 1:out.rfind(']')]
                depth = 0
                start = -1
                for i, ch in enumerate(body):
                    if ch == '{':
                        if depth == 0:
                            start = i
                        depth += 1
                    elif ch == '}':
                        depth -= 1
                        if depth == 0 and start >= 0:
                            chunk = body[start:i + 1]
                            start = -1
                            m_id = re.search(r'id:\s*"([^"]+)"', chunk)
                            m_sl = re.search(r'Slot:\s*(-?\d+)b', chunk)
                            m_ct = re.search(r'count:\s*(\d+)', chunk)
                            if m_id and m_sl:
                                inv.append({
                                    'id': m_id.group(1),
                                    'slot': int(m_sl.group(1)),
                                    'count': int(m_ct.group(1)) if m_ct else 1,
                                })
        except Exception:
            pass
        return {
            'online': True,
            'player': player,
            'health': health,
            'food': food,
            'xp': xp,
            'gamemode': gm_map.get(gm_num, 'survival'),
            'selected_slot': sel,
            'inventory': inv,
        }

    @app.post('/api/servers/{sid}/cctv/focus', dependencies=[Depends(session)])
    def server_cctv_focus(sid: str, body: dict):
        get(sid)
        if runtime.status(sid) != 'running':
            raise HTTPException(409, 'Server is not running')
        player = str(body.get('player', '')).strip()
        if not NAME_RE.fullmatch(player):
            raise HTTPException(400, 'Invalid player username')
        first_person = bool(body.get('first_person', True))
        # Ensure bot is in spectator mode and start real-time position + yaw/pitch follow loop
        runtime.console(sid, 'gamemode spectator MinePanelCCTV')
        offset = '^ ^ ^0.45' if first_person else '^ ^0.8 ^-3.5'
        code, output = runtime.console(sid, f'execute as MinePanelCCTV at {player} run tp @s {offset} ~ ~')
        _start_cctv_follow(sid, player, first_person=first_person)
        log_action(sid, 'admin', 'admin', 'cctv_focus', player, f'MinePanelCCTV -> {player} ({"1st" if first_person else "3rd"} person, live follow)')
        return {'ok': code == 0, 'player': player, 'first_person': first_person, 'output': output}

    @app.get('/api/servers/{sid}/actions', dependencies=[Depends(session)])
    def server_actions(sid: str, q: str = '', actor_type: str = 'all', limit: int = 150):
        get(sid)
        limit = max(10, min(500, limit))
        q_low = q.strip().lower()
        entries: list[dict] = []
        with store.db() as db:
            db.execute(
                'CREATE TABLE IF NOT EXISTS action_logs ('
                'id INTEGER PRIMARY KEY AUTOINCREMENT, server TEXT, actor TEXT, '
                'actor_type TEXT, action TEXT, target TEXT, details TEXT, t REAL)'
            )
            rows = db.execute(
                'SELECT actor, actor_type, action, target, details, t FROM action_logs '
                'WHERE server=? ORDER BY t DESC LIMIT ?',
                (sid, limit),
            ).fetchall()
            for r in rows:
                entries.append({
                    'actor': r[0], 'actor_type': r[1], 'action': r[2],
                    'target': r[3], 'details': r[4], 't': r[5], 'source': 'panel',
                })
        # Also scan recent game logs for player & operator events
        try:
            raw_logs = runtime.logs(sid, tail=400) if hasattr(runtime, 'logs') else ''
            for line in reversed((raw_logs or '').splitlines()):
                if 'RCON Client' in line or 'RCON Listener' in line:
                    continue
                m_time = re.match(r'^\[(\d{2}:\d{2}:\d{2})\]', line)
                ts_label = m_time.group(1) if m_time else ''
                msg = re.sub(r'^\[[^\]]+\]\s*\[[^\]]+\]:\s*', '', line).strip()
                if not msg:
                    continue
                entry = None
                if (m := re.match(r'^([A-Za-z0-9_]{2,16}) joined the game$', msg)):
                    entry = {'actor': m.group(1), 'actor_type': 'player', 'action': 'join', 'target': '', 'details': msg}
                elif (m := re.match(r'^([A-Za-z0-9_]{2,16}) left the game$', msg)):
                    entry = {'actor': m.group(1), 'actor_type': 'player', 'action': 'leave', 'target': '', 'details': msg}
                elif (m := re.match(r'^([A-Za-z0-9_]{2,16}) issued server command:\s*(.+)$', msg)):
                    entry = {'actor': m.group(1), 'actor_type': 'operator', 'action': 'command', 'target': '', 'details': m.group(2)}
                elif (m := re.match(r'^\[([A-Za-z0-9_]+):\s*(.+)\]$', msg)):
                    entry = {'actor': m.group(1), 'actor_type': 'operator', 'action': 'op_action', 'target': '', 'details': m.group(2)}
                elif 'Made ' in msg and 'server operator' in msg:
                    entry = {'actor': 'server', 'actor_type': 'operator', 'action': 'op_change', 'target': '', 'details': msg}
                elif 'Kicked ' in msg or 'Banned ' in msg or 'slain by' in msg or 'fell from' in msg:
                    entry = {'actor': msg.split()[0], 'actor_type': 'player', 'action': 'event', 'target': '', 'details': msg}
                if entry:
                    entry['t'] = None
                    entry['time_label'] = ts_label
                    entry['source'] = 'game'
                    entries.append(entry)
        except Exception:
            pass
        at = actor_type.strip().lower()
        filtered = []
        for e in entries:
            if at == 'admin' and e['actor_type'] not in ('admin', 'operator'):
                continue
            if at == 'player' and e['actor_type'] != 'player':
                continue
            if q_low:
                hay = f"{e['actor']} {e['actor_type']} {e['action']} {e['target']} {e['details']}".lower()
                if q_low not in hay:
                    continue
            filtered.append(e)
            if len(filtered) >= limit:
                break
        return {'actions': filtered}

    @app.post('/api/servers/{sid}/map/purge', dependencies=[Depends(session)])
    def server_map_purge(sid: str):
        get(sid)
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS player_coords (server TEXT, player TEXT, dim TEXT, x REAL, y REAL, z REAL, t REAL)')
            cur = db.execute('DELETE FROM player_coords WHERE server=?', (sid,))
            removed = cur.rowcount if cur.rowcount is not None else 0
        log_action(sid, 'admin', 'admin', 'map_purge', '', f'Purged {removed} coordinate records')
        return {'ok': True, 'removed': removed}

    @app.post('/api/servers/{sid}/quick-action', dependencies=[Depends(session)])
    def server_quick_action(sid: str, body: dict):
        get(sid)
        if runtime.status(sid) != 'running':
            raise HTTPException(409, 'Server is not running')
        player = str(body.get('player', '')).strip()
        act = str(body.get('action', '')).strip().lower()
        if not NAME_RE.fullmatch(player):
            raise HTTPException(400, 'Invalid player username')
        if act == 'kick':
            reason = str(body.get('reason', 'Kicked by admin')).strip()[:120] or 'Kicked by admin'
            cmd = f'kick {player} {reason}'
        elif act == 'tp':
            target = str(body.get('target', '')).strip()
            if target and NAME_RE.fullmatch(target):
                cmd = f'tp {player} {target}'
            else:
                try:
                    x, y, z = float(body['x']), float(body['y']), float(body['z'])
                except (KeyError, ValueError, TypeError):
                    raise HTTPException(400, 'Provide valid X, Y, Z coordinates or a target player')
                cmd = f'tp {player} {x:.1f} {y:.1f} {z:.1f}'
        elif act == 'give':
            item = str(body.get('item', '')).strip()
            if not re.fullmatch(r'[a-z0-9_]+(?::[a-z0-9_]+)?', item):
                raise HTTPException(400, 'Invalid item ID (e.g. minecraft:diamond)')
            try:
                count = max(1, min(640, int(body.get('count', 1))))
            except (ValueError, TypeError):
                count = 1
            cmd = f'give {player} {item} {count}'
        else:
            raise HTTPException(400, 'Action must be kick, tp, or give')
        code, output = runtime.console(sid, cmd)
        log_action(sid, 'admin', 'admin', f'quick_{act}', player, cmd)
        return {'ok': code == 0, 'command': cmd, 'output': output}

    @app.get('/api/servers/{sid}/commands', dependencies=[Depends(session)])
    def server_commands(sid: str):
        row = get(sid)
        defaults = [
            'ban', 'ban-ip', 'clear', 'deop', 'difficulty', 'effect', 'enchant', 'execute',
            'gamemode', 'gamerule', 'give', 'help', 'kick', 'kill', 'list', 'locate', 'op',
            'pardon', 'pardon-ip', 'save-all', 'save-off', 'save-on', 'say', 'seed', 'setworldspawn',
            'spawnpoint', 'stop', 'summon', 'teleport', 'tick query', 'time set day', 'time set night',
            'tp', 'weather clear', 'weather rain', 'whitelist add', 'whitelist list', 'whitelist reload',
            'whitelist remove', 'worldborder',
        ]
        registered = {p.get('name', '').strip() for p in (row['spec'].get('players') or []) if p.get('name')}
        online: set[str] = set()
        if runtime.status(sid) != 'running':
            return {'commands': defaults, 'players': sorted(registered), 'online': [], 'source': 'default'}
        found = set(defaults)
        source = 'default'
        try:
            code, output = runtime.console(sid, 'help')
            if code == 0 and output:
                source = 'rcon'
                for m in re.finditer(r'(?:^|[\s\n])/([a-zA-Z0-9_:.-]+)', output):
                    found.add(m.group(1))
        except Exception:
            pass
        try:
            lcode, lout = runtime.console(sid, 'list')
            if lcode == 0 and lout and ':' in lout:
                names_part = lout.split(':', 1)[1].strip()
                if names_part:
                    for name in re.split(r'[,\s]+', names_part):
                        clean = name.strip()
                        if clean and NAME_RE.fullmatch(clean):
                            online.add(clean)
        except Exception:
            pass
        return {'commands': sorted(found), 'players': sorted(registered | online), 'online': sorted(online), 'source': source}

    @app.get('/api/servers/{sid}/logs', dependencies=[Depends(session)])
    def logs(sid: str, tail: int = 300):
        get(sid)
        tail = max(1, min(2000, tail))
        try:
            return {'logs': runtime.container(sid).logs(tail=tail).decode(errors='replace')}
        except Exception:
            raise HTTPException(503, 'Container logs unavailable')

    @app.get('/api/servers/{sid}/edge-logs', dependencies=[Depends(session)])
    def edge_logs(sid: str, tail: int = 200):
        get(sid)
        tail = max(1, min(1000, tail))
        try:
            return {'logs': runtime.container(sid, 'edge').logs(tail=tail).decode(errors='replace')}
        except Exception:
            raise HTTPException(503, 'Edge logs unavailable')

    @app.post('/api/servers/{sid}/console', dependencies=[Depends(session)])
    def console(sid: str, body: ConsoleCommand):
        get(sid)
        cmd = body.command.strip().lstrip('/')
        if not cmd:
            raise HTTPException(422, 'Command cannot be empty')
        if runtime.status(sid) != 'running':
            raise HTTPException(409, 'Server is not running')
        try:
            code, output = runtime.console(sid, cmd)
        except ValueError as err:
            raise HTTPException(409, str(err))
        except Exception:
            raise HTTPException(503, 'Console unavailable')
        return {'exit_code': code, 'output': output}

    @app.put('/api/servers/{sid}/rules', dependencies=[Depends(session)])
    def rules(sid: str, body: Rules):
        get(sid)
        with lock(sid):
            row = get(sid)
            spec = row['spec']
            spec['rules'] = body.model_dump()
            runtime.write_gateway(sid, spec['rules'])
            with store.db() as db:
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(spec), sid))
        return body

    @app.get('/api/servers/{sid}/players', dependencies=[Depends(session)])
    def list_players(sid: str):
        get(sid)
        with store.db() as db:
            rows = db.execute('SELECT uuid, name, email FROM players WHERE server=? ORDER BY rowid', (sid,)).fetchall()
        return [dict(r) for r in rows]

    @app.post('/api/servers/{sid}/players', status_code=201, dependencies=[Depends(session)])
    def add_player(sid: str, body: Player):
        resolved = resolve_player_uuid(body)
        with lock(sid):
            row = get(sid)
            spec = row['spec']
            with store.db() as db:
                try:
                    db.execute(
                        'INSERT INTO players VALUES(?,?,?,?,?)',
                        (sid, resolved.uuid, resolved.name, resolved.email, hash_password(resolved.password)),
                    )
                except sqlite3.IntegrityError:
                    raise HTTPException(409, 'Player UUID or email already exists on this server')
                spec['players'].append(resolved.model_dump(exclude={'password'}))
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(spec), sid))
            sync_whitelist(sid, spec)
        return {'uuid': resolved.uuid, 'name': resolved.name, 'email': resolved.email}

    @app.put('/api/servers/{sid}/players/{uuid}', dependencies=[Depends(session)])
    def update_player(sid: str, uuid: str, body: PlayerUpdate):
        try:
            norm_uuid = str(UUID(uuid))
        except ValueError:
            raise HTTPException(400, 'Invalid UUID')
        if body.name is None and body.uuid is None and body.email is None and body.password is None:
            raise HTTPException(422, 'Provide username, UUID, email, or password to update')
        with lock(sid):
            row = get(sid)
            spec = row['spec']
            with store.db() as db:
                existing = db.execute('SELECT * FROM players WHERE server=? AND uuid=?', (sid, norm_uuid)).fetchone()
                if not existing:
                    raise HTTPException(404, 'Player not found')
            new_name = body.name if body.name is not None else existing['name']
            if body.uuid:
                new_uuid = body.uuid
            elif body.uuid == '' or (body.name is not None and body.name != existing['name']):
                new_uuid = lookup_uuid(new_name)['uuid']
            else:
                new_uuid = norm_uuid
            new_email = body.email if body.email is not None else existing['email']
            new_pw = hash_password(body.password) if body.password is not None else existing['password']
            with store.db() as db:
                try:
                    db.execute(
                        'UPDATE players SET uuid=?, name=?, email=?, password=? WHERE server=? AND uuid=?',
                        (new_uuid, new_name, new_email, new_pw, sid, norm_uuid),
                    )
                except sqlite3.IntegrityError:
                    raise HTTPException(409, 'Player UUID or email is already used by another player')
                db.execute('DELETE FROM challenges WHERE server=? AND uuid IN (?, ?)', (sid, norm_uuid, new_uuid))
                for p in spec['players']:
                    if p['uuid'] == norm_uuid:
                        p['uuid'] = new_uuid
                        p['name'] = new_name
                        p['email'] = new_email
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(spec), sid))
            if new_uuid != norm_uuid or new_name != existing['name']:
                sync_whitelist(sid, spec, kick_name=existing['name'] if new_uuid != norm_uuid else None)
        return {'ok': True, 'uuid': new_uuid, 'name': new_name, 'email': new_email}

    @app.delete('/api/servers/{sid}/players/{uuid}', dependencies=[Depends(session)])
    def remove_player(sid: str, uuid: str):
        try:
            norm_uuid = str(UUID(uuid))
        except ValueError:
            raise HTTPException(400, 'Invalid UUID')
        with lock(sid):
            row = get(sid)
            spec = row['spec']
            with store.db() as db:
                existing = db.execute('SELECT name FROM players WHERE server=? AND uuid=?', (sid, norm_uuid)).fetchone()
                if not existing:
                    raise HTTPException(404, 'Player not found')
                player_name = existing['name']
                db.execute('DELETE FROM challenges WHERE server=? AND uuid=?', (sid, norm_uuid))
                db.execute('DELETE FROM players WHERE server=? AND uuid=?', (sid, norm_uuid))
                spec['players'] = [p for p in spec['players'] if p['uuid'] != norm_uuid]
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(spec), sid))
            sync_whitelist(sid, spec, kick_name=player_name)
        return {'ok': True}

    @app.put('/api/servers/{sid}/players', dependencies=[Depends(session)])
    def players(sid: str, body: list[Player]):
        get(sid)
        if len(body) > 1000 or len({p.email for p in body}) != len(body):
            raise HTTPException(400, 'Duplicate or excessive players')
        resolved = [resolve_player_uuid(p) for p in body]
        if len({p.uuid for p in resolved}) != len(resolved):
            raise HTTPException(400, 'Duplicate player UUIDs')
        with lock(sid):
            row = get(sid)
            spec = row['spec']
            spec['players'] = [p.model_dump(exclude={'password'}) for p in resolved]
            with store.db() as db:
                store_players(db, sid, resolved)
                db.execute('DELETE FROM challenges WHERE server=?', (sid,))
                db.execute('UPDATE servers SET spec=? WHERE id=?', (json.dumps(spec), sid))
            sync_whitelist(sid, spec)
        return {'ok': True}

    @app.get('/api/servers/{sid}/files/search', dependencies=[Depends(session)])
    def search_files(sid: str, q: str = ''):
        row = get(sid)
        term = q.strip().lower()
        if len(term) < 2:
            raise HTTPException(400, 'Enter at least 2 characters to search')
        base = runtime.data_path(sid, row['spec'])
        skip_dirs = {'world', 'world_nether', 'world_the_end', 'libraries', 'versions', '.cache', '.fabric', 'mods', 'plugins'}
        text_exts = {'.properties', '.json', '.yml', '.yaml', '.toml', '.txt', '.cfg', '.conf', '.ini', '.log', '.mcmeta', '.snbt'}
        matches = []
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith('.git')]
            for fname in filenames:
                if Path(fname).suffix.lower() not in text_exts:
                    continue
                fp = Path(dirpath) / fname
                try:
                    st = fp.lstat()
                    if not stat.S_ISREG(st.st_mode) or st.st_size > 2 * 1024 * 1024:
                        continue
                    rel = fp.relative_to(base).as_posix()
                    with fp.open('r', encoding='utf-8', errors='ignore') as fh:
                        for idx, line in enumerate(fh, 1):
                            if term in line.lower():
                                matches.append({'path': rel, 'line': idx, 'snippet': line.strip()[:180]})
                                if len(matches) >= 50:
                                    return {'query': q, 'matches': matches, 'truncated': True}
                except OSError:
                    continue
        return {'query': q, 'matches': matches, 'truncated': False}

    @app.get('/api/servers/{sid}/files', dependencies=[Depends(session)])
    def files(sid: str, path: str = '.'):
        row = get(sid)
        descriptor = None
        try:
            descriptor = open_directory(runtime.data_path(sid, row['spec']), path)
            with os.scandir(descriptor) as entries:
                result = []
                for entry in islice(entries, 2000):
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode):
                        result.append({'name': entry.name, 'directory': stat.S_ISDIR(info.st_mode), 'bytes': info.st_size})
                return sorted(result, key=lambda item: (not item['directory'], item['name']))
        except (ValueError, OSError):
            raise HTTPException(400, 'Invalid directory')
        finally:
            if descriptor is not None:
                os.close(descriptor)

    @app.get('/api/servers/{sid}/file', dependencies=[Depends(session)])
    def download(sid: str, path: str):
        row = get(sid)
        try:
            stream = open_regular(runtime.data_path(sid, row['spec']), path)
        except (ValueError, OSError):
            raise HTTPException(404, 'File not found')
        return StreamingResponse(
            iter(lambda: stream.read(65536), b''),
            media_type='application/octet-stream',
            headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(Path(path).name)},
            background=BackgroundTask(stream.close),
        )

    def _write_upload(data_root: Path, rel_path: str, upload_file: UploadFile, max_mb: int) -> int:
        target = safe_path(data_root, rel_path)
        _mkdir_1000(target.parent, data_root)
        tmp = target.parent / ('.upload-' + secrets.token_hex(8))
        try:
            size = 0
            limit_bytes = max_mb * 1024**2
            with tmp.open('xb') as output:
                while chunk := upload_file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit_bytes:
                        raise HTTPException(413, f'Upload exceeds {max_mb} MiB')
                    output.write(chunk)
            _chown_1000(tmp)
            tmp.replace(target)
            return size
        finally:
            tmp.unlink(missing_ok=True)

    @app.post('/api/servers/{sid}/file', dependencies=[Depends(session)])
    def upload(sid: str, path: str, file: UploadFile = File(...)):
        row = get(sid)
        max_mb = int(os.getenv('UPLOAD_MAX_MB', '1024'))
        with lock(sid):
            try:
                size = _write_upload(runtime.data_path(sid, row['spec']), path, file, max_mb)
            except HTTPException:
                raise
            except (ValueError, OSError):
                raise HTTPException(400, 'Invalid or unwritable path')
        return {'bytes': size}

    @app.post('/api/servers/{sid}/files/upload', dependencies=[Depends(session)])
    def upload_multi(sid: str, dir: str = '.', files: list[UploadFile] = File(...)):
        row = get(sid)
        max_mb = int(os.getenv('UPLOAD_MAX_MB', '1024'))
        clean_dir = dir.strip().strip('/')
        if clean_dir == '':
            clean_dir = '.'
        uploaded = []
        with lock(sid):
            data_root = runtime.data_path(sid, row['spec'])
            for f in files:
                fname = f.filename or ''
                if '/' in fname or '\\' in fname or fname in {'', '.', '..'}:
                    raise HTTPException(400, 'Invalid upload filename')
                rel = fname if clean_dir == '.' else f'{clean_dir}/{fname}'
                try:
                    size = _write_upload(data_root, rel, f, max_mb)
                    uploaded.append({'name': fname, 'bytes': size})
                except HTTPException:
                    raise
                except (ValueError, OSError):
                    raise HTTPException(400, f'Invalid or unwritable path: {fname}')
        return {'uploaded': uploaded}

    @app.delete('/api/servers/{sid}/files', dependencies=[Depends(session)])
    def delete_file(sid: str, path: str):
        if path.strip() in {'', '.'}:
            raise HTTPException(400, 'Cannot delete data root')
        row = get(sid)
        with lock(sid):
            try:
                data_root = runtime.data_path(sid, row['spec'])
                target = safe_path(data_root, path)
                if target.resolve() == data_root.resolve():
                    raise ValueError('Cannot delete data root')
                if not target.exists():
                    raise HTTPException(404, 'Path not found')
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            except HTTPException:
                raise
            except (ValueError, OSError):
                raise HTTPException(400, 'Invalid path')
        return {'ok': True}

    @app.post('/api/servers/{sid}/files/mkdir', dependencies=[Depends(session)])
    def mkdir(sid: str, path: str):
        row = get(sid)
        with lock(sid):
            try:
                data_root = runtime.data_path(sid, row['spec'])
                target = safe_path(data_root, path)
                _mkdir_1000(target, data_root)
            except (ValueError, OSError):
                raise HTTPException(400, 'Invalid directory path')
        return {'ok': True}

    @app.post('/api/servers/{sid}/files/rename', dependencies=[Depends(session)])
    def rename_file(sid: str, body: RenameBody):
        row = get(sid)
        with lock(sid):
            try:
                data_root = runtime.data_path(sid, row['spec'])
                src = safe_path(data_root, body.source)
                dst = safe_path(data_root, body.target)
                if src.resolve() == data_root.resolve() or dst.resolve() == data_root.resolve():
                    raise ValueError('Cannot rename data root')
                if not src.exists():
                    raise HTTPException(404, 'Source path not found')
                if dst.exists():
                    raise HTTPException(409, 'Destination already exists')
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dst)
            except HTTPException:
                raise
            except (ValueError, OSError):
                raise HTTPException(400, 'Invalid rename path')
        return {'ok': True}

    @app.get('/api/servers/{sid}/files/text', dependencies=[Depends(session)])
    def read_text_file(sid: str, path: str):
        row = get(sid)
        try:
            with open_regular(runtime.data_path(sid, row['spec']), path) as stream:
                raw = stream.read(2 * 1024 * 1024 + 1)
        except (ValueError, OSError):
            raise HTTPException(404, 'File not found')
        if len(raw) > 2 * 1024 * 1024:
            raise HTTPException(413, 'File exceeds 2 MiB text editor limit')
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            raise HTTPException(415, 'File is not valid UTF-8 text')
        return {'path': path, 'content': text}

    @app.put('/api/servers/{sid}/files/text', dependencies=[Depends(session)])
    def write_text_file(sid: str, body: TextBody):
        row = get(sid)
        encoded = body.content.encode('utf-8')
        if len(encoded) > 2 * 1024 * 1024:
            raise HTTPException(413, 'Content exceeds 2 MiB limit')
        with lock(sid):
            try:
                data_root = runtime.data_path(sid, row['spec'])
                target = safe_path(data_root, body.path)
                _mkdir_1000(target.parent, data_root)
                tmp = target.parent / ('.edit-' + secrets.token_hex(8))
                try:
                    tmp.write_bytes(encoded)
                    _chown_1000(tmp)
                    tmp.replace(target)
                finally:
                    tmp.unlink(missing_ok=True)
            except (ValueError, OSError):
                raise HTTPException(400, 'Invalid or unwritable path')
        return {'bytes': len(encoded)}

    @app.post('/api/servers/{sid}/files/extract', dependencies=[Depends(session)])
    def extract_zip(sid: str, path: str):
        if not path.lower().endswith('.zip'):
            raise HTTPException(400, 'Only .zip archives can be extracted')
        row = get(sid)
        max_bytes = int(os.getenv('RESTORE_MAX_GB', '100')) * 1024**3
        with lock(sid):
            try:
                data_root = runtime.data_path(sid, row['spec'])
                archive_path = safe_path(data_root, path)
                if not archive_path.is_file():
                    raise HTTPException(404, 'Archive not found')
                dest_dir = archive_path.parent
                extracted_count = 0
                with zipfile.ZipFile(archive_path, 'r') as zf:
                    total = 0
                    infos = zf.infolist()
                    for info in infos:
                        member_name = info.filename
                        if not member_name or '\\' in member_name or member_name.startswith('/'):
                            raise ValueError('Invalid archive member path')
                        if stat.S_ISLNK(info.external_attr >> 16):
                            raise ValueError('Symlink entries are not allowed')
                        clean_name = member_name.rstrip('/')
                        if clean_name:
                            safe_path(dest_dir, clean_name)
                        total += info.file_size
                        if total > max_bytes:
                            raise ValueError('Archive exceeds maximum extracted size')
                    for info in infos:
                        clean_name = info.filename.rstrip('/')
                        if not clean_name:
                            continue
                        target = safe_path(dest_dir, clean_name)
                        if info.is_dir():
                            target.mkdir(parents=True, exist_ok=True)
                            _chown_1000(target)
                        else:
                            target.parent.mkdir(parents=True, exist_ok=True)
                            _chown_1000(target.parent)
                            tmp = target.parent / ('.extract-' + secrets.token_hex(8))
                            try:
                                with zf.open(info, 'r') as src_f, tmp.open('wb') as dst_f:
                                    shutil.copyfileobj(src_f, dst_f, length=65536)
                                tmp.chmod(0o644)
                                _chown_1000(tmp)
                                tmp.replace(target)
                                extracted_count += 1
                            finally:
                                tmp.unlink(missing_ok=True)
            except HTTPException:
                raise
            except (ValueError, zipfile.BadZipFile, OSError) as err:
                raise HTTPException(400, f'Extract failed: {err}')
        return {'extracted': extracted_count}

    @app.get('/api/servers/{sid}/backups', dependencies=[Depends(session)])
    def backups(sid: str):
        get(sid)
        folder = root / 'backups' / sid
        if not folder.is_dir():
            return []
        return [{'name': p.name, 'bytes': p.stat().st_size} for p in sorted(folder.glob('*.tar.gz'), reverse=True)]

    @app.get('/api/servers/{sid}/backups/{name}', dependencies=[Depends(session)])
    def download_backup(sid: str, name: str):
        get(sid)
        try:
            target = safe_path(root / 'backups' / sid, name)
        except ValueError:
            raise HTTPException(400, 'Invalid backup name')
        if not target.is_file() or not name.endswith('.tar.gz'):
            raise HTTPException(404, 'Backup not found')
        return FileResponse(target, filename=name)

    @app.delete('/api/servers/{sid}/backups/{name}', dependencies=[Depends(session)])
    def delete_backup(sid: str, name: str):
        get(sid)
        try:
            target = safe_path(root / 'backups' / sid, name)
        except ValueError:
            raise HTTPException(400, 'Invalid backup name')
        if not target.is_file() or not name.endswith('.tar.gz'):
            raise HTTPException(404, 'Backup not found')
        target.unlink()
        return {'ok': True}

    @app.post('/api/servers/{sid}/backups/{name}/restore', status_code=202, dependencies=[Depends(session)])
    def restore(sid: str, name: str):
        row = get(sid)
        try:
            archive_path = safe_path(root / 'backups' / sid, name)
        except ValueError:
            raise HTTPException(400, 'Invalid backup name')
        if not archive_path.is_file() or not name.endswith('.tar.gz'):
            raise HTTPException(404, 'Backup not found')
        if runtime.status(sid) not in {'exited', 'created', 'not-created'}:
            raise HTTPException(409, 'Stop the server before restoring')

        def run():
            if runtime.status(sid) not in {'exited', 'created', 'not-created'}:
                raise ValueError('Stop the server before restoring')
            runtime.stop_all(sid)
            data = runtime.data_path(sid, row['spec'])
            staging = data.parent / ('restore-' + secrets.token_hex(6))
            staging.mkdir()
            old = data.parent / ('previous-' + secrets.token_hex(6))
            try:
                total = 0
                with tarfile.open(archive_path, 'r:gz') as archive:
                    for member in archive:
                        if not (member.isdir() or member.isfile()):
                            raise ValueError('Unsupported archive entry')
                        if not member.name.startswith('data/') and member.name != 'data':
                            raise ValueError('Invalid backup layout')
                        safe_path(staging, member.name)
                        total += member.size
                        if total > int(os.getenv('RESTORE_MAX_GB', '100')) * 1024**3:
                            raise ValueError('Archive too large')
                        archive.extract(member, staging, filter='data')
                extracted = staging / 'data'
                if not extracted.is_dir():
                    raise ValueError('Backup has no data')
                for entry in extracted.rglob('*'):
                    _chown_1000(entry)
                _chown_1000(extracted)
                data.rename(old)
                try:
                    extracted.rename(data)
                    write_whitelist(sid, row['spec'])
                except BaseException:
                    if data.exists():
                        shutil.rmtree(data)
                    old.rename(data)
                    raise
                # Rebind containers to the new directory inode; remain stopped after restore.
                runtime.cleanup(sid)
                runtime.provision(sid, row['spec'], row['secret'], auto_start=False)
                shutil.rmtree(old)
            finally:
                shutil.rmtree(staging, ignore_errors=True)

        return schedule(sid, 'restoring', run)

    def _init_users_table():
        with store.db() as db:
            db.execute(
                'CREATE TABLE IF NOT EXISTS panel_users ('
                'username TEXT PRIMARY KEY, password_hash TEXT, '
                'permissions TEXT, server_ids TEXT, created_at REAL)'
            )

    @app.get('/api/users', dependencies=[Depends(session)])
    def list_panel_users():
        _init_users_table()
        with store.db() as db:
            rows = db.execute('SELECT username, permissions, server_ids, created_at FROM panel_users ORDER BY username').fetchall()
        return [
            {
                'username': r['username'],
                'permissions': json.loads(r['permissions'] or '[]'),
                'server_ids': json.loads(r['server_ids'] or '[]'),
                'created_at': r['created_at'],
            }
            for r in rows
        ]

    @app.post('/api/users', status_code=201, dependencies=[Depends(session)])
    def create_panel_user(body: dict):
        _init_users_table()
        username = str(body.get('username', '')).strip().lower()
        password = str(body.get('password', ''))
        if not re.fullmatch(r'[a-z][a-z0-9_-]{2,31}', username) or username == 'admin':
            raise HTTPException(400, 'Username must be 3-32 lowercase letters/numbers/underscores (not "admin")')
        if len(password) < 8:
            raise HTTPException(400, 'Password must be at least 8 characters')
        allowed_perms = {'view', 'modify', 'create', 'delete', 'manage_ips', 'manage_users'}
        perms = sorted(set(p for p in (body.get('permissions') or []) if p in allowed_perms))
        server_ids = [str(s).strip() for s in (body.get('server_ids') or []) if str(s).strip()]
        with store.db() as db:
            if db.execute('SELECT 1 FROM panel_users WHERE username=?', (username,)).fetchone():
                raise HTTPException(409, 'User already exists')
            db.execute(
                'INSERT INTO panel_users VALUES(?,?,?,?,?)',
                (username, hash_password(password), json.dumps(perms), json.dumps(server_ids), time.time()),
            )
        return {'username': username, 'permissions': perms, 'server_ids': server_ids}

    @app.put('/api/users/{username}', dependencies=[Depends(session)])
    def update_panel_user(username: str, body: dict):
        _init_users_table()
        username = username.strip().lower()
        allowed_perms = {'view', 'modify', 'create', 'delete', 'manage_ips', 'manage_users'}
        with store.db() as db:
            row = db.execute('SELECT * FROM panel_users WHERE username=?', (username,)).fetchone()
            if not row:
                raise HTTPException(404, 'User not found')
            pw_hash = row['password_hash']
            if body.get('password'):
                if len(str(body['password'])) < 8:
                    raise HTTPException(400, 'Password must be at least 8 characters')
                pw_hash = hash_password(str(body['password']))
            perms = json.loads(row['permissions'] or '[]')
            if 'permissions' in body:
                perms = sorted(set(p for p in (body.get('permissions') or []) if p in allowed_perms))
            sids = json.loads(row['server_ids'] or '[]')
            if 'server_ids' in body:
                sids = [str(s).strip() for s in (body.get('server_ids') or []) if str(s).strip()]
            db.execute(
                'UPDATE panel_users SET password_hash=?, permissions=?, server_ids=? WHERE username=?',
                (pw_hash, json.dumps(perms), json.dumps(sids), username),
            )
        return {'username': username, 'permissions': perms, 'server_ids': sids}

    @app.delete('/api/users/{username}', dependencies=[Depends(session)])
    def delete_panel_user(username: str):
        _init_users_table()
        with store.db() as db:
            cur = db.execute('DELETE FROM panel_users WHERE username=?', (username.strip().lower(),))
            if cur.rowcount == 0:
                raise HTTPException(404, 'User not found')
        return {'ok': True}

    @app.get('/api/settings/background', dependencies=[Depends(session)])
    def get_background():
        for ext, mime in (('png', 'image/png'), ('jpg', 'image/jpeg'), ('jpeg', 'image/jpeg'), ('webp', 'image/webp')):
            p = root / f'background.{ext}'
            if p.is_file():
                return FileResponse(p, media_type=mime)
        raise HTTPException(404, 'No background image')

    @app.post('/api/settings/background', dependencies=[Depends(session)])
    def upload_background(file: UploadFile = File(...)):
        fname = (file.filename or '').lower()
        ext = fname.rsplit('.', 1)[-1] if '.' in fname else ''
        if ext not in {'png', 'jpg', 'jpeg', 'webp'}:
            raise HTTPException(400, 'Supported formats: PNG, JPG, WEBP')
        data = file.file.read(15 * 1024 * 1024 + 1)
        if len(data) > 15 * 1024 * 1024:
            raise HTTPException(413, 'Background image exceeds 15 MiB')
        for old in ('png', 'jpg', 'jpeg', 'webp'):
            (root / f'background.{old}').unlink(missing_ok=True)
        (root / f'background.{ext}').write_bytes(data)
        store.set_setting('has_background_image', True)
        return {'ok': True, 'url': f'/api/settings/background?t={int(time.time())}'}

    @app.delete('/api/settings/background', dependencies=[Depends(session)])
    def delete_background():
        for old in ('png', 'jpg', 'jpeg', 'webp'):
            (root / f'background.{old}').unlink(missing_ok=True)
        store.set_setting('has_background_image', False)
        return {'ok': True}

    @app.get('/api/settings', dependencies=[Depends(session)])
    def get_settings():
        return {
            'version': __version__,
            'public_url': os.getenv('PANEL_PUBLIC_URL', ''),
            'public_game_host': public_game_host(),
            'upload_max_mb': int(os.getenv('UPLOAD_MAX_MB', '1024')),
            'global_rules': store.get_setting('global_rules', {'allow': [], 'deny': []}),
            'backup_defaults': store.get_setting('backup_defaults', {'interval_hours': 0, 'keep': 10}),
            'storage_watchdog': get_watchdog_config(),
            'admin_password_source': 'custom' if store.get_setting('admin_hash') else 'env',
        }

    @app.put('/api/settings/rules', dependencies=[Depends(session)])
    def put_global_rules(body: Rules):
        data = body.model_dump()
        store.set_setting('global_rules', data)
        for row in store.list():
            try:
                runtime.write_gateway(row['id'], row['spec']['rules'])
            except Exception:
                pass
        return data

    @app.put('/api/settings/backup-defaults', dependencies=[Depends(session)])
    def put_backup_defaults(body: BackupConfig):
        data = body.model_dump()
        store.set_setting('backup_defaults', data)
        return data

    @app.put('/api/settings/storage-watchdog', dependencies=[Depends(session)])
    def put_storage_watchdog(body: StorageWatchdogConfig):
        data = body.model_dump()
        store.set_setting('storage_watchdog', data)
        return data

    @app.post('/api/settings/admin-password', dependencies=[Depends(session)])
    def change_admin_password(body: AdminPasswordChange, request: Request, response: Response):
        if not verify_password(body.current, current_admin_hash()):
            raise HTTPException(401, 'Current password is incorrect')
        store.set_setting('admin_hash', hash_password(body.new))
        epoch = int(store.get_setting('session_epoch', 0)) + 1
        store.set_setting('session_epoch', epoch)
        issue_session_cookie(response)
        return {'ok': True}

    @app.post('/api/settings/sessions/revoke', dependencies=[Depends(session)])
    def revoke_sessions():
        epoch = int(store.get_setting('session_epoch', 0)) + 1
        store.set_setting('session_epoch', epoch)
        return {'ok': True}

    @app.get('/api/storage/slots', dependencies=[Depends(session)])
    def list_slots():
        fixed_dir = root / 'fixed'
        assigned = {}
        for row in store.list():
            sp = row['spec']
            if sp.get('storage') == 'fixed' and sp.get('fixed_slot'):
                assigned[sp['fixed_slot']] = {'server_id': row['id'], 'server_name': sp['name']}
        slots = []
        if fixed_dir.is_dir():
            for entry in sorted(fixed_dir.iterdir(), key=lambda p: p.name):
                if not entry.is_dir() or not SLOT_RE.fullmatch(entry.name):
                    continue
                mounted = os.path.ismount(entry)
                total = used = 0
                if mounted:
                    usage = shutil.disk_usage(entry)
                    total, used = usage.total, usage.used
                owner = assigned.get(entry.name)
                slots.append({
                    'name': entry.name,
                    'mounted': mounted,
                    'total_bytes': total,
                    'used_bytes': used,
                    'server_id': owner['server_id'] if owner else None,
                    'server_name': owner['server_name'] if owner else None,
                })
        return slots

    @app.post('/api/storage/slots', status_code=201, dependencies=[Depends(session)])
    def create_slot(body: SlotCreate):
        if (root / 'fixed' / body.name).exists() or (root / 'disks' / f'{body.name}.ext4').exists():
            raise HTTPException(409, 'Slot already exists')
        try:
            runtime.host_exec('fixed-volume.sh', body.name, str(body.gb), str(root))
        except ValueError as err:
            raise HTTPException(400, str(err))
        except Exception as err:
            raise HTTPException(500, f'Failed to provision fixed slot: {err}')
        return {'name': body.name, 'gb': body.gb}

    @app.delete('/api/storage/slots/{name}', dependencies=[Depends(session)])
    def delete_slot(name: str):
        if not SLOT_RE.fullmatch(name):
            raise HTTPException(400, 'Invalid slot name')
        for row in store.list():
            sp = row['spec']
            if sp.get('storage') == 'fixed' and sp.get('fixed_slot') == name:
                raise HTTPException(409, f"Slot is assigned to server {sp['name']}")
        try:
            runtime.host_exec('fixed-volume-remove.sh', name, str(root))
        except ValueError as err:
            raise HTTPException(400, str(err))
        except Exception as err:
            raise HTTPException(409, f'Could not remove slot: {err}')
        return {'ok': True}

    @app.get('/api/diagnostics', dependencies=[Depends(session)])
    def diagnostics():
        docker_info = {'ok': False, 'version': None}
        containers = []
        try:
            ver = runtime.client.version()
            docker_info = {'ok': True, 'version': ver.get('Version')}
            seen = set()
            items = list(runtime.client.containers.list(all=True, filters={'label': 'dev.minepanel.server'}))
            for extra_name in (os.getenv('PANEL_CONTAINER', 'minepanel'), 'minepanel-tunnel'):
                try:
                    items.append(runtime.client.containers.get(extra_name))
                except Exception:
                    pass
            for c in items:
                if c.id in seen:
                    continue
                seen.add(c.id)
                containers.append({
                    'name': c.name,
                    'status': c.status,
                    'started': (c.attrs.get('State') or {}).get('StartedAt', ''),
                })
        except Exception as err:
            docker_info['error'] = type(err).__name__

        du = shutil.disk_usage(root)
        return {
            'docker': docker_info,
            'containers': sorted(containers, key=lambda x: x['name']),
            'disk': {'total': du.total, 'used': du.used, 'free': du.free},
            'storage': compute_storage_breakdown(du),
            'memory': _read_proc_meminfo(),
        }

    @app.post('/api/diagnostics/prune-docker', dependencies=[Depends(session)])
    def prune_docker_endpoint():
        res = prune_docker_caches()
        du = shutil.disk_usage(root)
        return {**res, 'disk': {'total': du.total, 'used': du.used, 'free': du.free}, 'storage': compute_storage_breakdown(du)}

    @app.get('/api/diagnostics/tunnel-logs', dependencies=[Depends(session)])
    def tunnel_logs(tail: int = 100):
        tail = max(1, min(1000, tail))
        try:
            c = runtime.client.containers.get('minepanel-tunnel')
            return {'logs': c.logs(tail=tail).decode(errors='replace')}
        except Exception:
            raise HTTPException(503, 'Tunnel logs unavailable')

    @app.post('/api/auth/{sid}/challenge')
    def challenge(sid: str, body: Challenge, request: Request):
        t0 = time.perf_counter()
        server_auth(sid, request)
        rate(request, 'challenge', 240)
        try:
            uuid = str(UUID(body.uuid))
        except ValueError:
            raise HTTPException(400, 'Invalid UUID')
        with store.db() as db:
            if not db.execute('SELECT 1 FROM players WHERE server=? AND uuid=?', (sid, uuid)).fetchone():
                raise HTTPException(403, 'Player is not whitelisted')
            db.execute('DELETE FROM challenges WHERE expires<? OR (server=? AND uuid=?)', (time.time(), sid, uuid))
            nonce = secrets.token_urlsafe(32)
            db.execute('INSERT INTO challenges VALUES(?,?,?,?,NULL)', (nonce, sid, uuid, time.time() + 90))
        metrics.record_ticket_event(sid, 'challenge', (time.perf_counter() - t0) * 1000.0)
        return {'challenge': nonce, 'expires_in': 90}

    @app.post('/api/auth/login')
    def player_login(body: Login, request: Request):
        t0 = time.perf_counter()
        rate(request, 'player-login', 10)
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            record = db.execute(
                'SELECT * FROM players WHERE server=? AND uuid=? AND email=?',
                (body.server_id, body.uuid, body.email.strip().lower()),
            ).fetchone()
            valid = verify_password(body.password, record['password'] if record else dummy_hash)
            challenge_row = db.execute(
                'SELECT * FROM challenges WHERE id=? AND server=? AND uuid=? AND expires>? AND ticket IS NULL',
                (body.challenge, body.server_id, body.uuid, time.time()),
            ).fetchone()
            if not record or not valid or not challenge_row:
                raise HTTPException(401, 'Authentication failed or challenge expired')
            ticket = secrets.token_urlsafe(32)
            db.execute('UPDATE challenges SET ticket=? WHERE id=?', (hashlib.sha256(ticket.encode()).hexdigest(), body.challenge))
        metrics.record_ticket_event(body.server_id, 'login', (time.perf_counter() - t0) * 1000.0)
        return {'ticket': ticket}

    @app.post('/api/auth/{sid}/redeem')
    def redeem(sid: str, body: Redeem, request: Request):
        t0 = time.perf_counter()
        server_auth(sid, request)
        rate(request, 'redeem', 240)
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT * FROM challenges WHERE id=? AND server=? AND uuid=? AND expires>?',
                (body.challenge, sid, body.uuid, time.time()),
            ).fetchone()
            digest = hashlib.sha256(body.ticket.encode()).hexdigest()
            if not row or not row['ticket'] or not hmac.compare_digest(row['ticket'], digest):
                raise HTTPException(403, 'Invalid authentication ticket')
            db.execute('DELETE FROM challenges WHERE id=?', (body.challenge,))
        metrics.record_ticket_event(sid, 'redeem', (time.perf_counter() - t0) * 1000.0)
        return {'ok': True}

    app.add_middleware(BodyLimitMiddleware)

    protected_prefixes = ('/api/servers', '/api/settings', '/api/storage', '/api/diagnostics', '/api/mojang', '/api/library', '/api/versions')

    @app.middleware('http')
    async def security_headers(request, call_next):
        # Authenticate before multipart parsing can spool files to disk.
        try:
            path = request.url.path
            is_public_modpack = request.method in {'GET', 'HEAD'} and path.startswith('/api/servers/') and (
                path.endswith('/modpack.zip') or path.endswith('/installer')
            )
            if path.startswith(protected_prefixes) and not is_public_modpack:
                session(request)
        except HTTPException as error:
            response = JSONResponse({'detail': error.detail}, status_code=error.status_code)
        else:
            response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Referrer-Policy'] = 'no-referrer'
        if not request.url.path.startswith('/api/servers/') or '/bluemap/' not in request.url.path:
            response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self'; script-src 'self'; frame-src 'self' http: https:; frame-ancestors 'self'"
        response.headers['Cache-Control'] = 'no-store'
        return response

    app.mount('/', StaticFiles(directory=Path(__file__).parent / 'static', html=True), name='ui')
    return app
