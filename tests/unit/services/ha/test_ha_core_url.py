from __future__ import annotations

import io
import json
from unittest.mock import patch
from urllib.error import URLError

import pytest

from sendspin_bridge.services.ha.ha_core_url import (
    ha_ws_url_for,
    reset_ha_core_url_cache,
    resolve_ha_core_url,
    ssl_context_for_ha_url,
)


@pytest.fixture(autouse=True)
def _clear_ha_url_cache():
    reset_ha_core_url_cache()
    yield
    reset_ha_core_url_cache()


def _fake_core_info(port: int, use_ssl: bool):
    payload = json.dumps({"result": "ok", "data": {"port": port, "ssl": use_ssl}}).encode()
    return io.BytesIO(payload)


def test_env_override_takes_precedence(monkeypatch):
    monkeypatch.setenv("HA_CORE_URL", "https://custom-ha.local:8443/")
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sup-tok")
    with patch("sendspin_bridge.services.ha.ha_core_url._ur.urlopen") as mock_open:
        assert resolve_ha_core_url() == "https://custom-ha.local:8443"
    mock_open.assert_not_called()


def test_non_addon_returns_default_without_calling_supervisor(monkeypatch):
    monkeypatch.delenv("HA_CORE_URL", raising=False)
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    with patch("sendspin_bridge.services.ha.ha_core_url._ur.urlopen") as mock_open:
        assert resolve_ha_core_url() == "http://homeassistant:8123"
    mock_open.assert_not_called()


@pytest.mark.parametrize(
    ("port", "use_ssl", "expected_http", "expected_ws"),
    [
        (8123, False, "http://homeassistant:8123", "ws://homeassistant:8123/api/websocket"),
        (80, False, "http://homeassistant", "ws://homeassistant/api/websocket"),
        (443, False, "http://homeassistant:443", "ws://homeassistant:443/api/websocket"),
        (443, True, "https://homeassistant", "wss://homeassistant/api/websocket"),
        (8443, True, "https://homeassistant:8443", "wss://homeassistant:8443/api/websocket"),
    ],
)
def test_supervisor_core_info_port_and_tls_schemes(monkeypatch, port, use_ssl, expected_http, expected_ws):
    monkeypatch.delenv("HA_CORE_URL", raising=False)
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sup-tok")
    with patch(
        "sendspin_bridge.services.ha.ha_core_url._ur.urlopen",
        return_value=_fake_core_info(port, use_ssl),
    ) as mock_open:
        assert resolve_ha_core_url() == expected_http
        # Cached on second call
        assert resolve_ha_core_url() == expected_http
    mock_open.assert_called_once()
    assert ha_ws_url_for() == expected_ws


def test_force_refresh_picks_up_updated_port(monkeypatch):
    monkeypatch.delenv("HA_CORE_URL", raising=False)
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sup-tok")
    with patch(
        "sendspin_bridge.services.ha.ha_core_url._ur.urlopen",
        side_effect=[_fake_core_info(8123, False), _fake_core_info(443, False)],
    ) as mock_open:
        assert resolve_ha_core_url() == "http://homeassistant:8123"
        assert resolve_ha_core_url() == "http://homeassistant:8123"
        assert resolve_ha_core_url(force_refresh=True) == "http://homeassistant:443"
    assert mock_open.call_count == 2


def test_supervisor_failure_falls_back_to_default(monkeypatch):
    monkeypatch.delenv("HA_CORE_URL", raising=False)
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sup-tok")
    with patch(
        "sendspin_bridge.services.ha.ha_core_url._ur.urlopen",
        side_effect=URLError("unreachable"),
    ):
        assert resolve_ha_core_url() == "http://homeassistant:8123"


def test_ssl_context_scoped_to_internal_homeassistant_only(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sup-tok")
    assert ssl_context_for_ha_url("https://homeassistant/auth/login_flow") is not None
    assert ssl_context_for_ha_url("wss://homeassistant/api/websocket") is not None
    assert ssl_context_for_ha_url("http://homeassistant:443/auth/login_flow") is None
    assert ssl_context_for_ha_url("https://example.com:443/auth/login_flow") is None

    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    assert ssl_context_for_ha_url("https://homeassistant/auth/login_flow") is None
