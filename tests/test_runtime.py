import json
import tarfile
from unittest.mock import MagicMock, patch
import pytest
from manager.runtime import Runtime, hash_sftp_password
from manager.models import ServerSpec
from manager.security import open_regular


def runtime(tmp_path):
    instance = Runtime.__new__(Runtime)
    instance.root = tmp_path
    instance.client = MagicMock()
    instance.panel = 'minepanel'
    instance.bind_ip = '0.0.0.0'
    instance.global_rules = lambda: {'allow': [], 'deny': []}
    return instance


def test_docker_resources_isolation_and_no_direct_ports(tmp_path):
    engine = runtime(tmp_path)
    spec = ServerSpec(name='Forge world', engine='FORGE', engine_version='52.0.28', eula=True).model_dump()
    with patch('manager.runtime.os.chown'):
        engine.provision('abc123', spec, 'server-secret')
    network = engine.client.networks.create.call_args
    assert network.args == ('mp-abc123',)
    creates = engine.client.containers.create.call_args_list
    game = creates[0].kwargs
    edge = creates[1].kwargs
    assert game['network'] == 'mp-abc123'
    assert 'ports' not in game
    assert game['mem_limit'] == '4096m' and game['memswap_limit'] == '4096m'
    assert game['nano_cpus'] == 2000000000
    assert game['environment']['FORGE_VERSION'] == '52.0.28'
    assert game['environment']['ONLINE_MODE'] == 'TRUE'
    assert game['environment']['ENABLE_WHITELIST'] == 'TRUE'
    assert game['environment']['ENABLE_RCON'] == 'TRUE'
    assert len(game['environment']['RCON_PASSWORD']) == 32
    assert game['restart_policy'] == {'Name': 'unless-stopped'}
    assert edge['ports'] == {'25565/tcp': ('0.0.0.0', 25565)}
    assert edge['cap_drop'] == ['ALL'] and edge['read_only']


def test_sftp_password_command_without_ssh_key(tmp_path):
    engine = runtime(tmp_path)
    spec = ServerSpec(name='SFTP world', eula=True).model_dump()
    spec.pop('sftp_password', None)
    spec['sftp_password_hash'] = hash_sftp_password('super-secret-pw')
    with patch('manager.runtime.os.chown'), patch('manager.runtime.subprocess.run'):
        engine.provision('abc123', spec, 'server-secret')
    creates = engine.client.containers.create.call_args_list
    assert len(creates) == 3
    sftp_kwargs = creates[1].kwargs
    assert sftp_kwargs['name'] == 'mp-abc123-sftp'
    assert sftp_kwargs['command'][0].startswith('minecraft:$6$')
    assert sftp_kwargs['command'][0].endswith(':e:1000:1000')
    assert all(v['bind'] != '/home/minecraft/.ssh/keys' for v in sftp_kwargs['volumes'].values())


def test_stop_vs_stop_all(tmp_path):
    engine = runtime(tmp_path)
    containers = {'mp-abc123-game': MagicMock(), 'mp-abc123-sftp': MagicMock(), 'mp-abc123-edge': MagicMock()}
    engine.client.containers.get.side_effect = lambda name: containers[name]
    engine.stop('abc123')
    containers['mp-abc123-game'].stop.assert_called_once()
    containers['mp-abc123-sftp'].stop.assert_not_called()
    containers['mp-abc123-edge'].stop.assert_not_called()
    engine.stop_all('abc123')
    containers['mp-abc123-sftp'].stop.assert_called_once()
    containers['mp-abc123-edge'].stop.assert_called_once()


def test_fixed_storage_does_not_fall_back_to_unlimited_directory(tmp_path):
    engine = runtime(tmp_path)
    spec = ServerSpec(name='Fixed world', storage='fixed', fixed_slot='world1', eula=True).model_dump()
    with patch('manager.runtime.os.chown'), pytest.raises(ValueError, match='not mounted'):
        engine.provision('abc123', spec, 'secret')
    engine.client.containers.create.assert_not_called()


def test_symlinked_whitelist_cannot_overwrite_host_file(tmp_path):
    engine = runtime(tmp_path)
    data = tmp_path / 'servers' / 'abc123' / 'data'
    data.mkdir(parents=True)
    outside = tmp_path / 'outside'
    outside.write_text('untouched')
    (data / 'whitelist.json').symlink_to(outside)
    with patch('manager.runtime.os.chown'), pytest.raises(ValueError, match='Symlinks'):
        engine.provision('abc123', ServerSpec(name='World', eula=True).model_dump(), 'secret')
    assert outside.read_text() == 'untouched'


def test_online_backup_uses_rcon_and_never_stops(tmp_path):
    engine = runtime(tmp_path)
    engine.status = MagicMock(return_value='running')
    engine.stop_all = MagicMock()
    engine.start = MagicMock()
    engine.console = MagicMock(return_value=(0, 'ok'))
    data = tmp_path / 'servers' / 'abc123' / 'data'
    data.mkdir(parents=True)
    (data / 'level.dat').write_bytes(b'world')
    with patch('manager.runtime.time.sleep'):
        name = engine.backup('abc123', {'storage': 'dynamic'}, keep=5)
    assert [c.args[1] for c in engine.console.call_args_list] == ['save-off', 'save-all flush', 'save-on']
    engine.stop_all.assert_not_called()
    engine.start.assert_not_called()
    assert (tmp_path / 'backups' / 'abc123' / name).is_file()


def test_backup_is_consistent_and_preserves_running_state(tmp_path):
    engine = runtime(tmp_path)
    engine.stop_all = MagicMock()
    engine.start = MagicMock()
    engine.status = MagicMock(return_value='running')
    data = tmp_path / 'servers' / 'abc123' / 'data'
    data.mkdir(parents=True)
    (data / 'level.dat').write_bytes(b'world')
    (data / 'unsafe').symlink_to('/etc/passwd')
    name = engine.backup('abc123', {'storage': 'dynamic'})
    engine.stop_all.assert_called_once_with('abc123')
    engine.start.assert_called_once_with('abc123')
    with tarfile.open(tmp_path / 'backups' / 'abc123' / name) as archive:
        assert 'data/level.dat' in archive.getnames()
        assert 'data/unsafe' not in archive.getnames()


def test_failed_backup_always_restarts_previously_running_server(tmp_path):
    engine = runtime(tmp_path)
    engine.stop_all = MagicMock()
    engine.start = MagicMock()
    engine.status = MagicMock(return_value='running')
    with patch('manager.runtime.tarfile.open', side_effect=OSError('disk full')), pytest.raises(OSError):
        engine.backup('abc123', {'storage': 'dynamic'})
    engine.start.assert_called_once_with('abc123')
    assert not list((tmp_path / 'backups' / 'abc123').glob('*.partial'))


def test_host_exec_argument_validation(tmp_path):
    engine = runtime(tmp_path)
    with pytest.raises(ValueError):
        engine.host_exec('evil.sh', 'slot', '10', str(tmp_path))
    with pytest.raises(ValueError):
        engine.host_exec('fixed-volume.sh', '../bad', '10', str(tmp_path))
    with pytest.raises(ValueError):
        engine.host_exec('fixed-volume.sh', 'good-slot', '1', str(tmp_path))
    with pytest.raises(ValueError):
        engine.host_exec('fixed-volume.sh', 'good-slot', '10', '/wrong/root')
    engine.host_exec('fixed-volume.sh', 'good-slot', '10', str(tmp_path))
    engine.client.containers.run.assert_called_once()


def test_open_download_keeps_validated_inode(tmp_path):
    data = tmp_path / 'data'
    data.mkdir()
    target = data / 'settings'
    target.write_text('safe')
    with open_regular(data, 'settings') as stream:
        target.unlink()
        target.symlink_to('/etc/passwd')
        assert stream.read() == b'safe'
    with pytest.raises(ValueError):
        open_regular(data, 'settings')
