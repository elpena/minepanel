import asyncio
import json
from gateway import gateway


def test_tcp_gateway_transfers_and_denies_new_connections(tmp_path, monkeypatch, capsys):
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'rules': {'allow': [], 'deny': []}}))
    monkeypatch.setattr(gateway, 'CONFIG', config)
    gateway._deny_log_times.clear()

    async def scenario():
        async def echo(reader, writer):
            while payload := await reader.read(65536):
                writer.write(payload)
                await writer.drain()
            writer.close()

        upstream = await asyncio.start_server(echo, '127.0.0.1', 0)
        route = {'host': '127.0.0.1', 'target': upstream.sockets[0].getsockname()[1], 'listen': 25565}
        edge = await asyncio.start_server(lambda r, w: gateway.tcp(r, w, route), '127.0.0.1', 0)
        port = edge.sockets[0].getsockname()[1]
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            writer.write(b'Minecraft payload')
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(17), 2) == b'Minecraft payload'
            writer.close()
            await writer.wait_closed()
            config.write_text(json.dumps({'rules': {'allow': [], 'deny': ['127.0.0.0/8']}}))
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            assert await asyncio.wait_for(reader.read(1), 2) == b''
            writer.close()
            await writer.wait_closed()
        finally:
            edge.close()
            upstream.close()
            await edge.wait_closed()
            await upstream.wait_closed()

    asyncio.run(scenario())
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    assert [l['action'] for l in lines] == ['allow', 'deny']
    assert lines[0]['proto'] == 'tcp' and lines[0]['peer'] == '127.0.0.1'


def test_udp_gateway_roundtrip_and_config_fail_closed(tmp_path, monkeypatch):
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'rules': {'allow': [], 'deny': []}}))
    monkeypatch.setattr(gateway, 'CONFIG', config)

    async def scenario():
        class Echo(asyncio.DatagramProtocol):
            def connection_made(self, transport):
                self.transport = transport

            def datagram_received(self, data, address):
                self.transport.sendto(data, address)

        class Client(asyncio.DatagramProtocol):
            def __init__(self):
                self.received = asyncio.Queue()

            def datagram_received(self, data, address):
                self.received.put_nowait(data)

        loop = asyncio.get_running_loop()
        upstream, _ = await loop.create_datagram_endpoint(Echo, local_addr=('127.0.0.1', 0))
        route = {'host': '127.0.0.1', 'target': upstream.get_extra_info('sockname')[1], 'listen': 24454}
        transport, edge = await loop.create_datagram_endpoint(lambda: gateway.UDP(route), local_addr=('127.0.0.1', 0))
        client, protocol = await loop.create_datagram_endpoint(Client, remote_addr=transport.get_extra_info('sockname'))
        try:
            client.sendto(b'voice packet')
            assert await asyncio.wait_for(protocol.received.get(), 2) == b'voice packet'
            config.write_text('invalid json')
            client.sendto(b'denied')
            try:
                await asyncio.wait_for(protocol.received.get(), .05)
                raise AssertionError('Invalid config must fail closed')
            except asyncio.TimeoutError:
                pass
        finally:
            client.close()
            transport.close()
            upstream.close()
            for flow, _ in edge.flows.values():
                flow.close()

    asyncio.run(scenario())
