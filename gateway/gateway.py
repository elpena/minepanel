"""Small source-CIDR enforcing TCP/UDP edge. Backend ports are never published."""
import asyncio
import datetime
import ipaddress
import json
import os
import time
from pathlib import Path

CONFIG = Path(os.getenv('GATEWAY_CONFIG', '/config/config.json'))

_deny_log_times: dict[str, float] = {}


def _normalize_peer(address: str) -> str:
    try:
        ip = ipaddress.ip_address(address)
        if getattr(ip, 'ipv4_mapped', None):
            return str(ip.ipv4_mapped)
        return str(ip)
    except ValueError:
        return address


def _log_event(proto: str, port: int, peer: str, action: str) -> None:
    norm = _normalize_peer(peer)
    if action == 'deny':
        now = time.monotonic()
        last = _deny_log_times.get(norm)
        if last is not None and now - last < 10.0:
            return
        if len(_deny_log_times) > 4096:
            cutoff = now - 10.0
            for k in [k for k, v in _deny_log_times.items() if v < cutoff]:
                del _deny_log_times[k]
        _deny_log_times[norm] = now
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
    print(json.dumps({'t': ts, 'proto': proto, 'port': port, 'peer': norm, 'action': action}), flush=True)


def permitted(address, rules):
    ip = ipaddress.ip_address(address)
    if getattr(ip, 'ipv4_mapped', None):
        ip = ip.ipv4_mapped
    if any(ip in ipaddress.ip_network(c) for c in rules['deny']):
        return False
    return not rules['allow'] or any(ip in ipaddress.ip_network(c) for c in rules['allow'])


class Policy:
    def __init__(self):
        self.signature = None
        self.valid = False
        self.allow = []
        self.deny = []

    def allowed(self, address):
        try:
            stat = CONFIG.stat()
            signature = (str(CONFIG), stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if self.signature != signature:
                self.signature = signature
                self.valid = False
                rules = json.loads(CONFIG.read_text())['rules']
                allow = [ipaddress.ip_network(c) for c in rules['allow']]
                deny = [ipaddress.ip_network(c) for c in rules['deny']]
                self.allow, self.deny, self.valid = allow, deny, True
            if not self.valid:
                return False
            ip = ipaddress.ip_address(address)
            if getattr(ip, 'ipv4_mapped', None):
                ip = ip.ipv4_mapped
            return not any(ip in net for net in self.deny) and (not self.allow or any(ip in net for net in self.allow))
        except (OSError, ValueError, KeyError, TypeError):
            self.signature = None
            self.valid = False
            return False


_policy = Policy()


def allowed(address):
    return _policy.allowed(address)


async def pipe(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()


active = set()


async def tcp(reader, writer, route):
    peer = writer.get_extra_info('peername')[0]
    remote = None
    task = asyncio.current_task()
    listen_port = int(route.get('listen', 0))
    if len(active) >= 1024 or not allowed(peer):
        _log_event('tcp', listen_port, peer, 'deny')
        writer.close()
        return
    _log_event('tcp', listen_port, peer, 'allow')
    active.add((task, peer))
    try:
        upstream, remote = await asyncio.wait_for(asyncio.open_connection(route['host'], route['target']), 10)
        forward = asyncio.create_task(pipe(reader, remote))
        backward = asyncio.create_task(pipe(upstream, writer))
        try:
            await asyncio.wait([forward, backward], return_when=asyncio.FIRST_COMPLETED)
        finally:
            forward.cancel()
            backward.cancel()
            await asyncio.gather(forward, backward, return_exceptions=True)
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        active.discard((task, peer))
        writer.close()
        if remote:
            remote.close()


class Reply(asyncio.DatagramProtocol):
    def __init__(self, edge, address):
        self.edge = edge
        self.address = address
        self.last = time.monotonic()

    def datagram_received(self, data, address):
        if allowed(self.address[0]):
            self.edge.transport.sendto(data, self.address)
            self.last = time.monotonic()


class UDP(asyncio.DatagramProtocol):
    def __init__(self, route):
        self.route = route
        self.flows = {}
        self.pending = set()

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        if not allowed(address[0]):
            _log_event('udp', int(self.route.get('listen', 0)), address[0], 'deny')
            return
        if address in self.flows:
            transport, proto = self.flows[address]
            proto.last = time.monotonic()
            transport.sendto(data)
        elif address not in self.pending and len(self.flows) + len(self.pending) < 1024:
            self.pending.add(address)
            asyncio.create_task(self.open(data, address))

    async def open(self, data, address):
        try:
            transport, proto = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: Reply(self, address), remote_addr=(self.route['host'], self.route['target']))
            if allowed(address[0]):
                self.flows[address] = (transport, proto)
                _log_event('udp', int(self.route.get('listen', 0)), address[0], 'allow')
                transport.sendto(data)
            else:
                _log_event('udp', int(self.route.get('listen', 0)), address[0], 'deny')
                transport.close()
        except OSError:
            pass
        finally:
            self.pending.discard(address)


async def main():
    config = json.loads(CONFIG.read_text())
    edges = []
    servers = []
    for route in config['routes']:
        if route['protocol'] == 'tcp':
            servers.append(await asyncio.start_server(lambda r, w, route=route: tcp(r, w, route), '0.0.0.0', route['listen']))
        else:
            _, edge = await asyncio.get_running_loop().create_datagram_endpoint(lambda route=route: UDP(route), local_addr=('0.0.0.0', route['listen']))
            edges.append(edge)
    while True:
        await asyncio.sleep(2)
        for task, peer in list(active):
            if not allowed(peer):
                task.cancel()
        for edge in edges:
            for address, (transport, proto) in list(edge.flows.items()):
                if time.monotonic() - proto.last > 60 or not allowed(address[0]):
                    transport.close()
                    del edge.flows[address]


if __name__ == '__main__':
    asyncio.run(main())
