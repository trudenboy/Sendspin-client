"""Unit tests for Home Assistant Supervisor MCP discovery client."""

from __future__ import annotations

import io
import json
from urllib.error import HTTPError, URLError

import pytest

from sendspin_bridge.services.ha import ha_mcp_discovery


class _FakeResponse:
    def __init__(self, payload: object) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


@pytest.fixture(autouse=True)
def _reset_env_and_state(monkeypatch):
    ha_mcp_discovery.reset_mcp_discovery_state()
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("HOSTNAME", raising=False)
    yield
    ha_mcp_discovery.reset_mcp_discovery_state()


def test_announce_short_circuits_outside_ha_and_in_demo_mode(monkeypatch):
    called = False

    def _boom(*_a, **_k):
        nonlocal called
        called = True
        raise AssertionError("Should not reach Supervisor outside HA runtime")

    monkeypatch.setattr(ha_mcp_discovery._ur, "urlopen", _boom)
    assert ha_mcp_discovery.announce_mcp_server(port=62144, token="tok") is None
    assert ha_mcp_discovery.get_mcp_discovery_state()["reason"] == "not_ha_runtime"
    assert called is False

    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-secret")
    monkeypatch.setenv("DEMO_MODE", "true")
    assert ha_mcp_discovery.announce_mcp_server(port=62144, token="tok") is None
    assert ha_mcp_discovery.get_mcp_discovery_state()["reason"] == "not_ha_runtime"
    assert called is False


def test_announce_and_withdraw_lifecycle(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-token-123")
    monkeypatch.setenv("HOSTNAME", "local-sendspin-bt-bridge")
    calls: list[tuple[str, str, dict | None]] = []

    def _urlopen(req, **_kw):
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        calls.append((req.get_method(), req.full_url, body))
        assert req.get_header("Authorization") == "Bearer sv-token-123"
        if req.get_method() == "POST":
            return _FakeResponse({"result": "ok", "data": {"uuid": "disc-uuid-42"}})
        return _FakeResponse({"result": "ok", "data": {}})

    monkeypatch.setattr(ha_mcp_discovery._ur, "urlopen", _urlopen)

    uuid = ha_mcp_discovery.announce_mcp_server(port=62144, token="mcp-plain-secret", mcp_path="/mcp")
    assert uuid == "disc-uuid-42"
    assert calls[0] == (
        "POST",
        "http://supervisor/discovery",
        {
            "service": "mcp",
            "config": {
                "url": "http://local-sendspin-bt-bridge:62144/mcp",
                "token": "mcp-plain-secret",
            },
        },
    )
    snap = ha_mcp_discovery.get_mcp_discovery_state()
    assert snap["announced"] is True
    assert snap["uuid"] == "disc-uuid-42"
    assert snap["url"] == "http://local-sendspin-bt-bridge:62144/mcp"
    assert snap["reason"] == "announced"

    withdrawn = ha_mcp_discovery.withdraw_mcp_server()
    assert withdrawn is True
    assert calls[1] == ("DELETE", "http://supervisor/discovery/disc-uuid-42", None)
    snap_after = ha_mcp_discovery.get_mcp_discovery_state()
    assert snap_after["announced"] is False
    assert snap_after["reason"] == "withdrawn"


def test_announce_handles_403_and_network_errors_without_leaking_tokens(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-secret")

    def _http_403(req, **_kw):
        raise HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b""))

    monkeypatch.setattr(ha_mcp_discovery._ur, "urlopen", _http_403)
    assert ha_mcp_discovery.announce_mcp_server(port=8080, token="secret-mcp-tok") is None
    snap = ha_mcp_discovery.get_mcp_discovery_state()
    assert snap["announced"] is False
    assert snap["reason"] == "supervisor_refused_403"
    assert "secret-mcp-tok" not in str(snap)

    monkeypatch.setattr(ha_mcp_discovery._ur, "urlopen", lambda *_a, **_k: (_ for _ in ()).throw(URLError("down")))
    assert ha_mcp_discovery.announce_mcp_server(port=8080, token="secret-mcp-tok") is None
    assert ha_mcp_discovery.get_mcp_discovery_state()["reason"] == "announce_failed"
