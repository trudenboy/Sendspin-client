"""Timing changes cross the same interface from HTTP, HA and the initializer."""

from types import SimpleNamespace

import pytest

from sendspin_bridge.application.errors import UseCaseError
from sendspin_bridge.bridge.exceptions import IPCError
from sendspin_bridge.services.audio.speaker_timing import SpeakerTiming


def speaker():
    host = SimpleNamespace(status={"static_delay_ms": 0}, static_delay_ms=0, commands=[])
    host.is_running = lambda: True
    host._update_status = host.status.update

    async def send(command):
        host.commands.append(command)

    host.send_command = send
    return host


async def test_a_change_applies_then_persists_with_provenance():
    host = speaker()
    saved = []
    owner = SpeakerTiming(host, persist=lambda *args: saved.append(args), busy=lambda: False)
    assert await owner.change("static_delay_ms", 42, source="manual") == 42
    assert host.commands[0].value == 42
    assert host.static_delay_ms == 42
    assert saved == [("static_delay_ms", 42, "manual", None)]
    assert host.status["static_delay_source"] == "manual"


async def test_an_ipc_failure_commits_neither_parent_state_nor_file():
    host = speaker()
    saved = []

    async def refuse(_command):
        raise IPCError("the daemon went away")

    host.send_command = refuse
    owner = SpeakerTiming(host, persist=lambda *args: saved.append(args), busy=lambda: False)
    with pytest.raises(IPCError):
        await owner.change("static_delay_ms", 42)
    assert host.static_delay_ms == 0
    assert saved == []


async def test_an_external_write_cannot_interrupt_a_group_measurement():
    host = speaker()
    owner = SpeakerTiming(host, busy=lambda: True)
    with pytest.raises(UseCaseError) as error:
        await owner.change("static_delay_ms", 42)
    assert error.value.code == "session_active"
    assert host.commands == []


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 5001, True])
async def test_invalid_timing_cannot_reach_the_daemon(value):
    host = speaker()
    owner = SpeakerTiming(host, busy=lambda: False)
    with pytest.raises(UseCaseError):
        await owner.change("static_delay_ms", value)
    assert host.commands == []


@pytest.mark.parametrize("protected", ["group", "air"])
async def test_auto_pending_does_not_initialize_an_already_targeted_speaker(protected, monkeypatch):
    from sendspin_bridge.services.audio.latency_recommendation import LatencyRecommendation

    host = speaker()
    host.status["static_delay_source"] = "auto_pending"
    host.player_id = "speaker-a"
    host.air_calibration_ms = 150 if protected == "air" else None
    monkeypatch.setattr(
        "sendspin_bridge.services.music_assistant.ma_runtime_state.get_ma_group_for_player_id",
        lambda _id: {"id": "group"} if protected == "group" else None,
    )
    owner = SpeakerTiming(host, busy=lambda: False)
    recommendation = LatencyRecommendation(150, "bluez_delay_report", "medium", "Reported delay")
    assert not await owner.initialize(recommendation, "sbc")
    assert host.commands == []


async def test_a_server_observation_wins_over_an_in_flight_local_change():
    host = speaker()
    saved = []
    owner = SpeakerTiming(host, persist=lambda *args: saved.append(args), busy=lambda: False)
    host._schedule_persist = lambda _key, save, identity, value: save(identity, value)

    async def command_then_remote_edit(command):
        host.commands.append(command)
        owner.observe_server(80)

    host.send_command = command_then_remote_edit
    with pytest.raises(UseCaseError) as error:
        await owner.change("static_delay_ms", 42)
    assert error.value.code == "timing_changed"
    assert host.static_delay_ms == 80
    assert saved == [("static_delay_ms", 80, "music_assistant", None)]


async def test_a_debounced_old_server_value_cannot_overwrite_a_new_manual_change():
    host = speaker()
    saved, callbacks = [], []
    host._schedule_persist = lambda _key, save, identity, value: callbacks.append((save, identity, value))
    owner = SpeakerTiming(host, persist=lambda *args: saved.append(args), busy=lambda: False)
    owner.observe_server(80)
    await owner.change("static_delay_ms", 42)
    save, identity, value = callbacks[0]
    save(identity, value)  # the old debounce fires after the user's newer write
    assert saved == [("static_delay_ms", 42, "manual", None)]


async def test_persistence_failure_is_reported_as_applied_but_not_saved():
    host = speaker()

    def fail(*_args):
        raise PermissionError("read-only config")

    owner = SpeakerTiming(host, persist=fail, busy=lambda: False)
    with pytest.raises(UseCaseError) as error:
        await owner.change("static_delay_ms", 42)
    assert error.value.code == "config_write_failed"
    assert host.static_delay_ms == 42
    assert host.status["static_delay_source"] == "manual"


async def test_observe_server_zero_is_deferred_while_ma_calibration_is_active():
    import asyncio

    host = speaker()
    host.player_id = "spk-1"
    host.static_delay_ms = 120
    host.status["static_delay_ms"] = 120
    saved = []
    measurement_calls = []
    host._schedule_persist = lambda _key, save, identity, value: save(identity, value)

    async def set_measurement(enabled, **_kwargs):
        measurement_calls.append(enabled)

    host.set_measurement_mode = set_measurement

    async def active_checker(_ids):
        return True

    owner = SpeakerTiming(
        host,
        persist=lambda *args: saved.append(args),
        busy=lambda: False,
        calibration_checker=active_checker,
    )
    owner.observe_server(0)
    await asyncio.sleep(0)
    assert host.status["static_delay_ms"] == 0
    assert saved == []
    assert measurement_calls == [True]

    await owner.on_calibration_session_ended(persist_if_zero=True)
    assert measurement_calls == [True, False]
    assert saved == [("static_delay_ms", 0, "music_assistant", None)]


async def test_observe_server_zero_persists_when_calibration_is_inactive():
    """Matches MA 2.11 #9048: a speaker returning after calibration ends receives 0 and persists it."""
    import asyncio

    host = speaker()
    host.player_id = "spk-1"
    host.static_delay_ms = 120
    host.status["static_delay_ms"] = 120
    saved = []
    measurement_calls = []
    host._schedule_persist = lambda _key, save, identity, value: save(identity, value)

    async def set_measurement(enabled, **_kwargs):
        measurement_calls.append(enabled)

    host.set_measurement_mode = set_measurement

    async def inactive_checker(_ids):
        return False

    owner = SpeakerTiming(
        host,
        persist=lambda *args: saved.append(args),
        busy=lambda: False,
        calibration_checker=inactive_checker,
    )
    owner.observe_server(0)
    await asyncio.sleep(0)
    assert host.status["static_delay_ms"] == 0
    assert measurement_calls == []
    assert saved == [("static_delay_ms", 0, "music_assistant", None)]


async def test_speaker_timing_captures_active_codec_and_delay_profile_on_observe_and_change():
    import asyncio
    from types import SimpleNamespace

    host = speaker()
    host.player_id = "spk-prof"
    host.bt_manager = SimpleNamespace(effective_adapter_mac="c0:fb:f9:62:d7:d6")
    host.status.update(
        {
            "bt_codec_name": "SBC",
            "bt_reported_delay_ms": 128.0,
            "air_sensor": {"state": "locked", "codec": "sbc", "rate": 44100, "adapter": "C0:FB:F9:62:D7:D6"},
            "playout": {"air_bias_state": "active", "air_host_offset": {"offset_ms": 12.5}},
        }
    )
    saved = []
    host._schedule_persist = lambda _key, save, identity, value: save(identity, value)
    owner = SpeakerTiming(host, persist=lambda *args: saved.append(args), busy=lambda: False)

    owner.observe_server(145)
    await asyncio.sleep(0)

    assert host.status["static_delay_codec"] == "sbc"
    assert saved[-1] == ("static_delay_ms", 145, "music_assistant", "sbc")
    profile = host.delay_profiles_map["sbc:44100:C0:FB:F9:62:D7:D6"]
    assert profile["static_delay_ms"] == 145.0
    assert profile["avdtp_reported_ms"] == 128.0
    assert profile["air_sensor_active"] is True
    assert profile["air_host_offset_ms"] == 12.5

    await owner.change("static_delay_ms", 160, source="manual")
    assert host.status["static_delay_codec"] == "sbc"
    assert saved[-1] == ("static_delay_ms", 160, "manual", "sbc")
    assert host.delay_profiles_map["sbc:44100:C0:FB:F9:62:D7:D6"]["static_delay_ms"] == 160.0
