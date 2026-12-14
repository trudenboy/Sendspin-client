"""Exercise the real MA Sendspin transport and GStreamer without a Bluetooth adapter."""

from __future__ import annotations

import asyncio

import pytest


@pytest.mark.asyncio
async def test_sendspin_player_loopback(tmp_path, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestServer
    from aiosendspin.audio.format import AudioFormat
    from aiosendspin.noise.keys import Identity
    from aiosendspin.noise.trust_store import InMemoryServerPairingStore
    from aiosendspin.server import SendspinServer

    from sendspin_bridge.services.audio.player.gst_support import Gst
    from sendspin_bridge.services.ipc import bridge_daemon

    loop = asyncio.get_running_loop()
    received = asyncio.Event()

    def make_sink():
        sink = Gst.ElementFactory.make("fakesink", "sink")
        sink.set_property("signal-handoffs", True)
        sink.set_property("sync", True)

        def on_buffer(_sink, buf, _pad):
            if buf.get_size() and any(buf.extract_dup(0, buf.get_size())):
                loop.call_soon_threadsafe(received.set)

        sink.connect("handoff", on_buffer)
        return sink

    monkeypatch.setattr(bridge_daemon, "default_pulsesink_factory", lambda **kwargs: make_sink)
    monkeypatch.setattr(loop, "add_signal_handler", lambda *args: None)
    server = SendspinServer(loop, Identity.generate(), "MA test", pairing_store=InMemoryServerPairingStore())
    app = web.Application()
    app.router.add_get(server.API_PATH, server.on_client_connect)
    status = {}

    async def wait_for(predicate):
        async with asyncio.timeout(10):
            while not predicate():
                await asyncio.sleep(0.02)

    try:
        async with TestServer(app) as http:
            args = bridge_daemon.DaemonArgs(
                client_id="test",
                client_name="Loopback",
                url=str(http.make_url(server.API_PATH).with_scheme("ws")),
                identity_path=str(tmp_path / "identity.key"),
                pairing_store_path=str(tmp_path / "pairings.json"),
            )
            daemon = bridge_daemon.BridgeDaemon(args, status, None)
            task = asyncio.create_task(daemon.run())
            try:
                await wait_for(lambda: (status.get("server_connected") and server.connected_clients) or task.done())
                assert not task.done(), task.result()
                client = server.connected_clients[0]
                await server.approve_unpaired(client.client_id)
                await wait_for(lambda: client.roles_by_family("player"))
                role = client.roles_by_family("player")[0]
                await wait_for(lambda: role.get_player_volume() is not None)
                role.set_player_volume(42)
                await wait_for(lambda: status.get("volume") == 42)
                role.set_player_mute(True)
                await wait_for(lambda: status.get("muted"))
                role.set_player_mute(False)
                await wait_for(lambda: not status.get("muted"))
                stream = client.group.start_stream()
                for _ in range(10):
                    stream.prepare_audio(b"\x00\x10\x00\x10" * 4800, AudioFormat(48000, 16, 2))
                    await stream.commit_audio()
                await asyncio.wait_for(received.wait(), timeout=10)
                assert status["audio_streaming"]
                client.group.stop_stream()
                await wait_for(lambda: not status["audio_streaming"])
            finally:
                task.cancel()
                await task
            await wait_for(lambda: not server.connected_clients)
    finally:
        await server.close()
