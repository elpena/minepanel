"""Per-server telemetry: CPU, RAM, disk, network, tick/frame latency and auth ticket latency.

Samples are kept in an in-memory ring buffer (default 30 minutes at 3 s intervals).
RCON uses one persistent socket per server so the game console is not flooded with
"Thread RCON Client started/shutting down" lines on every poll.
"""
from __future__ import annotations

import collections
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import socket
import stat
import struct
import threading
import time
from pathlib import Path

COLOR_RE = re.compile(r'\u00a7.')
_NUM = r'([\d.]+)'


def parse_tick_query(text: str) -> dict:
    """Parse `/tick query` (1.20.3+) or Paper `/tps` / `/mspt` output."""
    out = {'target_tps': 20.0, 'tick_avg_ms': None, 'tick_p50_ms': None, 'tick_p95_ms': None,
           'tick_p99_ms': None, 'tps': None, 'supported': True}
    clean = COLOR_RE.sub('', text or '')
    if re.search(r'unknown or incomplete command|unknown command', clean, re.I):
        out['supported'] = False
        return out

    def grab(pattern):
        m = re.search(pattern, clean, re.I)
        return float(m.group(1)) if m else None

    target = grab(r'Target tick rate:\s*' + _NUM)
    if target:
        out['target_tps'] = target
    out['tick_avg_ms'] = grab(r'Average time per tick:\s*' + _NUM + r'\s*ms')
    out['tick_p50_ms'] = grab(r'P50:\s*' + _NUM + r'\s*ms')
    out['tick_p95_ms'] = grab(r'P95:\s*' + _NUM + r'\s*ms')
    out['tick_p99_ms'] = grab(r'P99:\s*' + _NUM + r'\s*ms')
    if out['tick_avg_ms'] is None:
        # Paper /mspt: "Server tick times (avg/min/max) from last 5s, 10s, 1m:\n◴ 1.2/0.8/4.1, ..."
        m = re.search(r'tick times.*?:\s*[^\d]*' + _NUM + r'/' + _NUM + r'/' + _NUM, clean, re.I | re.S)
        if m:
            out['tick_avg_ms'] = float(m.group(1))
            out['tick_p95_ms'] = float(m.group(3))
    if out['tick_avg_ms'] is not None:
        out['tps'] = round(min(out['target_tps'], 1000.0 / max(out['tick_avg_ms'], 0.001)), 2)
    else:
        tps = grab(r'TPS from last 1m, 5m, 15m:\s*\*?' + _NUM)
        if tps is not None:
            out['tps'] = round(min(out['target_tps'], tps), 2)
            out['tick_avg_ms'] = round(1000.0 / max(tps, 0.001), 2) if tps < out['target_tps'] else None
    return out


class _RconClient:
    """Minimal persistent Source RCON client."""

    def __init__(self, host: str, port: int, password: str, timeout: float = 2.0):
        self.host, self.port, self.password, self.timeout = host, port, password, timeout
        self.sock: socket.socket | None = None
        self.req = 0
        self.lock = threading.Lock()

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def _send(self, pkt_type: int, body: str) -> int:
        self.req = (self.req + 1) % 2_000_000_000 or 1
        payload = body.encode('utf-8')
        self.sock.sendall(struct.pack('<iii', len(payload) + 10, self.req, pkt_type) + payload + b'\x00\x00')
        return self.req

    def _recv_exact(self, n: int) -> bytes:
        buf = b''
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise EOFError('RCON socket closed')
            buf += chunk
        return buf

    def _recv(self) -> tuple[int, int, str]:
        (length,) = struct.unpack('<i', self._recv_exact(4))
        if length < 10 or length > 1 << 20:
            raise EOFError('Bad RCON packet')
        data = self._recv_exact(length)
        rid, ptype = struct.unpack('<ii', data[:8])
        return rid, ptype, data[8:-2].decode('utf-8', errors='replace')

    def _connect(self):
        self.close()
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._send(3, self.password)
        while True:
            rid, ptype, _ = self._recv()
            if ptype == 2:
                if rid == -1:
                    self.close()
                    raise PermissionError('RCON authentication failed')
                return

    def execute(self, cmd: str) -> tuple[str, float]:
        with self.lock:
            for attempt in (0, 1):
                try:
                    if self.sock is None:
                        self._connect()
                    t0 = time.perf_counter()
                    rid = self._send(2, cmd)
                    while True:
                        got, ptype, body = self._recv()
                        if got == rid and ptype == 0:
                            return body, (time.perf_counter() - t0) * 1000.0
                except (OSError, EOFError, struct.error):
                    self.close()
                    if attempt:
                        raise
            raise OSError('unreachable')


def _varint(n: int) -> bytes:
    out = b''
    n &= 0xFFFFFFFF
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _read_varint(sock: socket.socket) -> int:
    num = 0
    for i in range(5):
        b = sock.recv(1)
        if not b:
            raise EOFError('SLP socket closed')
        num |= (b[0] & 0x7F) << (7 * i)
        if not b[0] & 0x80:
            return num
    raise ValueError('VarInt too long')


def _packet(pid: int, data: bytes) -> bytes:
    body = _varint(pid) + data
    return _varint(len(body)) + body


def probe_minecraft_slp(host: str, port: int = 25565, timeout: float = 1.5) -> dict:
    """Server List Ping status + ping. Does not log anything in the game console."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            h = host.encode()
            s.sendall(_packet(0, _varint(767) + _varint(len(h)) + h + struct.pack('>H', port) + _varint(1)))
            s.sendall(_packet(0, b''))
            length = _read_varint(s)
            data = b''
            while len(data) < length:
                chunk = s.recv(length - len(data))
                if not chunk:
                    raise EOFError()
                data += chunk
            # data = varint(packet id) + varint(str len) + json
            idx = 1
            slen = 0
            shift = 0
            while True:
                b = data[idx]
                idx += 1
                slen |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            status = json.loads(data[idx:idx + slen].decode('utf-8', errors='replace'))
            players = status.get('players') or {}
            t0 = time.perf_counter()
            s.sendall(_packet(1, struct.pack('>q', int(time.time() * 1000))))
            _read_varint(s)
            s.recv(16)
            ping = (time.perf_counter() - t0) * 1000.0
            return {'ping_ms': round(ping, 2), 'players_online': players.get('online'), 'players_max': players.get('max')}
    except Exception:
        return {}


def _dir_bytes(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for dirpath, _, files in os.walk(path, followlinks=False):
        for f in files:
            try:
                st = os.lstat(os.path.join(dirpath, f))
                if stat.S_ISREG(st.st_mode):
                    total += st.st_size
            except OSError:
                pass
    return total


class MetricsCollector:
    def __init__(self, root: Path, store, runtime, interval: float = 3.0, max_points: int = 600):
        self.root = Path(root)
        self.store = store
        self.runtime = runtime
        self.interval = interval
        self.max_points = max_points
        self.lock = threading.RLock()
        self.points: dict[str, collections.deque] = {}
        self.prev: dict[str, dict] = {}
        self.disk_cache: dict[str, tuple[float, int, int]] = {}
        self.tickets: dict[str, dict] = {}
        self.rcon: dict[str, _RconClient] = {}
        self.tick_cmd: dict[str, str] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- lifecycle -------------------------------------------------------
    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name='minepanel-metrics-collector', daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        for sid in list(self.rcon):
            self.close_rcon(sid)

    def _loop(self):
        while not self._stop.wait(self.interval):
            try:
                for row in self.store.list():
                    try:
                        self.sample_server(row)
                    except Exception as err:
                        logging.debug('metrics sample failed for %s: %s', row.get('id'), type(err).__name__)
            except Exception as err:
                logging.warning('metrics loop error: %s', type(err).__name__)

    def close_rcon(self, sid: str):
        with self.lock:
            client = self.rcon.pop(sid, None)
            self.prev.pop(sid, None)
        if client:
            client.close()

    def remove(self, sid: str):
        self.close_rcon(sid)
        with self.lock:
            self.points.pop(sid, None)
            self.disk_cache.pop(sid, None)
            self.tickets.pop(sid, None)
            self.tick_cmd.pop(sid, None)

    # ---- auth tickets ----------------------------------------------------
    def record_ticket_event(self, sid: str, stage: str, duration_ms: float) -> None:
        ms = round(float(duration_ms), 2)
        with self.lock:
            t = self.tickets.setdefault(sid, {'recent': collections.deque(maxlen=20), 'count': 0,
                                              'last_ms': None, 'challenge_ms': None, 'login_ms': None,
                                              'redeem_ms': None, 'last_t': None})
            t['recent'].append(ms)
            t['count'] += 1
            t['last_ms'] = ms
            t[f'{stage}_ms'] = ms
            t['last_t'] = time.time()

    def ticket_summary(self, sid: str) -> dict:
        with self.lock:
            t = self.tickets.get(sid)
            if not t:
                return {'count': 0, 'last_ms': None, 'avg_ms': None, 'challenge_ms': None,
                        'login_ms': None, 'redeem_ms': None, 'last_t': None}
            recent = list(t['recent'])
            return {'count': t['count'], 'last_ms': t['last_ms'],
                    'avg_ms': round(sum(recent) / len(recent), 2) if recent else None,
                    'challenge_ms': t['challenge_ms'], 'login_ms': t['login_ms'],
                    'redeem_ms': t['redeem_ms'], 'last_t': t['last_t']}

    # ---- sources ---------------------------------------------------------
    def _disk(self, sid: str, spec: dict) -> tuple[int, int]:
        now = time.time()
        try:
            if spec.get('storage') == 'fixed':
                slot = self.root / 'fixed' / spec['fixed_slot']
                if os.path.ismount(slot):
                    du = shutil.disk_usage(slot)
                    return du.used, du.total
                return 0, int(spec.get('storage_gb') or 0) * 1024**3
            cached = self.disk_cache.get(sid)
            if cached and now - cached[0] < 20.0:
                return cached[1], cached[2]
            used = _dir_bytes(Path(self.runtime.data_path(sid, spec)))
            total = shutil.disk_usage(self.root).total
            self.disk_cache[sid] = (now, used, total)
            return used, total
        except Exception:
            return 0, 0

    def _raw_stats(self, sid: str) -> dict | None:
        if hasattr(self.runtime, 'container_stats'):
            s = self.runtime.container_stats(sid)
        elif hasattr(self.runtime, 'client'):
            s = self.runtime.client.api.stats(f'mp-{sid}-game', stream=False, one_shot=True)
            if isinstance(s, (bytes, str)):
                s = json.loads(s)
        else:
            return None
        if not s:
            return None
        cpu = s.get('cpu_stats') or {}
        mem = s.get('memory_stats') or {}
        nets = (s.get('networks') or {}).values()
        blk = (s.get('blkio_stats') or {}).get('io_service_bytes_recursive') or []
        return {
            'cpu_total': int((cpu.get('cpu_usage') or {}).get('total_usage') or 0),
            'cpu_sys': int(cpu.get('system_cpu_usage') or 0),
            'online_cpus': int(cpu.get('online_cpus') or os.cpu_count() or 1),
            'throttled': int((cpu.get('throttling_data') or {}).get('throttled_periods') or 0),
            'mem_bytes': max(0, int(mem.get('usage') or 0) - int((mem.get('stats') or {}).get('inactive_file') or 0)),
            'mem_limit': int(mem.get('limit') or 0),
            'net_rx': sum(int(v.get('rx_bytes') or 0) for v in nets),
            'net_tx': sum(int(v.get('tx_bytes') or 0) for v in (s.get('networks') or {}).values()),
            'blk_r': sum(int(i.get('value') or 0) for i in blk if (i.get('op') or '').lower() == 'read'),
            'blk_w': sum(int(i.get('value') or 0) for i in blk if (i.get('op') or '').lower() == 'write'),
            'ts': time.time(),
        }

    def _game_probe(self, row: dict) -> dict:
        sid = row['id']
        if hasattr(self.runtime, 'tick_sample'):
            return self.runtime.tick_sample(sid) or {}
        if not hasattr(self.runtime, 'client'):
            return {}
        host = f'mp-{sid}-game'
        result: dict = {}
        result.update(probe_minecraft_slp(host, 25565))
        with self.lock:
            client = self.rcon.get(sid)
            if client is None:
                pw = hmac.new(row['secret'].encode(), b'rcon', hashlib.sha256).hexdigest()[:32]
                client = self.rcon[sid] = _RconClient(host, 25575, pw)
            cmd = self.tick_cmd.get(sid, 'tick query')
        try:
            body, rtt = client.execute(cmd)
            result['rcon_ms'] = round(rtt, 2)
            if cmd != 'list':
                parsed = parse_tick_query(body)
                if not parsed['supported']:
                    with self.lock:
                        self.tick_cmd[sid] = 'mspt' if cmd == 'tick query' else ('tps' if cmd == 'mspt' else 'list')
                else:
                    result.update({k: parsed[k] for k in ('tick_avg_ms', 'tick_p50_ms', 'tick_p95_ms', 'tick_p99_ms', 'tps')})
        except PermissionError:
            pass
        except Exception:
            pass
        return result

    # ---- sampling --------------------------------------------------------
    def sample_server(self, row: dict, cold_pair: bool = False) -> dict | None:
        sid, spec = row['id'], row['spec']
        try:
            status = self.runtime.status(sid)
        except Exception:
            status = 'unavailable'
        if status != 'running':
            self.close_rcon(sid)
            return None
        cur = self._raw_stats(sid)
        if cur is None:
            return None
        with self.lock:
            prev = self.prev.get(sid)
        if prev is None and cold_pair and hasattr(self.runtime, 'client'):
            prev = cur
            time.sleep(0.15)
            cur = self._raw_stats(sid) or prev
        with self.lock:
            self.prev[sid] = cur
        dt = (cur['ts'] - prev['ts']) if prev else 0.0

        def rate(key):
            if not prev or dt <= 0:
                return 0.0
            delta = cur[key] - prev[key]
            return round(delta / dt, 1) if delta >= 0 else 0.0

        alloc = float(spec.get('cpus') or 1.0)
        cpu_cores = 0.0
        if prev:
            cd = cur['cpu_total'] - prev['cpu_total']
            sd = cur['cpu_sys'] - prev['cpu_sys']
            if sd > 0 and cd >= 0:
                cpu_cores = (cd / sd) * cur['online_cpus']
        cpu_pct = round(min(100.0, max(0.0, cpu_cores / max(alloc, 0.1) * 100.0)), 2)
        spec_limit = int(spec.get('memory_mb') or 1024) * 1024 * 1024
        mem_limit = min(cur['mem_limit'], spec_limit) if cur['mem_limit'] > 0 else spec_limit
        disk_used, disk_total = self._disk(sid, spec)
        probe = self._game_probe(row)
        tickets = self.ticket_summary(sid)
        point = {
            't': round(time.time(), 2),
            'cpu_pct': cpu_pct,
            'cpu_cores': round(cpu_cores, 3),
            'throttled': cur['throttled'],
            'mem_bytes': cur['mem_bytes'],
            'mem_pct': round(min(100.0, cur['mem_bytes'] / max(mem_limit, 1) * 100.0), 2),
            'disk_bytes': disk_used,
            'disk_pct': round(disk_used / disk_total * 100.0, 2) if disk_total else 0.0,
            'disk_r_bps': rate('blk_r'),
            'disk_w_bps': rate('blk_w'),
            'net_rx_bps': rate('net_rx'),
            'net_tx_bps': rate('net_tx'),
            'net_rx_total': cur['net_rx'],
            'net_tx_total': cur['net_tx'],
            'tick_avg_ms': probe.get('tick_avg_ms'),
            'tick_p50_ms': probe.get('tick_p50_ms'),
            'tick_p95_ms': probe.get('tick_p95_ms'),
            'tick_p99_ms': probe.get('tick_p99_ms'),
            'tps': probe.get('tps'),
            'players_online': probe.get('players_online'),
            'players_max': probe.get('players_max'),
            'ping_ms': probe.get('ping_ms', probe.get('rcon_ms')),
            'rcon_ms': probe.get('rcon_ms'),
            'ticket_ms': tickets['redeem_ms'] if tickets['redeem_ms'] is not None else tickets['last_ms'],
        }
        with self.lock:
            self.points.setdefault(sid, collections.deque(maxlen=self.max_points)).append(point)
        return point

    def get_metrics(self, row: dict, window: int = 300) -> dict:
        window = max(60, min(1800, int(window)))
        sid, spec = row['id'], row['spec']
        try:
            status = self.runtime.status(sid)
        except Exception:
            status = 'unavailable'
        with self.lock:
            has_points = bool(self.points.get(sid))
        if status == 'running' and not has_points:
            try:
                self.sample_server(row, cold_pair=True)
            except Exception as err:
                logging.debug('cold sample failed for %s: %s', sid, type(err).__name__)
        cutoff = time.time() - window
        with self.lock:
            pts = [p for p in self.points.get(sid, ()) if p['t'] >= cutoff]
        disk_used, disk_total = self._disk(sid, spec)
        latest = dict(pts[-1]) if pts and status == 'running' else {'disk_bytes': disk_used}
        return {
            'server_id': sid,
            'status': status,
            'window': window,
            'interval': self.interval,
            'limits': {
                'cpus': float(spec.get('cpus') or 1.0),
                'memory_bytes': int(spec.get('memory_mb') or 1024) * 1024 * 1024,
                'disk_bytes': disk_total,
                'disk_used_bytes': disk_used,
                'storage_mode': spec.get('storage', 'dynamic'),
                'tick_target_ms': 50.0,
            },
            'auth_tickets': self.ticket_summary(sid),
            'latest': latest,
            'points': pts,
        }
