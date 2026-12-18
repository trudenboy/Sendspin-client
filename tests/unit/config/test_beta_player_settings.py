"""Tests for beta-only delay profile clearing and per-speaker prefer_sbc override."""

from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from sendspin_bridge.api.app import create_app
from sendspin_bridge.services.bluetooth.device_activation import DeviceActivationContext, activate_device


def test_clear_player_delay_profiles_and_delete_endpoint(tmp_path, monkeypatch):
    import sendspin_bridge.config as config_mod
    from sendspin_bridge.application import devices as dev_app
    from sendspin_bridge.config.players import player_id_for_mac

    mac = "AA:BB:CC:DD:EE:FF"
    pid = player_id_for_mac(mac)
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "CONFIG_SCHEMA_VERSION": 6,
                "players": [{"id": pid, "name": "Test Speaker", "backend": {"type": "bluetooth_a2dp", "mac": mac}}],
                "PLAYER_STATE": {
                    pid: {
                        "delay_profiles": {
                            "sbc:44100:00:11:22:33:44:55": {
                                "static_delay_ms": 140.0,
                                "samples": [140.0],
                                "source": "music_assistant",
                                "codec": "sbc",
                                "sample_rate": 44100,
                                "adapter": "00:11:22:33:44:55",
                                "air_sensor_active": False,
                                "updated_at": "2026-12-17T12:00:00+00:00",
                            }
                        }
                    }
                },
            }
        )
    )
    monkeypatch.setattr(config_mod, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_file)

    fake_client = SimpleNamespace(
        player_id=pid,
        config_id=pid,
        delay_profiles_map={"sbc:44100:00:11:22:33:44:55": {"static_delay_ms": 140.0}},
        bt_manager=SimpleNamespace(mac_address=mac),
        status={},
    )
    fake_client._update_status = lambda upd: fake_client.status.update(upd)
    monkeypatch.setattr(dev_app, "find_client", lambda _id: fake_client)

    app = create_app(config={"AUTH_ENABLED": False}, serve_spa=False)
    client = TestClient(app)

    resp = client.delete(f"/api/v1/devices/{pid}/delay-profiles")
    assert resp.status_code == 200
    assert resp.json() == {"cleared": True, "delay_profiles": {}}
    assert fake_client.delay_profiles_map == {}
    assert fake_client.status["delay_profiles"] == {}

    saved = json.loads(cfg_file.read_text())
    assert "delay_profiles" not in saved["PLAYER_STATE"][pid]


def test_per_speaker_prefer_sbc_overrides_bridge_global():
    seen_prefer_sbc: list[bool] = []

    class _FakeClient:
        def __init__(self, *_a, **_kw):
            self.config_id = None
            self.bt_manager = None

        def _update_status(self, _upd):
            return None

    class _FakeBtManager:
        def __init__(self, _mac, **kwargs):
            seen_prefer_sbc.append(bool(kwargs.get("prefer_sbc")))

        def check_bluetooth_available(self):
            return True

    ctx = DeviceActivationContext(
        server_host="127.0.0.1",
        server_port=8927,
        effective_bridge="",
        prefer_sbc=False,
        bt_check_interval=10,
        bt_max_reconnect_fails=0,
        bt_churn_threshold=0,
        bt_churn_window=300.0,
        enable_a2dp_sink_recovery_dance=True,
        enable_pa_module_reload=False,
        enable_adapter_auto_recovery=False,
        bluetooth_adapters=[],
        enable_rssi_badge=False,
        base_listen_port=8928,
        client_factory=_FakeClient,
        bt_manager_factory=_FakeBtManager,
        default_player_name="Speaker",
    )

    activate_device({"mac": "AA:BB:CC:DD:EE:01", "prefer_sbc": True}, index=0, context=ctx, default_player_name="A")
    activate_device({"mac": "AA:BB:CC:DD:EE:02"}, index=1, context=ctx, default_player_name="B")
    ctx_global_true = DeviceActivationContext(**{**ctx.__dict__, "prefer_sbc": True})
    activate_device(
        {"mac": "AA:BB:CC:DD:EE:03", "prefer_sbc": False}, index=2, context=ctx_global_true, default_player_name="C"
    )

    assert seen_prefer_sbc == [True, False, False]
