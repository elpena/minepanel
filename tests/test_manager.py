import io
import json
import os
import shutil
import stat
import tarfile
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import manager.app as app_mod
from gateway.gateway import permitted
from manager.app import create_app
from manager.catalog import Catalog
from manager.rules import effective_rules, parse_entries
from manager.security import hash_password, safe_path, verify_password

UUID = '3d0d12f8-9cd0-4a4a-8cb2-052969c578a2'
UUID2 = '069a79f4-44e9-4726-a5be-fca90e38aaf5'
PLAYER = {'name': 'Alex', 'uuid': UUID, 'email': 'alex@example.com', 'password': 'long-player-password'}
PLAYER2 = {'name': 'Notch', 'uuid': UUID2, 'email': 'notch@example.com', 'password': 'long-player-password-2'}


class FakeRuntime:
    def __init__(self, root):
        self.root = root
        self.states = {}
        self.calls = []
        self.commands = []
        self.global_rules = lambda: {'allow': [], 'deny': []}

    def status(self, sid):
        return self.states.get(sid, 'not-created')

    def connect_panel(self, sid):
        pass

    def data_path(self, sid, spec):
        return self.root / 'servers' / sid / 'data'

    def provision(self, sid, spec, secret, auto_start=True):
        path = self.data_path(sid, spec)
        path.mkdir(parents=True, exist_ok=True)
        (path / 'whitelist.json').write_text(json.dumps(spec['players']))
        self.sync_managed_jars(sid, spec, secret, data=path)
        self.write_gateway(sid, spec['rules'])
        self.states[sid] = 'running' if auto_start else 'created'
        self.calls.append(('provision', sid, dict(spec)))

    def sync_managed_jars(self, sid, spec, secret, data=None):
        directory = self.root / 'servers' / sid
        directory.mkdir(parents=True, exist_ok=True)
        if data is None:
            data = self.data_path(sid, spec)
        data.mkdir(parents=True, exist_ok=True)
        manifest = directory / 'managed-jars.json'
        if manifest.is_file():
            for item in json.loads(manifest.read_text()):
                target = data / item['folder'] / item['name']
                target.unlink(missing_ok=True)
            manifest.unlink(missing_ok=True)
        copied = []
        if spec.get('require_mod'):
            cat = Catalog(self.root / 'artifacts')
            entry = cat.resolve(spec['engine'], spec['version'])
            folder_name = 'mods' if entry['loader'] in {'fabric', 'forge', 'neoforge'} else 'plugins'
            folder = data / folder_name
            folder.mkdir(parents=True, exist_ok=True)
            for j in entry['jars']:
                shutil.copyfile(cat.jars_dir / j, folder / j)
                copied.append({'folder': folder_name, 'name': j})
        for mid in (spec.get('library_mods') or []):
            meta_p = self.root / 'library' / mid / 'meta.json'
            if not meta_p.is_file():
                continue
            meta = json.loads(meta_p.read_text())
            if meta['side'] not in {'both', 'server'}:
                continue
            folder_name = 'plugins' if spec['engine'] in {'PAPER', 'SPONGEVANILLA'} else 'mods'
            folder = data / folder_name
            folder.mkdir(parents=True, exist_ok=True)
            dst = folder / meta['filename']
            if not dst.exists():
                shutil.copyfile(self.root / 'library' / mid / meta['filename'], dst)
                copied.append({'folder': folder_name, 'name': meta['filename']})
        if copied:
            manifest.write_text(json.dumps(copied))

    def write_gateway(self, sid, rules):
        folder = self.root / 'servers' / sid / 'edge'
        folder.mkdir(parents=True, exist_ok=True)
        merged = effective_rules(rules, self.global_rules())
        (folder / 'config.json').write_text(json.dumps(merged))

    def console(self, sid, command):
        if self.status(sid) != 'running':
            raise ValueError('Server is not running')
        self.commands.append((sid, command))
        return 0, f'executed: {command}'

    def start(self, sid):
        self.states[sid] = 'running'

    def stop(self, sid):
        self.states[sid] = 'exited'

    def stop_all(self, sid):
        self.states[sid] = 'exited'
        self.calls.append(('stop_all', sid))

    def cleanup(self, sid):
        self.states.pop(sid, None)
        self.calls.append(('cleanup', sid))

    def prune_backups(self, sid, keep):
        if keep is None or keep < 1:
            return
        folder = self.root / 'backups' / sid
        if not folder.is_dir():
            return
        files = sorted(folder.glob('*.tar.gz'), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        for old in files[keep:]:
            old.unlink(missing_ok=True)

    def backup(self, sid, spec, keep=None):
        self.calls.append(('backup', sid, keep))
        folder = self.root / 'backups' / sid
        folder.mkdir(parents=True, exist_ok=True)
        name = f'backup-{len(list(folder.glob("*.tar.gz"))) + 1}.tar.gz'
        (folder / name).write_bytes(b'gz')
        self.prune_backups(sid, keep)
        return name

    def host_exec(self, script, *args):
        self.calls.append(('host_exec', script, args))
        return b'ok'

    def container_stats(self, sid):
        n = getattr(self, '_stat_n', 0) + 1
        self._stat_n = n
        return {
            'cpu_stats': {'cpu_usage': {'total_usage': n * 500_000_000}, 'system_cpu_usage': n * 2_000_000_000, 'online_cpus': 2,
                          'throttling_data': {'throttled_periods': 3}},
            'memory_stats': {'usage': 1_200_000_000, 'limit': 4 * 1024**3, 'stats': {'inactive_file': 200_000_000}},
            'networks': {'eth0': {'rx_bytes': n * 30_000, 'tx_bytes': n * 90_000}},
            'blkio_stats': {'io_service_bytes_recursive': [{'op': 'read', 'value': n * 1000}, {'op': 'write', 'value': n * 4000}]},
        }

    def tick_sample(self, sid):
        return {'tick_avg_ms': 0.6, 'tick_p50_ms': 0.6, 'tick_p95_ms': 1.0, 'tick_p99_ms': 4.9, 'tps': 20.0,
                'ping_ms': 0.4, 'rcon_ms': 0.3, 'players_online': 1, 'players_max': 20}


def write_sample_catalog(root: Path):
    jars_dir = root / 'artifacts' / 'jars'
    jars_dir.mkdir(parents=True, exist_ok=True)
    for name in ('minepanel-fabric-1.21.1.jar', 'fabric-api-0.102.1+1.21.1.jar', 'minepanel-paper.jar'):
        (jars_dir / name).write_bytes(b'jar')
    catalog = {
        'entries': [
            {
                'loader': 'fabric',
                'mc': ['1.21.1'],
                'jars': ['minepanel-fabric-1.21.1.jar', 'fabric-api-0.102.1+1.21.1.jar'],
                'client': True,
                'min_java': 21,
                'loader_version': '0.16.10',
            },
            {
                'loader': 'paper',
                'mc_min': '1.20.1',
                'jars': ['minepanel-paper.jar'],
                'client': False,
                'min_java': 17,
            },
        ],
        'unsupported': [
            {'loader': 'forge', 'mc': '1.20.6', 'reason': 'build failed in test'},
        ],
    }
    (root / 'artifacts' / 'catalog.json').write_text(json.dumps(catalog))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'a-secure-admin-password')
    monkeypatch.setenv('PANEL_SESSION_SECRET', 'x' * 40)
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('PANEL_PUBLIC_URL', 'https://panel.example.com')
    monkeypatch.setenv('BACKUP_SCHEDULER', '0')
    monkeypatch.setenv('METRICS_COLLECTOR', '0')
    write_sample_catalog(tmp_path)
    runtime = FakeRuntime(tmp_path)
    app = create_app(tmp_path, runtime)
    with TestClient(app, headers={'Origin': 'http://testserver'}) as client:
        yield client, app, runtime, tmp_path
    app.state.executor.shutdown(wait=True)


def login(client, password='a-secure-admin-password'):
    assert client.post('/api/session', json={'password': password}).status_code == 200


def wait_ready(app, sid):
    for _ in range(150):
        try:
            row = app.state.store.get(sid)
        except KeyError:
            return None
        if row['state'] in {'ready'} or row['state'].startswith('error'):
            return row['state']
        time.sleep(0.01)
    raise AssertionError('Operation did not finish')


def create(setup, **overrides):
    client, app, runtime, root = setup
    login(client)
    result = client.post('/api/servers', json={'name': 'Test world', 'eula': True, 'players': [PLAYER], **overrides})
    assert result.status_code == 202, result.text
    sid = result.json()['id']
    assert wait_ready(app, sid) == 'ready'
    return sid


def test_admin_auth_and_csrf(setup):
    client, *_ = setup
    assert client.get('/api/servers').status_code == 401
    assert client.get('/api/settings').status_code == 401
    assert client.post('/api/session', headers={'Origin': 'https://evil.example'}, json={'password': 'a-secure-admin-password'}).status_code == 403
    login(client)
    assert client.get('/api/servers').status_code == 200
    assert client.post('/api/servers', headers={'Origin': 'https://evil.example'}, json={'name': 'bad', 'eula': True}).status_code == 403


def test_create_whitelist_and_no_plaintext_password(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    assert runtime.status(sid) == 'running'
    response = client.get('/api/servers').json()[0]
    assert 'secret' not in response
    assert 'password' not in response['spec']['players'][0]
    assert 'email' not in response['spec']['players'][0]
    assert 'sftp_password_hash' not in response['spec']
    assert 'join' in response
    with app.state.store.db() as db:
        row = db.execute('SELECT password FROM players').fetchone()
        assert row[0] != PLAYER['password'] and verify_password(PLAYER['password'], row[0])
        assert PLAYER['password'] not in db.execute('SELECT spec FROM servers').fetchone()[0]


def test_port_and_fixed_slot_collisions(setup):
    create(setup)
    client, *_ = setup
    assert client.post('/api/servers', json={'name': 'Conflict', 'eula': True}).status_code == 409


def test_delete_server_and_keep_backups(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    backup_dir = root / 'backups' / sid
    backup_dir.mkdir(parents=True)
    (backup_dir / 'test.tar.gz').write_bytes(b'data')

    res = client.delete(f'/api/servers/{sid}', params={'keep_backups': 'true'})
    assert res.status_code == 202
    assert wait_ready(app, sid) is None
    assert not (root / 'servers' / sid).exists()
    assert (backup_dir / 'test.tar.gz').exists()

    sid2 = create(setup)
    backup_dir2 = root / 'backups' / sid2
    backup_dir2.mkdir(parents=True)
    (backup_dir2 / 'test2.tar.gz').write_bytes(b'data')
    res2 = client.delete(f'/api/servers/{sid2}', params={'keep_backups': 'false'})
    assert res2.status_code == 202
    assert wait_ready(app, sid2) is None
    assert not backup_dir2.exists()


def test_patch_server_name_vs_reconfigure_and_port_self_ignore(setup):
    sid = create(setup)
    sid2 = create(setup, ports=[{'host': 25566, 'target': 25565, 'protocol': 'tcp'}])
    client, app, runtime, root = setup

    # Name-only patch succeeds while running (HTTP 200) without reconfiguring.
    r_name = client.patch(f'/api/servers/{sid}', json={'name': 'Renamed world'})
    assert r_name.status_code == 200
    assert r_name.json()['spec']['name'] == 'Renamed world'
    assert runtime.status(sid) == 'running'

    # Resource change while running -> 409.
    assert client.patch(f'/api/servers/{sid}', json={'memory_mb': 2048}).status_code == 409

    # Port collision with another server -> 409, keeping own port -> 202.
    runtime.stop(sid)
    assert client.patch(f'/api/servers/{sid}', json={'ports': [{'host': 25566, 'target': 25565, 'protocol': 'tcp'}]}).status_code == 409
    r_mem = client.patch(f'/api/servers/{sid}', json={'memory_mb': 2048, 'ports': [{'host': 25565, 'target': 25565, 'protocol': 'tcp'}]})
    assert r_mem.status_code == 202
    assert wait_ready(app, sid) == 'ready'
    assert app.state.store.get(sid)['spec']['memory_mb'] == 2048
    assert runtime.status(sid) == 'created'


def test_file_traversal_symlinks_and_running_upload(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    url = f'/api/servers/{sid}/file'
    # Uploads are now allowed while running.
    assert client.post(url, params={'path': 'mods/live.jar'}, files={'file': ('live.jar', b'live')}).status_code == 200
    runtime.stop(sid)
    assert client.post(url, params={'path': '../escape'}, files={'file': ('x', b'payload')}).status_code == 400
    data = runtime.data_path(sid, {})
    (data / 'link').symlink_to(root)
    assert client.post(url, params={'path': 'link/escape'}, files={'file': ('x', b'payload')}).status_code == 400
    assert client.post(url, params={'path': 'mods/test.jar'}, files={'file': ('test.jar', b'payload')}).status_code == 200
    assert client.get(url, params={'path': 'mods/test.jar'}).content == b'payload'


def test_file_operations_mkdir_rename_delete_text_extract(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    data = runtime.data_path(sid, {})

    assert client.post(f'/api/servers/{sid}/files/mkdir', params={'path': 'config/sub'}).status_code == 200
    assert (data / 'config' / 'sub').is_dir()

    # Multi-file upload
    r_up = client.post(
        f'/api/servers/{sid}/files/upload',
        params={'dir': 'config/sub'},
        files=[('files', ('a.txt', b'hello')), ('files', ('bin.dat', b'\xff\xfe\x00'))],
    )
    assert r_up.status_code == 200
    assert len(r_up.json()['uploaded']) == 2

    # Text read/edit and binary rejection (415)
    assert client.get(f'/api/servers/{sid}/files/text', params={'path': 'config/sub/a.txt'}).json()['content'] == 'hello'
    assert client.get(f'/api/servers/{sid}/files/text', params={'path': 'config/sub/bin.dat'}).status_code == 415
    assert client.put(f'/api/servers/{sid}/files/text', json={'path': 'config/sub/a.txt', 'content': 'updated'}).status_code == 200
    assert (data / 'config' / 'sub' / 'a.txt').read_text() == 'updated'

    # Rename & conflict
    assert client.post(f'/api/servers/{sid}/files/rename', json={'source': 'config/sub/a.txt', 'target': 'config/sub/b.txt'}).status_code == 200
    assert client.post(f'/api/servers/{sid}/files/rename', json={'source': 'config/sub/b.txt', 'target': 'config/sub/bin.dat'}).status_code == 409

    # Delete cannot delete '.'
    assert client.delete(f'/api/servers/{sid}/files', params={'path': '.'}).status_code == 400
    assert client.delete(f'/api/servers/{sid}/files', params={'path': 'config/sub/b.txt'}).status_code == 200

    # Valid zip extract
    good_zip = io.BytesIO()
    with zipfile.ZipFile(good_zip, 'w') as zf:
        zf.writestr('pack/mod.txt', 'ok')
    (data / 'pack.zip').write_bytes(good_zip.getvalue())
    assert client.post(f'/api/servers/{sid}/files/extract', params={'path': 'pack.zip'}).status_code == 200
    assert (data / 'pack' / 'mod.txt').read_text() == 'ok'

    # Zip-slip rejected
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, 'w') as zf:
        zf.writestr('../evil.txt', 'bad')
    (data / 'bad.zip').write_bytes(bad_zip.getvalue())
    assert client.post(f'/api/servers/{sid}/files/extract', params={'path': 'bad.zip'}).status_code == 400
    assert not (data.parent / 'evil.txt').exists()

    # Symlink zip rejected
    sym_zip = io.BytesIO()
    with zipfile.ZipFile(sym_zip, 'w') as zf:
        zi = zipfile.ZipInfo('sym')
        zi.create_system = 3
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(zi, '/etc/passwd')
    (data / 'sym.zip').write_bytes(sym_zip.getvalue())
    assert client.post(f'/api/servers/{sid}/files/extract', params={'path': 'sym.zip'}).status_code == 400


def test_player_live_crud_and_whitelist_reload(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    assert client.post(f'/api/servers/{sid}/players', json=PLAYER2).status_code == 201
    assert (sid, 'whitelist reload') in runtime.commands
    assert len(client.get(f'/api/servers/{sid}/players').json()) == 2

    assert client.put(f'/api/servers/{sid}/players/{UUID2}', json={'password': 'new-long-player-password'}).status_code == 200
    assert client.delete(f'/api/servers/{sid}/players/{UUID2}').status_code == 200
    assert (sid, 'kick Notch Removed from whitelist') in runtime.commands
    assert client.put(f'/api/servers/{sid}/players', json=[]).status_code == 200
    assert json.loads((runtime.data_path(sid, {}) / 'whitelist.json').read_text()) == []


def test_mojang_lookup_and_blank_uuid(setup, monkeypatch):
    client, app, runtime, root = setup
    login(client)
    monkeypatch.setattr(app_mod, 'lookup_uuid', lambda name: {'name': name, 'uuid': UUID2})
    res = client.get('/api/mojang/Notch')
    assert res.status_code == 200
    assert res.json()['uuid'] == UUID2

    p_no_uuid = {'name': 'Notch', 'uuid': '', 'email': 'notch@example.com', 'password': 'long-player-password-2'}
    r = client.post('/api/servers', json={'name': 'MojangAuto', 'eula': True, 'players': [p_no_uuid]})
    assert r.status_code == 202
    sid = r.json()['id']
    assert wait_ready(app, sid) == 'ready'
    assert client.get(f'/api/servers/{sid}/players').json()[0]['uuid'] == UUID2


def test_rules_ip_range_and_global_merge(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    endpoint = f'/api/servers/{sid}/rules'
    assert client.put(endpoint, json={'allow': ['10.0.0.10-10.0.0.13'], 'deny': ['192.168.10.4']}).status_code == 200
    assert client.get(f'/api/servers/{sid}').json()['spec']['rules']['allow'] == ['10.0.0.10/31', '10.0.0.12/31']
    assert client.put(endpoint, json={'allow': ['vlan100']}).status_code == 422

    # Global rules merge: deny union, server allow overrides non-empty, empty server allow inherits global allow
    assert client.put('/api/settings/rules', json={'allow': ['172.16.0.0/16'], 'deny': ['203.0.113.5']}).status_code == 200
    cfg = json.loads((root / 'servers' / sid / 'edge' / 'config.json').read_text())
    assert cfg['allow'] == ['10.0.0.10/31', '10.0.0.12/31']
    assert cfg['deny'] == ['203.0.113.5/32', '192.168.10.4/32']

    assert client.put(endpoint, json={'allow': [], 'deny': []}).status_code == 200
    cfg2 = json.loads((root / 'servers' / sid / 'edge' / 'config.json').read_text())
    assert cfg2['allow'] == ['172.16.0.0/16']
    assert cfg2['deny'] == ['203.0.113.5/32']


def test_admin_password_change_and_session_revoke(setup):
    client, *_ = setup
    login(client)
    assert client.post('/api/settings/admin-password', json={'current': 'wrong-password-1234', 'new': 'new-admin-password-5678'}).status_code == 401
    old_cookie = client.cookies.get('panel_session')

    r = client.post('/api/settings/admin-password', json={'current': 'a-secure-admin-password', 'new': 'new-admin-password-5678'})
    assert r.status_code == 200
    new_cookie = client.cookies.get('panel_session')
    assert new_cookie and new_cookie != old_cookie

    # New cookie works; old cookie rejected; old password rejected
    assert client.get('/api/servers').status_code == 200
    assert client.get('/api/servers', cookies={'panel_session': old_cookie}).status_code == 401
    assert client.post('/api/session', json={'password': 'a-secure-admin-password'}).status_code == 401

    # Revoke all sessions invalidates current cookie
    assert client.post('/api/settings/sessions/revoke').status_code == 200
    assert client.get('/api/servers').status_code == 401
    login(client, 'new-admin-password-5678')
    assert client.get('/api/servers').status_code == 200


def test_backup_delete_and_prune(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    folder = root / 'backups' / sid
    folder.mkdir(parents=True)
    for i in range(4):
        p = folder / f'b{i}.tar.gz'
        p.write_bytes(b'z')
        os.utime(p, (1000 + i * 10, 1000 + i * 10))
    runtime.prune_backups(sid, 2)
    remaining = sorted(p.name for p in folder.glob('*.tar.gz'))
    assert remaining == ['b2.tar.gz', 'b3.tar.gz']
    assert client.delete(f'/api/servers/{sid}/backups/b2.tar.gz').status_code == 200
    assert not (folder / 'b2.tar.gz').exists()


def test_downloads_and_catalog_resolution(setup):
    client, app, runtime, root = setup
    cat = Catalog(root / 'artifacts')
    assert cat.resolve('FABRIC', '1.21.1')['loader'] == 'fabric'
    assert cat.resolve('PAPER', '1.21.4')['loader'] == 'paper'
    with pytest.raises(ValueError, match='Vanilla'):
        cat.resolve('VANILLA', '1.21.1')

    dl = client.get('/api/downloads')
    assert dl.status_code == 200
    assert len(dl.json()['entries']) == 2
    assert client.get('/downloads/minepanel-fabric-1.21.1.jar').status_code == 200
    assert client.get('/downloads/not-in-catalog.jar').status_code == 404
    assert client.get('/downloads/..%2Fpanel.sqlite').status_code == 404


def test_engine_auth_rejects_unsupported_adapters(setup):
    client, *_ = setup
    login(client)
    for engine in ['VANILLA', 'NEOFORGE']:
        assert client.post('/api/servers', json={'name': 'Unsupported', 'eula': True, 'engine': engine, 'require_mod': True}).status_code == 400
    assert client.post('/api/servers', json={'name': 'No EULA'}).status_code == 422


def test_auth_tickets_are_bound_one_use_and_secret_protected(setup):
    client, app, runtime, root = setup
    sid = create(setup, engine='FABRIC', require_mod=True)
    secret = app.state.store.get(sid)['secret']
    headers = {'X-Server-Key': secret}
    endpoint = f'/api/auth/{sid}'
    assert client.post(endpoint + '/challenge', json={'uuid': UUID}).status_code == 401
    assert client.post(endpoint + '/challenge', headers=headers, json={'uuid': '00000000-0000-0000-0000-000000000001'}).status_code == 403
    nonce = client.post(endpoint + '/challenge', headers=headers, json={'uuid': UUID}).json()['challenge']
    payload = {'server_id': sid, 'uuid': UUID, 'challenge': nonce, 'email': PLAYER['email'], 'password': 'wrong'}
    assert client.post('/api/auth/login', json=payload).status_code == 401
    payload['password'] = PLAYER['password']
    ticket = client.post('/api/auth/login', json=payload).json()['ticket']
    assert client.post('/api/auth/login', json=payload).status_code == 401
    body = {'uuid': UUID, 'challenge': nonce, 'ticket': ticket}
    assert client.post(endpoint + '/redeem', headers=headers, json=body | {'uuid': '00000000-0000-0000-0000-000000000001'}).status_code == 403
    assert client.post(endpoint + '/redeem', headers=headers, json=body).status_code == 200
    assert client.post(endpoint + '/redeem', headers=headers, json=body).status_code == 403


def test_expired_challenge_rejected(setup):
    client, app, runtime, root = setup
    sid = create(setup, engine='FABRIC', require_mod=True)
    headers = {'X-Server-Key': app.state.store.get(sid)['secret']}
    nonce = client.post(f'/api/auth/{sid}/challenge', headers=headers, json={'uuid': UUID}).json()['challenge']
    with app.state.store.db() as db:
        db.execute('UPDATE challenges SET expires=0')
    assert client.post('/api/auth/login', json={'server_id': sid, 'uuid': UUID, 'challenge': nonce, 'email': PLAYER['email'], 'password': PLAYER['password']}).status_code == 401


def test_cidr_gateway_deny_precedence_and_ipv6():
    rules = {'allow': ['10.0.0.0/8', '2001:db8::/32'], 'deny': ['10.1.0.0/16']}
    assert permitted('10.2.3.4', rules)
    assert not permitted('10.1.3.4', rules)
    assert not permitted('192.168.1.1', rules)
    assert permitted('2001:db8::1', rules)
    assert permitted('::ffff:10.2.3.4', rules)
    assert permitted('203.0.113.1', {'allow': [], 'deny': []})


def test_safe_path_and_scrypt(tmp_path):
    for name in ['../escape', '/etc/passwd', 'a/../../escape']:
        with pytest.raises(ValueError):
            safe_path(tmp_path, name)
    value = hash_password('long-password')
    assert verify_password('long-password', value)
    assert not verify_password('different-password', value)


def test_restore_rejects_archive_traversal_and_preserves_data(setup):
    client, app, runtime, root = setup
    sid = create(setup)
    runtime.stop(sid)
    data = runtime.data_path(sid, {})
    (data / 'level.dat').write_bytes(b'original world')
    folder = root / 'backups' / sid
    folder.mkdir(parents=True)
    with tarfile.open(folder / 'malicious.tar.gz', 'w:gz') as archive:
        info = tarfile.TarInfo('data/../../escape')
        info.size = 6
        archive.addfile(info, io.BytesIO(b'attack'))
    response = client.post(f'/api/servers/{sid}/backups/malicious.tar.gz/restore')
    assert response.status_code == 202
    assert wait_ready(app, sid).startswith('error')
    assert (data / 'level.dat').read_bytes() == b'original world'
    assert not (root / 'escape').exists()


def test_restore_rebinds_data_and_stays_stopped(setup):
    client, app, runtime, root = setup
    sid = create(setup)
    runtime.stop(sid)
    folder = root / 'backups' / sid
    folder.mkdir(parents=True)
    with tarfile.open(folder / 'snapshot.tar.gz', 'w:gz') as archive:
        info = tarfile.TarInfo('data/level.dat')
        info.size = 8
        archive.addfile(info, io.BytesIO(b'snapshot'))
    response = client.post(f'/api/servers/{sid}/backups/snapshot.tar.gz/restore')
    assert response.status_code == 202
    assert wait_ready(app, sid) == 'ready'
    assert runtime.status(sid) == 'created'
    assert (runtime.data_path(sid, {}) / 'level.dat').read_bytes() == b'snapshot'
    assert not list((root / 'servers' / sid).glob('previous-*'))


def test_list_directory_does_not_follow_links(setup):
    sid = create(setup)
    client, app, runtime, root = setup
    data = runtime.data_path(sid, {})
    (data / 'outside').symlink_to(root)
    response = client.get(f'/api/servers/{sid}/files')
    assert response.status_code == 200
    assert 'outside' not in [p['name'] for p in response.json()]
    assert client.get(f'/api/servers/{sid}/files', params={'path': 'outside'}).status_code == 400


def test_body_limit_rejects_oversized_before_parsing(setup, tmp_path, monkeypatch):
    client, *_ = setup
    login(client)
    result = client.post('/api/servers', content=b'{}', headers={'content-length': str(1035 * 1024**2), 'content-type': 'application/json'})
    assert result.status_code == 413

    monkeypatch.setenv('UPLOAD_MAX_MB', '100')
    small_app = create_app(tmp_path / 'small', FakeRuntime(tmp_path / 'small'))
    with TestClient(small_app, headers={'Origin': 'http://testserver'}) as c2:
        login(c2)
        r2 = c2.post('/api/servers', content=b'{}', headers={'content-length': str(111 * 1024**2), 'content-type': 'application/json'})
        assert r2.status_code == 413
    small_app.state.executor.shutdown(wait=True)


def _make_jar_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_mod_library_inspect_crud_cascade_and_modpack_zip(setup):
    client, app, runtime, root = setup
    login(client)

    # 1. Inspect Fabric, Forge, and Paper JARs
    voice_jar = _make_jar_bytes({
        'fabric.mod.json': json.dumps({
            'schemaVersion': 1,
            'id': 'voicechat',
            'name': 'Simple Voice Chat',
            'environment': '*',
            'depends': {'minecraft': '1.21.1'},
        }),
    })
    insp = client.post('/api/library/mods/inspect', files={'file': ('voicechat-fabric-1.21.1.jar', voice_jar, 'application/java-archive')})
    assert insp.status_code == 200
    assert insp.json()['name'] == 'Simple Voice Chat'
    assert 'FABRIC' in insp.json()['engines']
    assert insp.json()['side'] == 'both'
    assert insp.json()['mc_versions'] == ['1.21.1']

    forge_jar = _make_jar_bytes({
        'META-INF/mods.toml': 'modLoader="javafml"\n[[mods]]\nmodId="jei"\ndisplayName="Just Enough Items"\n[[dependencies.jei]]\nmodId="minecraft"\nversionRange="[1.20.1,1.20.2)"\n',
    })
    insp_forge = client.post('/api/library/mods/inspect', files={'file': ('jei-1.20.1-forge.jar', forge_jar, 'application/java-archive')})
    assert insp_forge.status_code == 200
    assert insp_forge.json()['engines'] == ['FORGE']
    assert '1.20.1' in insp_forge.json()['mc_versions']

    srv_only_jar = _make_jar_bytes({
        'fabric.mod.json': json.dumps({
            'schemaVersion': 1,
            'id': 'lithium',
            'name': 'Lithium Server Opt',
            'environment': 'server',
            'depends': {'minecraft': '*'},
        }),
    })

    # 2. Upload mods to library
    r_voice = client.post(
        '/api/library/mods',
        files={'file': ('voicechat-fabric-1.21.1.jar', voice_jar, 'application/java-archive')},
        data={'name': 'Simple Voice Chat', 'engines': 'FABRIC,QUILT', 'mc_versions': '1.21.*', 'side': 'both'},
    )
    assert r_voice.status_code == 201
    mid_voice = r_voice.json()['id']

    r_srv = client.post(
        '/api/library/mods',
        files={'file': ('lithium-server.jar', srv_only_jar, 'application/java-archive')},
        data={'name': 'Lithium Server', 'engines': 'FABRIC', 'mc_versions': '*', 'side': 'server'},
    )
    assert r_srv.status_code == 201
    mid_srv = r_srv.json()['id']

    r_forge = client.post(
        '/api/library/mods',
        files={'file': ('jei-1.20.1-forge.jar', forge_jar, 'application/java-archive')},
        data={'name': 'JEI Forge', 'engines': 'FORGE', 'mc_versions': '1.20.1', 'side': 'both'},
    )
    assert r_forge.status_code == 201
    mid_forge = r_forge.json()['id']

    # Filter library mods by engine + MC version
    fab_mods = client.get('/api/library/mods', params={'engine': 'FABRIC', 'mc': '1.21.1'}).json()
    assert {m['id'] for m in fab_mods} == {mid_voice, mid_srv}

    # 3. Reject incompatible mod when creating a Fabric 1.21.1 server
    bad = client.post('/api/servers', json={
        'name': 'BadModCombo',
        'eula': True,
        'engine': 'FABRIC',
        'version': '1.21.1',
        'library_mods': [mid_forge],
    })
    assert bad.status_code == 400

    # 4. Provision Fabric 1.21.1 server with login mod + both compatible library mods
    sid = create(setup, engine='FABRIC', version='1.21.1', require_mod=True, library_mods=[mid_voice, mid_srv])
    data_dir = runtime.data_path(sid, {})
    installed_server_jars = {p.name for p in (data_dir / 'mods').glob('*.jar')}
    assert 'minepanel-fabric-1.21.1.jar' in installed_server_jars
    assert 'fabric-api-0.102.1+1.21.1.jar' in installed_server_jars
    assert 'voicechat-fabric-1.21.1.jar' in installed_server_jars
    assert 'lithium-server.jar' in installed_server_jars

    # 5. Public servers list & unauthenticated player pack / installer downloads
    (root / 'installers').mkdir(parents=True, exist_ok=True)
    (root / 'installers' / 'fabric-installer-1.1.2.jar').write_bytes(
        _make_jar_bytes({'META-INF/MANIFEST.MF': 'Manifest-Version: 1.0\n'})
    )
    anon = TestClient(app)
    pub = anon.get('/api/public/servers')
    assert pub.status_code == 200
    srv_pub = next(s for s in pub.json() if s['id'] == sid)
    assert srv_pub['modpack_url'] == f'/api/servers/{sid}/modpack.zip'
    assert srv_pub['installer']['filename'] == 'fabric-installer-1.1.2.jar'
    assert srv_pub['client_jar_count'] == 3  # 2 auth jars + voicechat (excludes server-only lithium!)
    assert anon.get(f'/api/servers/{sid}/installer').status_code == 200

    zres = anon.get(f'/api/servers/{sid}/modpack.zip')
    assert zres.status_code == 200
    assert zres.headers['content-type'] == 'application/zip'
    with zipfile.ZipFile(io.BytesIO(zres.content), 'r') as zf:
        znames = set(zf.namelist())
    assert znames == {
        'HOW-TO-INSTALL.txt',
        'installer/fabric-installer-1.1.2.jar',
        'mods/minepanel-fabric-1.21.1.jar',
        'mods/fabric-api-0.102.1+1.21.1.jar',
        'mods/voicechat-fabric-1.21.1.jar',
    }

    # 6. Deleting an in-use library mod returns 409; detaching via PUT /mods allows deletion
    assert client.delete(f'/api/library/mods/{mid_voice}').status_code == 409
    upd = client.put(f'/api/servers/{sid}/mods', json={'library_mods': [mid_srv]})
    assert upd.status_code == 200
    assert not (data_dir / 'mods' / 'voicechat-fabric-1.21.1.jar').exists()
    assert (data_dir / 'mods' / 'lithium-server.jar').exists()
    assert client.delete(f'/api/library/mods/{mid_voice}').status_code == 200


def test_versions_feed_and_storage_watchdog(setup):
    client, app, runtime, root = setup
    login(client)

    # Pre-seed versions-cache.json to test VersionFeed without network dependency
    (root / 'versions-cache.json').write_text(json.dumps({
        'fetched_at': time.time(),
        'latest_release': '26.4',
        'releases': [
            {'id': '26.4', 'released': '2026-10-01', 'java': 25},
            {'id': '1.21.1', 'released': '2024-08-08', 'java': 21},
            {'id': '1.20.1', 'released': '2023-06-12', 'java': 17},
        ],
        'by_engine': {'FORGE': ['1.21.1', '1.20.1']},
        'recommended_builds': {'FORGE': {'1.21.1': '52.1.0'}},
        'engine_examples': {'FORGE': {'example': '52.1.0', 'placeholder': 'Optional: 52.1.0'}},
    }))
    vf = client.get('/api/versions')
    assert vf.status_code == 200
    assert vf.json()['latest_release'] == '26.4'
    assert vf.json()['recommended_builds']['FORGE']['1.21.1'] == '52.1.0'

    # Storage watchdog validation & diagnostics breakdown
    bad_wd = client.put('/api/settings/storage-watchdog', json={'warn_free_gb': 4.0, 'crit_free_gb': 5.0, 'auto_prune_docker': False})
    assert bad_wd.status_code == 422

    ok_wd = client.put('/api/settings/storage-watchdog', json={'warn_free_gb': 8.0, 'crit_free_gb': 4.0, 'auto_prune_docker': True})
    assert ok_wd.status_code == 200
    assert ok_wd.json()['auto_prune_docker'] is True

    diag = client.get('/api/diagnostics')
    assert diag.status_code == 200
    assert 'storage' in diag.json()
    assert diag.json()['storage']['config']['warn_free_gb'] == 8.0
    assert any(c['key'] == 'docker_images' for c in diag.json()['storage']['categories'])

    pr = client.post('/api/diagnostics/prune-docker')
    assert pr.status_code == 200
    assert 'reclaimed_bytes' in pr.json()


def test_prune_docker_protects_runtime_and_gateway_images(setup, tmp_path):
    class DummyImg:
        def __init__(self, img_id, tags, size):
            self.id = img_id
            self.tags = tags
            self.attrs = {'Size': size}

    class DummyImages:
        def __init__(self):
            self.items = [
                DummyImg('id-gw', ['minepanel-gateway:local'], 74_000_000),
                DummyImg('id-mgr', ['minepanel-manager:local'], 233_000_000),
                DummyImg('id-mc', ['itzg/minecraft-server:java21'], 1_300_000_000),
                DummyImg('id-gradle', ['gradle:8.14-jdk21'], 1_260_000_000),
            ]
            self.removed = []

        def list(self):
            return self.items

        def remove(self, img_id, force=False):
            self.removed.append(img_id)

    class DummyClient:
        def __init__(self):
            self.containers = type('C', (), {'prune': lambda self: {'SpaceReclaimed': 0}})()
            self.images = DummyImages()
            self.volumes = type('V', (), {'list': lambda self: []})()
            self.api = type('A', (), {
                'prune_images': lambda self, filters=None: {'SpaceReclaimed': 0, 'ImagesDeleted': []},
                'prune_builds': lambda self: {'SpaceReclaimed': 0},
                'df': lambda self: {
                    'Images': [
                        {'RepoTags': ['minepanel-gateway:local'], 'Size': 74_000_000, 'SharedSize': 0, 'Containers': 0},
                        {'RepoTags': ['gradle:8.14-jdk21'], 'Size': 1_260_000_000, 'SharedSize': 0, 'Containers': 0},
                    ],
                    'Volumes': [],
                    'BuildCache': [],
                },
            })()

        def version(self):
            return {'Version': '27.0.0'}

    rt = FakeRuntime(tmp_path / 'prune')
    rt.client = DummyClient()
    app = create_app(tmp_path / 'prune', rt)
    with TestClient(app, headers={'Origin': 'http://testserver'}) as c:
        login(c)
        diag = c.get('/api/diagnostics').json()
        assert diag['storage']['reclaimable_bytes'] == 1_260_000_000
        res = c.post('/api/diagnostics/prune-docker').json()
        assert rt.client.images.removed == ['id-gradle']
        assert res['removed_images'] == 1
        assert res['reclaimed_bytes'] == 1_260_000_000
    app.state.executor.shutdown(wait=True)


def test_installer_resolution_across_engines(tmp_path):
    from manager.catalog import Catalog
    from manager.installers import ClientInstallerCache
    from manager.versions import VersionFeed

    write_sample_catalog(tmp_path)
    cat = Catalog(tmp_path / 'artifacts')
    vfeed = VersionFeed(tmp_path)
    cache = ClientInstallerCache(tmp_path, cat, vfeed)

    fg = cache.resolve({'engine': 'FORGE', 'version': '1.21.1', 'engine_version': '52.1.20'})
    assert fg is not None
    assert fg['filename'] == 'forge-1.21.1-52.1.20-installer.jar'
    assert fg['url'].endswith('/1.21.1-52.1.20/forge-1.21.1-52.1.20-installer.jar')

    nf = cache.resolve({'engine': 'NEOFORGE', 'version': '1.21.1', 'engine_version': '21.1.268'})
    assert nf is not None
    assert nf['filename'] == 'neoforge-21.1.268-installer.jar'
    assert nf['url'].endswith('/21.1.268/neoforge-21.1.268-installer.jar')

    paper_mod = cache.resolve({'engine': 'PAPER', 'version': '1.21.1', 'require_mod': True})
    assert paper_mod is not None
    assert paper_mod['filename'] == 'fabric-installer-1.1.2.jar'

    assert cache.resolve({'engine': 'PAPER', 'version': '1.21.1', 'require_mod': False}) is None
    assert cache.resolve({'engine': 'VANILLA', 'version': '1.21.1', 'require_mod': False}) is None


def test_update_player_name_and_uuid_syncs_whitelist(setup):
    client, app, runtime, root = setup
    login(client)
    sid = create(setup, engine='FABRIC', require_mod=True)

    with patch.object(app_mod, 'lookup_uuid', return_value={'name': 'NewNick', 'uuid': UUID2}):
        res = client.put(
            f'/api/servers/{sid}/players/{UUID}',
            json={'name': 'NewNick', 'email': 'newnick@example.com'},
        )
    assert res.status_code == 200
    assert res.json()['name'] == 'NewNick'
    assert res.json()['uuid'] == UUID2
    assert res.json()['email'] == 'newnick@example.com'

    listed = client.get(f'/api/servers/{sid}/players').json()
    assert len(listed) == 1
    assert listed[0] == {'uuid': UUID2, 'name': 'NewNick', 'email': 'newnick@example.com'}

    wl = json.loads((runtime.data_path(sid, {}) / 'whitelist.json').read_text())
    assert wl == [{'uuid': UUID2, 'name': 'NewNick'}]
    assert (sid, 'whitelist reload') in runtime.commands

    # Verify auth challenge works for the newly assigned UUID
    headers = {'X-Server-Key': app.state.store.get(sid)['secret']}
    ch = client.post(f'/api/auth/{sid}/challenge', headers=headers, json={'uuid': UUID2})
    assert ch.status_code == 200
    assert client.post(f'/api/auth/{sid}/challenge', headers=headers, json={'uuid': UUID}).status_code == 403




def test_parse_tick_query_formats():
    from manager.metrics import parse_tick_query
    out = parse_tick_query('The game is running normallyTarget tick rate: 20.0 per second.\n'
                           'Average time per tick: 0.6ms (Target: 50.0ms)Percentiles: P50: 0.6ms P95: 1.0ms P99: 4.9ms, sample: 100')
    assert out['tick_avg_ms'] == 0.6 and out['tick_p95_ms'] == 1.0 and out['tick_p99_ms'] == 4.9 and out['tps'] == 20.0
    slow = parse_tick_query('Target tick rate: 20.0 per second.\nAverage time per tick: 80.0ms (Target: 50.0ms)')
    assert slow['tps'] == 12.5
    paper = parse_tick_query('\u00a76TPS from last 1m, 5m, 15m: \u00a7a*20.0, \u00a7a20.0, \u00a7a19.98')
    assert paper['tps'] == 20.0
    assert parse_tick_query('Unknown or incomplete command, see below for error')['supported'] is False


def test_server_metrics_and_auth_ticket_latency(setup):
    client, app, runtime, root = setup
    sid = create(setup, engine='FABRIC', require_mod=True)
    headers = {'X-Server-Key': app.state.store.get(sid)['secret']}
    nonce = client.post(f'/api/auth/{sid}/challenge', headers=headers, json={'uuid': UUID}).json()['challenge']
    ticket = client.post('/api/auth/login', json={'server_id': sid, 'uuid': UUID, 'challenge': nonce,
                                                   'email': PLAYER['email'], 'password': PLAYER['password']}).json()['ticket']
    assert client.post(f'/api/auth/{sid}/redeem', headers=headers, json={'uuid': UUID, 'challenge': nonce, 'ticket': ticket}).status_code == 200

    app.state.metrics.sample_server(app.state.store.get(sid))
    time.sleep(0.02)
    res = client.get(f'/api/servers/{sid}/metrics', params={'window': 300})
    assert res.status_code == 200
    m = res.json()
    assert m['status'] == 'running'
    assert m['auth_tickets']['count'] >= 3 and m['auth_tickets']['redeem_ms'] is not None
    app.state.metrics.sample_server(app.state.store.get(sid))
    m = client.get(f'/api/servers/{sid}/metrics').json()
    latest = m['latest']
    assert len(m['points']) >= 2
    assert latest['cpu_pct'] > 0 and latest['mem_bytes'] == 1_000_000_000
    assert latest['net_rx_bps'] > 0 and latest['net_tx_bps'] > 0 and latest['disk_w_bps'] > 0
    assert latest['tick_avg_ms'] == 0.6 and latest['tick_p95_ms'] == 1.0 and latest['tps'] == 20.0
    assert latest['ping_ms'] == 0.4 and latest['ticket_ms'] is not None
    assert 'disk_bytes' in latest

    runtime.stop(sid)
    stopped = client.get(f'/api/servers/{sid}/metrics').json()
    assert stopped['status'] == 'exited' and 'disk_bytes' in stopped['latest']
    assert client.get('/api/servers/nope/metrics').status_code == 404
