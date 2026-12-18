"""Tests for env-backed BridgeConfig settings and retired SMOOTH_RESTART cleanup."""

from __future__ import annotations

from sendspin_bridge.config.model import default_config_dict


def test_default_config_drops_smooth_restart_and_uses_utc_and_env_defaults():
    cfg = default_config_dict()
    assert "SMOOTH_RESTART" not in cfg
    assert cfg["TZ"] == "UTC"
    assert cfg["SINK_RETRY_COUNT"] == 5
    assert cfg["SENDSPIN_STRICT_SSRF"] is False
    assert cfg["SENDSPIN_PLAYOUT_DEBUG"] is False
    assert cfg["SENDSPIN_AIR_DEBUG"] is False
    assert cfg["PLAYOUT_RATE"] is False
    assert cfg["HA_CORE_URL"] == ""
    assert cfg["SENDSPIN_SOURCE_NODE"] == ""


def test_sink_retry_count_config_and_env_precedence(monkeypatch):
    from sendspin_bridge.bluetooth import audio as bt_audio

    monkeypatch.delenv("SINK_RETRY_COUNT", raising=False)
    monkeypatch.setattr(bt_audio, "_SINK_RETRY_COUNT", 5)
    monkeypatch.setattr("sendspin_bridge.config.load_config", lambda: {"SINK_RETRY_COUNT": 12})
    assert bt_audio._get_sink_retry_count() == 12

    monkeypatch.setenv("SINK_RETRY_COUNT", "3")
    assert bt_audio._get_sink_retry_count() == 3


def test_strict_ssrf_config_and_env_precedence(monkeypatch):
    from sendspin_bridge.services.infrastructure import url_safety

    monkeypatch.delenv("SENDSPIN_STRICT_SSRF", raising=False)
    monkeypatch.setattr("sendspin_bridge.config.load_config", lambda: {"SENDSPIN_STRICT_SSRF": True})
    assert url_safety.strict_ssrf_enabled() is True

    monkeypatch.setenv("SENDSPIN_STRICT_SSRF", "0")
    assert url_safety.strict_ssrf_enabled() is False


def test_ha_core_url_config_and_env_precedence(monkeypatch):
    from sendspin_bridge.services.ha import ha_core_url

    monkeypatch.delenv("HA_CORE_URL", raising=False)
    monkeypatch.setattr("sendspin_bridge.config.load_config", lambda: {"HA_CORE_URL": "https://ha.example:8443/"})
    assert ha_core_url.resolve_ha_core_url() == "https://ha.example:8443"

    monkeypatch.setenv("HA_CORE_URL", "http://127.0.0.1:8123/")
    assert ha_core_url.resolve_ha_core_url() == "http://127.0.0.1:8123"


def test_source_node_config_and_env_precedence(monkeypatch):
    from sendspin_bridge.services.source.backends import backend_for

    monkeypatch.delenv("SENDSPIN_SOURCE_NODE", raising=False)
    monkeypatch.setattr("sendspin_bridge.config.load_config", lambda: {"SENDSPIN_SOURCE_NODE": "pw.from_config"})
    pw = backend_for("pipewire")
    assert pw is not None
    assert pw._fixed_node == "pw.from_config"

    monkeypatch.setenv("SENDSPIN_SOURCE_NODE", "pw.from_env")
    pw_env = backend_for("pipewire")
    assert pw_env is not None
    assert pw_env._fixed_node == "pw.from_env"
