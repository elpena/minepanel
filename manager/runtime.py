"""Docker operations. No arbitrary image, command, host path, or privilege supplied by API callers."""
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import warnings
from pathlib import Path
import docker
from docker.errors import NotFound
from .catalog import Catalog
from .rules import effective_rules
from .security import safe_path

with warnings.catch_warnings():
    warnings.simplefilter('ignore', DeprecationWarning)
    import crypt

LABEL = 'dev.minepanel.server'
SLOT_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')


def hash_sftp_password(password: str) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DeprecationWarning)
        return crypt.crypt(password, crypt.mksalt(crypt.METHOD_SHA512))


class Runtime:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.client = docker.from_env()
        self.panel = os.getenv('PANEL_CONTAINER', 'minepanel')
        self.bind_ip = os.getenv('GAME_BIND_IP', '0.0.0.0')
        self.global_rules = lambda: {'allow': [], 'deny': []}

    def container(self, sid, role='game'):
        return self.client.containers.get(f'mp-{sid}-{role}')

    def status(self, sid):
        try:
            c = self.container(sid)
            c.reload()
            return c.status
        except NotFound:
            return 'not-created'

    def ensure_image(self, image):
        try:
            self.client.images.get(image)
        except docker.errors.ImageNotFound:
            self.client.images.pull(image)

    def connect_panel(self, sid):
        net = self.client.networks.get(f'mp-{sid}')
        net.reload()
        panel = self.client.containers.get(self.panel)
        if panel.id not in (net.attrs.get('Containers') or {}):
            net.connect(panel, aliases=['panel-api'])

    def console(self, sid, command: str) -> tuple[int, str]:
        try:
            c = self.container(sid, 'game')
            c.reload()
        except NotFound:
            raise ValueError('Server container is not created')
        if c.status != 'running':
            raise ValueError('Server is not running')
        res = c.exec_run(['rcon-cli', command])
        output = (res.output or b'').decode(errors='replace')
        return res.exit_code, output

    def host_exec(self, script: str, *args: str):
        if script not in {'fixed-volume.sh', 'fixed-volume-remove.sh'}:
            raise ValueError('Unsupported host script')
        if not args or not SLOT_RE.fullmatch(str(args[0])):
            raise ValueError('Invalid fixed storage slot name')
        if script == 'fixed-volume.sh':
            if len(args) != 3:
                raise ValueError('Invalid arguments for fixed-volume.sh')
            try:
                gb = int(args[1])
            except (TypeError, ValueError):
                raise ValueError('Invalid slot capacity')
            if not (2 <= gb <= 10000):
                raise ValueError('Fixed storage capacity must be between 2 and 10000 GiB')
            if str(args[2]) != str(self.root):
                raise ValueError('Invalid storage root')
        else:
            if len(args) not in (2, 3) or str(args[1]) != str(self.root):
                raise ValueError('Invalid arguments for fixed-volume-remove.sh')
            if len(args) == 3 and str(args[2]) != '--force':
                raise ValueError('Unsupported flag')
        script_path = str(self.root / 'scripts' / script)
        image = os.getenv('MANAGER_IMAGE', 'minepanel-manager:local')
        return self.client.containers.run(
            image,
            ['nsenter', '-t', '1', '-m', '-u', '-i', '-n', '-p', '--', '/bin/bash', script_path, *[str(a) for a in args]],
            privileged=True,
            pid_mode='host',
            remove=True,
            stdout=True,
            stderr=True,
        )

    def _clear_managed_jars(self, directory: Path, data: Path):
        manifest = directory / 'managed-jars.json'
        if manifest.is_file():
            try:
                items = json.loads(manifest.read_text())
                for item in items:
                    target = safe_path(data, f"{item['folder']}/{item['name']}")
                    if target.is_file():
                        target.unlink()
            except (ValueError, KeyError, json.JSONDecodeError):
                pass
            manifest.unlink(missing_ok=True)

    def sync_managed_jars(self, sid: str, spec: dict, secret: str, data: Path | None = None) -> None:
        directory = self.root / 'servers' / sid
        directory.mkdir(parents=True, exist_ok=True)
        if data is None:
            data = self.data_path(sid, spec)
        self._clear_managed_jars(directory, data)
        copied = []
        if spec.get('require_mod'):
            catalog = Catalog(self.root / 'artifacts')
            entry = catalog.resolve(spec['engine'], spec['version'])
            folder_name = 'mods' if entry['loader'] in {'fabric', 'forge', 'neoforge'} else 'plugins'
            folder = safe_path(data, folder_name)
            folder.mkdir(exist_ok=True)
            os.chown(folder, 1000, 1000)
            for jar_name in entry['jars']:
                src = catalog.jars_dir / jar_name
                if not src.is_file():
                    raise ValueError(f'Missing authentication jar {jar_name}')
                dst = safe_path(folder, jar_name)
                shutil.copyfile(src, dst)
                os.chown(dst, 1000, 1000)
                copied.append({'folder': folder_name, 'name': jar_name})
            config = {
                'serverId': sid,
                'serverSecret': secret,
                'apiUrl': 'http://panel-api:8000',
                'publicUrl': os.environ['PANEL_PUBLIC_URL'],
            }
            target = safe_path(data, 'config/minepanel-auth.json')
            target.parent.mkdir(exist_ok=True)
            os.chown(target.parent, 1000, 1000)
            target.write_text(json.dumps(config))
            target.chmod(0o600)
            os.chown(target, 1000, 1000)

        lib_ids = spec.get('library_mods') or []
        if lib_ids and spec.get('engine') != 'VANILLA':
            lib_folder_name = 'plugins' if spec['engine'] in {'PAPER', 'SPONGEVANILLA'} else 'mods'
            lib_folder = safe_path(data, lib_folder_name)
            lib_folder.mkdir(exist_ok=True)
            os.chown(lib_folder, 1000, 1000)
            already = {c['name'] for c in copied if c['folder'] == lib_folder_name}
            for mid in lib_ids:
                meta_path = self.root / 'library' / mid / 'meta.json'
                if not meta_path.is_file():
                    continue
                meta = json.loads(meta_path.read_text())
                if meta.get('side') not in {'both', 'server'}:
                    continue
                fname = meta['filename']
                if fname in already:
                    continue
                src = self.root / 'library' / mid / fname
                if not src.is_file():
                    continue
                dst = safe_path(lib_folder, fname)
                shutil.copyfile(src, dst)
                os.chown(dst, 1000, 1000)
                copied.append({'folder': lib_folder_name, 'name': fname})
                already.add(fname)

        if copied:
            (directory / 'managed-jars.json').write_text(json.dumps(copied))

    def provision(self, sid, spec, secret, auto_start=True):
        directory = self.root / 'servers' / sid
        directory.mkdir(parents=True, exist_ok=True)
        data = directory / 'data'
        if data.is_symlink():
            raise ValueError('Data root cannot be a symlink')
        data.mkdir(parents=True, exist_ok=True)
        if spec['storage'] == 'fixed':
            slot = self.root / 'fixed' / spec['fixed_slot']
            if spec.get('fixed_auto') and not os.path.ismount(slot):
                self.host_exec('fixed-volume.sh', spec['fixed_slot'], str(spec['storage_gb']), str(self.root))
            # Deployment mounts are propagated into the manager; require real filesystem isolation.
            if not os.path.ismount(slot):
                raise ValueError('Fixed slot is not mounted; run deploy/fixed-volume.sh on the host first')
            capacity = shutil.disk_usage(slot).total
            expected = spec['storage_gb'] * 1024**3
            if not expected * .90 <= capacity <= expected * 1.01:
                raise ValueError('Fixed slot capacity does not match requested storage size')
            data = safe_path(slot, 'data')
            data.mkdir(exist_ok=True)
        (directory / 'storage.json').write_text(
            json.dumps({k: spec.get(k) for k in ('storage', 'storage_gb', 'fixed_slot', 'fixed_auto')})
        )
        os.chown(data, 1000, 1000)
        safe_path(data, 'whitelist.json').write_text(
            json.dumps([{'uuid': p['uuid'], 'name': p['name']} for p in spec['players']])
        )
        rcon_password = hmac.new(secret.encode(), b'rcon', hashlib.sha256).hexdigest()[:32]
        env = {
            'EULA': 'TRUE',
            'TYPE': spec['engine'],
            'VERSION': spec['version'],
            'MEMORY': f"{spec['memory_mb'] - max(512, spec['memory_mb'] // 4)}M",
            'ONLINE_MODE': 'TRUE' if spec.get('online_mode', True) else 'FALSE',
            'ENABLE_WHITELIST': 'TRUE',
            'ENFORCE_WHITELIST': 'TRUE',
            'ENABLE_RCON': 'TRUE',
            'RCON_PASSWORD': rcon_password,
            'UID': '1000',
            'GID': '1000',
        }
        version_keys = {
            'FORGE': 'FORGE_VERSION',
            'NEOFORGE': 'NEOFORGE_VERSION',
            'FABRIC': 'FABRIC_LOADER_VERSION',
            'PAPER': 'PAPER_BUILD',
            'QUILT': 'QUILT_LOADER_VERSION',
            'SPONGEVANILLA': 'SPONGEVERSION',
        }
        if spec.get('engine_version') and spec['engine'] in version_keys:
            env[version_keys[spec['engine']]] = spec['engine_version']

        self.sync_managed_jars(sid, spec, secret, data=data)

        self.client.networks.create(
            f'mp-{sid}', driver='bridge', labels={LABEL: sid}, options={'com.docker.network.bridge.enable_icc': 'true'}
        )
        self.connect_panel(sid)
        image = os.getenv(f"MC_IMAGE_JAVA{spec['java']}") or f"itzg/minecraft-server:java{spec['java']}"
        gateway_image = os.getenv('GATEWAY_IMAGE', 'minepanel-gateway:local')
        self.ensure_image(image)
        common = {
            'network': f'mp-{sid}',
            'detach': True,
            'restart_policy': {'Name': 'unless-stopped'},
            'labels': {LABEL: sid},
            'security_opt': ['no-new-privileges:true'],
            'log_config': docker.types.LogConfig(type='json-file', config={'max-size': '10m', 'max-file': '3'}),
        }
        self.client.containers.create(
            image,
            name=f'mp-{sid}-game',
            environment=env,
            volumes={str(data): {'bind': '/data', 'mode': 'rw'}},
            mem_limit=f"{spec['memory_mb']}m",
            memswap_limit=f"{spec['memory_mb']}m",
            nano_cpus=int(spec['cpus'] * 1e9),
            pids_limit=512,
            **common,
        )
        routes = [
            {'listen': p['host'], 'target': p['target'], 'protocol': p['protocol'], 'host': f'mp-{sid}-game'}
            for p in spec['ports']
        ]
        sftp_user = (spec.get('sftp_user') or 'minecraft').strip()
        sftp_key = spec.get('sftp_key', '')
        sftp_pw_hash = spec.get('sftp_password_hash', '')
        if sftp_key or sftp_pw_hash:
            hostkeys = directory / 'hostkeys'
            hostkeys.mkdir(exist_ok=True)
            for kind in ('ed25519', 'rsa'):
                keyfile = hostkeys / f'ssh_host_{kind}_key'
                if not keyfile.exists():
                    subprocess.run(
                        ['ssh-keygen', '-q', '-t', kind, '-N', '', '-f', str(keyfile)],
                        check=True,
                        capture_output=True,
                    )
            sftp_image = os.getenv('SFTP_IMAGE', 'atmoz/sftp:alpine')
            self.ensure_image(sftp_image)
            volumes = {str(data): {'bind': f'/home/{sftp_user}/data', 'mode': 'rw'}}
            if sftp_key:
                keys = directory / 'keys'
                keys.mkdir(exist_ok=True)
                (keys / 'user.pub').write_text(sftp_key + '\n')
                volumes[str(keys)] = {'bind': f'/home/{sftp_user}/.ssh/keys', 'mode': 'ro'}
            for keyfile in hostkeys.glob('*_key'):
                volumes[str(keyfile)] = {'bind': '/etc/ssh/' + keyfile.name, 'mode': 'ro'}
            sftp_cmd = [f'{sftp_user}:{sftp_pw_hash}:e:1000:1000'] if sftp_pw_hash else [f'{sftp_user}::1000:1000']
            self.client.containers.create(
                sftp_image,
                name=f'mp-{sid}-sftp',
                command=sftp_cmd,
                volumes=volumes,
                mem_limit='128m',
                nano_cpus=500000000,
                pids_limit=64,
                **common,
            )
            routes.append({'listen': spec['sftp_port'], 'target': 22, 'protocol': 'tcp', 'host': f'mp-{sid}-sftp'})
        self.write_gateway(sid, spec['rules'], routes)
        publications = {f"{r['listen']}/{r['protocol']}": (self.bind_ip, r['listen']) for r in routes}
        self.client.containers.create(
            gateway_image,
            name=f'mp-{sid}-edge',
            volumes={str(directory / 'edge'): {'bind': '/config', 'mode': 'ro'}},
            ports=publications,
            read_only=True,
            cap_drop=['ALL'],
            user='65534:65534',
            mem_limit='256m',
            nano_cpus=1000000000,
            pids_limit=64,
            **common,
        )
        if auto_start:
            self.start(sid)

    def write_gateway(self, sid, rules, routes=None):
        folder = self.root / 'servers' / sid / 'edge'
        folder.mkdir(exist_ok=True)
        if routes is None:
            routes = json.loads((folder / 'config.json').read_text())['routes']
        global_fn = getattr(self, 'global_rules', lambda: {'allow': [], 'deny': []})
        merged_rules = effective_rules(rules, global_fn())
        tmp = folder / 'config.tmp'
        tmp.write_text(json.dumps({'rules': merged_rules, 'routes': routes}))
        tmp.replace(folder / 'config.json')

    def data_path(self, sid, spec):
        if spec['storage'] == 'fixed':
            slot = self.root / 'fixed' / spec['fixed_slot']
            if not os.path.ismount(slot):
                raise ValueError('Fixed storage is not mounted; refusing access to protect the world')
            return safe_path(slot, 'data')
        return safe_path(self.root / 'servers' / sid, 'data')

    def start(self, sid):
        spec = json.loads((self.root / 'servers' / sid / 'storage.json').read_text())
        if not self.data_path(sid, spec).is_dir():
            raise ValueError('Server data is missing; refusing to create an empty world')
        self.connect_panel(sid)
        for role in ('game', 'sftp', 'edge'):
            try:
                self.container(sid, role).start()
            except NotFound:
                if role != 'sftp':
                    raise

    def stop(self, sid):
        try:
            self.container(sid, 'game').stop(timeout=90)
        except NotFound:
            pass

    def kill(self, sid):
        try:
            self.container(sid, 'game').kill()
        except NotFound:
            pass

    def stop_all(self, sid):
        # Close entry points before stopping the game.
        for role in ('edge', 'sftp', 'game'):
            try:
                self.container(sid, role).stop(timeout=90 if role == 'game' else 5)
            except NotFound:
                pass

    def cleanup(self, sid):
        for role in ('edge', 'sftp', 'game'):
            try:
                self.container(sid, role).remove(force=True)
            except NotFound:
                pass
        try:
            net = self.client.networks.get(f'mp-{sid}')
            try:
                net.disconnect(self.panel, force=True)
            except docker.errors.APIError:
                pass
            net.remove()
        except NotFound:
            pass

    def prune_backups(self, sid, keep: int | None):
        if keep is None or keep < 1:
            return
        folder = self.root / 'backups' / sid
        if not folder.is_dir():
            return
        archives = sorted(folder.glob('*.tar.gz'), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        for old in archives[keep:]:
            old.unlink(missing_ok=True)

    def _archive_data(self, sid, spec, temporary: Path):
        data = self.data_path(sid, spec)

        def regular(info):
            if not (info.isfile() or info.isdir()):
                return None
            return info

        with tarfile.open(temporary, 'w:gz') as archive:
            archive.add(data, arcname='data', filter=regular)

    def backup(self, sid, spec, keep=None):
        running = self.status(sid) == 'running'
        folder = self.root / 'backups' / sid
        folder.mkdir(parents=True, exist_ok=True)
        name = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()) + '-' + os.urandom(3).hex() + '.tar.gz'
        temporary = folder / (name + '.partial')

        use_online = False
        if running:
            try:
                code, _ = self.console(sid, 'save-off')
                if code != 0:
                    raise RuntimeError('save-off failed')
                code2, _ = self.console(sid, 'save-all flush')
                if code2 != 0:
                    raise RuntimeError('save-all failed')
                time.sleep(3)
                use_online = True
            except Exception:
                use_online = False

        if use_online:
            try:
                self._archive_data(sid, spec, temporary)
                temporary.replace(folder / name)
            finally:
                temporary.unlink(missing_ok=True)
                try:
                    self.console(sid, 'save-on')
                except Exception:
                    pass
        else:
            # Offline snapshot; always restore the prior running state.
            try:
                self.stop_all(sid)
                self._archive_data(sid, spec, temporary)
                temporary.replace(folder / name)
            finally:
                temporary.unlink(missing_ok=True)
                if running:
                    self.start(sid)
        self.prune_backups(sid, keep)
        return name
