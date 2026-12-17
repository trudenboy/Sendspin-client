"""``_sync_ha_options`` mirrors ONLY the minimal bootstrap options to Supervisor."""

from __future__ import annotations

import json
import sys
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def captured_supervisor_post(monkeypatch):
    """Capture the JSON body the bridge would have POSTed to Supervisor."""
    monkeypatch.setenv("SUPERVISOR_TOKEN", "test-token")

    if (
        "sendspin_bridge.application.config" in sys.modules
        and getattr(sys.modules["sendspin_bridge.application.config"], "__file__", None) is None
    ):
        sys.modules.pop("sendspin_bridge.application.config")

    import sendspin_bridge.application.config as M

    monkeypatch.setattr(M, "_detect_runtime", lambda: "ha_addon")

    captured: dict = {}

    def fake_urlopen(req, timeout=10):
        captured["url"] = getattr(req, "full_url", None) or req.get_full_url()
        captured["body"] = json.loads(req.data.decode())
        captured["headers"] = dict(req.headers.items())

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"result":"ok"}'

        return _Resp()

    import urllib.request as ur

    monkeypatch.setattr(ur, "urlopen", fake_urlopen)
    return M, captured


def test_only_minimal_bootstrap_options_are_mirrored(captured_supervisor_post):
    M, captured = captured_supervisor_post
    config = {
        "SENDSPIN_SERVER": "192.168.1.50",
        "SENDSPIN_PORT": 8927,
        "BRIDGE_NAME": "Living Room",
        "TZ": "Europe/Berlin",
        "BASE_LISTEN_PORT": 8930,
        "LOG_LEVEL": "DEBUG",
        "BLUETOOTH_DEVICES": [],
        "BLUETOOTH_ADAPTERS": [{"id": "hci0", "mac": "AA:BB:CC:DD:EE:FF", "name": "Built-in"}],
        "BT_MAX_RECONNECT_FAILS": 5,
        "HA_AREA_NAME_ASSIST_ENABLED": False,
        "AUTH_ENABLED": True,
        "HA_INTEGRATION": {
            "enabled": True,
            "mode": "mqtt",
            "mqtt": {"broker": "core-mosquitto", "port": 1883},
            "rest": {"advertise_mdns": True, "supervisor_pair": True},
        },
    }
    M._sync_ha_options(config)

    posted = captured["body"]["options"]
    assert posted == {
        "sendspin_server": "192.168.1.50",
        "sendspin_port": 8927,
        "bridge_name": "Living Room",
        "tz": "Europe/Berlin",
        "base_listen_port": 8930,
        "log_level": "debug",
    }


def test_sparse_config_uses_safe_bootstrap_defaults(captured_supervisor_post):
    M, captured = captured_supervisor_post
    M._sync_ha_options({"BLUETOOTH_DEVICES": [], "BLUETOOTH_ADAPTERS": []})
    posted = captured["body"]["options"]
    assert posted == {
        "sendspin_server": "auto",
        "sendspin_port": 8927,
        "bridge_name": "",
        "tz": "",
    }


def test_non_dict_ha_integration_still_mirrors_bootstrap_options(captured_supervisor_post):
    M, captured = captured_supervisor_post
    M._sync_ha_options({"BLUETOOTH_DEVICES": [], "BLUETOOTH_ADAPTERS": [], "HA_INTEGRATION": "garbage"})
    assert "sendspin_server" in captured["body"]["options"]
    assert "ha_integration" not in captured["body"]["options"]


def test_no_op_outside_addon_mode(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "")
    if (
        "sendspin_bridge.application.config" in sys.modules
        and getattr(sys.modules["sendspin_bridge.application.config"], "__file__", None) is None
    ):
        sys.modules.pop("sendspin_bridge.application.config")
    import sendspin_bridge.application.config as M

    monkeypatch.setattr(M, "_detect_runtime", lambda: "docker")

    called = MagicMock()
    monkeypatch.setattr("urllib.request.urlopen", called)
    M._sync_ha_options({"HA_INTEGRATION": {"enabled": True, "mode": "mqtt"}})
    called.assert_not_called()
