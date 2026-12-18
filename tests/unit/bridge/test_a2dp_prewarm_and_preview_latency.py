"""Unit tests for A2DP measurement-mode pre-warm and live preview latency updates."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sendspin_bridge.bridge.client import BLUETOOTH, PULSE_SINK, DeviceStatus, SendspinClient
from sendspin_bridge.services.audio.speaker_timing import SpeakerTiming


def _make_stub_client(
    *,
    backend_type: str = BLUETOOTH,
    sink: str | None = "bluez_sink.AA_BB_CC_DD_EE_FF.a2dp_sink",
    bluetooth_connected: bool = True,
    playing: bool = False,
    bt_power_save: bool = False,
) -> SendspinClient:
    client = SendspinClient.__new__(SendspinClient)
    client.player_name = "Test Speaker"
    client.player_id = "player-1"
    client.config_id = "cfg-1"
    client.backend_type = backend_type
    client.bluetooth_sink_name = sink
    client.measurement_mode = False
    client._measurement_mode_timer = None
    client._a2dp_prewarm_task = None
    client.static_delay_ms = 120.0
    client.delay_profiles_map = {}
    client.bt_manager = SimpleNamespace(mac_address="AA:BB:CC:DD:EE:FF", effective_adapter_mac="00:11:22:33:44:55")
    client.status = DeviceStatus(
        backend_type=backend_type,
        audio_sink=sink,
        bluetooth_connected=bluetooth_connected,
        playing=playing,
        bt_power_save=bt_power_save,
        bt_codec_name="sbc",
        static_delay_ms=120.0,
    )
    client.is_running = lambda: True  # type: ignore[method-assign]
    client.send_command = AsyncMock()  # type: ignore[method-assign]
    client._update_status = lambda patch: client.status.update(patch)  # type: ignore[method-assign]
    client._exit_power_save = AsyncMock()  # type: ignore[method-assign]
    return client


@pytest.mark.asyncio
async def test_a2dp_prewarm_runs_silent_paplay_on_measurement_start_and_not_on_ttl_refresh(monkeypatch):
    client = _make_stub_client(bt_power_save=True)
    spawned: list[tuple[tuple[object, ...], bytes]] = []

    class _FakeStdin:
        def __init__(self) -> None:
            self.buf = bytearray()

        def write(self, data: bytes) -> None:
            self.buf.extend(data)

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

    class _FakeProc:
        def __init__(self, args: tuple[object, ...]) -> None:
            self.returncode = 0
            self.stdin = _FakeStdin()
            self._args = args

        async def wait(self) -> int:
            spawned.append((self._args, bytes(self.stdin.buf)))
            return 0

    async def _fake_exec(*args, **_kwargs):
        return _FakeProc(args)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)

    await client.set_measurement_mode(True, ttl_s=600.0)
    assert client._a2dp_prewarm_task is not None
    await client._a2dp_prewarm_task

    assert client.status["a2dp_prewarm_state"] == "ready"
    client._exit_power_save.assert_awaited_once()
    assert len(spawned) == 1
    assert spawned[0][0][:2] == ("paplay", "--device=bluez_sink.AA_BB_CC_DD_EE_FF.a2dp_sink")
    assert len(spawned[0][1]) == 48000 * 2 * 2 * 3 // 2
    assert set(spawned[0][1]) == {0}

    # TTL refresh while already in measurement mode must not re-run paplay
    await client.set_measurement_mode(True, ttl_s=600.0)
    assert len(spawned) == 1

    # Leaving measurement mode resets prewarm state cleanly
    await client.set_measurement_mode(False)
    assert client.status["a2dp_prewarm_state"] == "idle"


@pytest.mark.asyncio
async def test_a2dp_prewarm_skips_paplay_when_already_playing_or_pulse_sink(monkeypatch):
    async def _boom(*_args, **_kwargs):
        raise AssertionError("paplay should not be called")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _boom)

    playing_bt = _make_stub_client(playing=True)
    await playing_bt.set_measurement_mode(True)
    assert playing_bt._a2dp_prewarm_task is not None
    await playing_bt._a2dp_prewarm_task
    assert playing_bt.status["a2dp_prewarm_state"] == "ready"

    pulse = _make_stub_client(backend_type=PULSE_SINK, bluetooth_connected=False)
    await pulse.set_measurement_mode(True)
    assert pulse._a2dp_prewarm_task is None
    assert pulse.status["a2dp_prewarm_state"] == "idle"


@pytest.mark.asyncio
async def test_speaker_timing_preview_applies_live_without_persisting():
    client = _make_stub_client()
    client._schedule_persist = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    persisted: list[tuple[str, int, str, str | None]] = []

    timing = SpeakerTiming(
        client,
        persist=lambda field, value, source, codec: persisted.append((field, value, source, codec)),
    )

    out_preview = await timing.change("static_delay_ms", 145, source="manual", codec="sbc", preview=True)
    assert out_preview == 145
    assert client.static_delay_ms == 145.0
    assert client.status["static_delay_ms"] == 145
    assert persisted == []
    assert client.delay_profiles_map == {}

    out_commit = await timing.change("static_delay_ms", 150, source="manual", codec="sbc", preview=False)
    assert out_commit == 150
    assert client.status["static_delay_ms"] == 150
    assert persisted == [("static_delay_ms", 150, "manual", "sbc")]
    assert len(client.delay_profiles_map) == 1
