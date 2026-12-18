"""End-to-end Streamable HTTP JSON-RPC tests for the built-in ``/mcp`` server."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from sendspin_bridge.application.mcp import reset_ha_mcp_runtime_state
from sendspin_bridge.config import hash_password
from sendspin_bridge.services.diagnostics import auth_tokens
from sendspin_bridge.services.ha import ha_mcp_discovery
from tests.support.config_v6 import v6_config


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    import sendspin_bridge.application.config as config_uc
    import sendspin_bridge.config as config

    reset_ha_mcp_runtime_state()
    ha_mcp_discovery.reset_mcp_discovery_state()
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(config_uc, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(config_uc, "_sync_ha_options", lambda *_: None)
    initial = v6_config(
        BRIDGE_NAME="Home Bridge",
        MA_API_URL="http://ma.home.lan:8095",
        MA_API_TOKEN="secret-ma-token",
        MCP_ENABLED=True,
        MCP_HA_DISCOVERY_PROFILE="control",
        AUTH_ENABLED=True,
        AUTH_PASSWORD_HASH=hash_password("test-password-123"),
        PREFER_SBC_CODEC=False,
        PULSE_LATENCY_MSEC=250,
        players=[
            {
                "id": "spk-1",
                "name": "Kitchen JBL",
                "backend": {"type": "bluetooth_a2dp", "mac": "AA:BB:CC:DD:EE:FF"},
                "prefer_sbc": False,
            }
        ],
    )
    (tmp_path / "config.json").write_text(json.dumps(initial))
    yield
    reset_ha_mcp_runtime_state()
    ha_mcp_discovery.reset_mcp_discovery_state()


def _mcp_post(
    client: TestClient,
    method: str,
    params: dict | None = None,
    *,
    token: str | None = None,
    msg_id: int = 1,
    headers: dict[str, str] | None = None,
):
    req_headers = {"Accept": "application/json, text/event-stream"}
    if token:
        req_headers["Authorization"] = f"Bearer {token}"
    if headers:
        req_headers.update(headers)
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}},
        headers=req_headers,
    )


def test_mcp_gates_disabled_auth_profile_and_cross_site_origin(tmp_path):
    from sendspin_bridge.api.app import create_app

    tok_disabled, _ = auth_tokens.issue_token("no-mcp", mcp_profile="disabled")
    tok_ro, _ = auth_tokens.issue_token("ro-mcp", mcp_profile="read_only")

    # 1. MCP_ENABLED=False returns 404 even with valid token
    cfg_path = tmp_path / "config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg["MCP_ENABLED"] = False
    cfg_path.write_text(json.dumps(cfg))

    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        r = _mcp_post(client, "initialize", token=tok_ro)
        assert r.status_code == 404
        assert r.json()["code"] == "mcp_disabled"

        # Flip MCP_ENABLED=True live
        cfg["MCP_ENABLED"] = True
        cfg_path.write_text(json.dumps(cfg))

        # 2. Missing or invalid bearer token returns 401 when auth enabled
        unauth = _mcp_post(client, "initialize")
        assert unauth.status_code == 401
        assert "Bearer" in unauth.headers.get("www-authenticate", "")

        bad_auth = _mcp_post(client, "initialize", token="wrong.token")
        assert bad_auth.status_code == 401

        # 3. Token with mcp_profile="disabled" returns 403
        refused = _mcp_post(client, "initialize", token=tok_disabled)
        assert refused.status_code == 403
        assert refused.json()["code"] == "mcp_profile_disabled"

        # 4. Cross-site Origin refused with 403
        cross = _mcp_post(
            client,
            "initialize",
            token=tok_ro,
            headers={"Origin": "https://evil.example.com", "Host": "bridge.local:8080"},
        )
        assert cross.status_code == 403
        assert cross.json()["code"] == "cross_site"


def test_mcp_post_works_under_ha_ingress_and_with_spa_mounted(tmp_path):
    from sendspin_bridge.api.app import create_app

    tok_ro, _ = auth_tokens.issue_token("ingress-ro", mcp_profile="read_only")
    cfg_path = tmp_path / "config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg["TRUSTED_PROXIES"] = ["testclient", "127.0.0.1"]
    cfg_path.write_text(json.dumps(cfg))

    app = create_app(config=cfg, serve_spa=True)
    with TestClient(app) as client:
        ingress_headers = {"X-Ingress-Path": "/api/hassio_ingress/test_tok"}
        unauth = _mcp_post(client, "tools/list", headers=ingress_headers)
        assert unauth.status_code == 401
        assert unauth.status_code != 405

        ok = _mcp_post(client, "tools/list", token=tok_ro, headers=ingress_headers)
        assert ok.status_code == 200
        tools = ok.json()["result"]["tools"]
        assert any(t["name"] == "bridge_status" for t in tools)


def test_mcp_profile_isolation_tools_resources_prompts_and_redaction():
    from sendspin_bridge.api.app import create_app

    tok_ro, _ = auth_tokens.issue_token("agent-ro", mcp_profile="read_only")
    tok_ctl, _ = auth_tokens.issue_token("ha-ctl", mcp_profile="control")
    tok_ts, _ = auth_tokens.issue_token("agent-ts", mcp_profile="troubleshoot")

    cfg = json.loads((auth_tokens.load_config()).__repr__()) if False else auth_tokens.load_config()
    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        # Check tool lists per profile
        r_ro = _mcp_post(client, "tools/list", token=tok_ro)
        assert r_ro.status_code == 200
        ro_names = {t["name"] for t in r_ro.json()["result"]["tools"]}
        assert ro_names == {
            "bridge_status",
            "speaker_detail",
            "diagnostics_summary",
            "troubleshoot_analyze",
            "tail_logs",
            "recovery_timeline",
            "run_safe_check",
            "hardware_entity_detail",
            "sync_group_detail",
            "setting_info",
        }
        assert all(len(name) <= 40 for name in ro_names)

        r_ctl = _mcp_post(client, "tools/list", token=tok_ctl)
        ctl_names = {t["name"] for t in r_ctl.json()["result"]["tools"]}
        assert "speaker_reconnect" in ctl_names
        assert "speaker_volume" in ctl_names
        assert "apply_troubleshoot_settings" not in ctl_names

        r_ts = _mcp_post(client, "tools/list", token=tok_ts)
        ts_names = {t["name"] for t in r_ts.json()["result"]["tools"]}
        assert "apply_troubleshoot_settings" in ts_names
        assert len(ts_names) == 17

        # read_only caller cannot invoke control or troubleshoot tools
        denied_call = _mcp_post(
            client,
            "tools/call",
            {"name": "speaker_reconnect", "arguments": {"speaker": "Kitchen JBL"}},
            token=tok_ro,
        )
        assert denied_call.status_code == 200
        assert denied_call.json()["result"]["isError"] is True

        # tail_logs redacts personal names, MACs, IPs, URLs, and HA discovery is never leaked
        with patch(
            "sendspin_bridge.application.diagnostics._collect_recent_logs",
            return_value=[
                "2026-12-17 - ERROR - Kitchen JBL (AA:BB:CC:DD:EE:FF) failed on http://ma.home.lan:8095 192.168.10.20"
            ],
        ):
            logs_call = _mcp_post(
                client,
                "tools/call",
                {"name": "tail_logs", "arguments": {"lines": 20}},
                token=tok_ro,
            )
        assert logs_call.status_code == 200
        structured_logs = logs_call.json()["result"]["structuredContent"]
        joined = "\n".join(structured_logs["lines"])
        assert "Kitchen JBL" not in joined
        assert "AA:BB:CC:DD:EE:FF" not in joined
        assert "192.168.10.20" not in joined
        assert "<speaker>" in joined
        assert structured_logs["redacted_count"] >= 3

        # troubleshoot token can apply whitelisted settings and rejects secret keys
        bad_apply = _mcp_post(
            client,
            "tools/call",
            {
                "name": "apply_troubleshoot_settings",
                "arguments": {
                    "speaker": "spk-1",
                    "changes": [{"scope": "bridge", "key": "MA_API_TOKEN", "value": "x"}],
                },
            },
            token=tok_ts,
        )
        assert bad_apply.json()["result"]["isError"] is True

        # bridge_status and diagnostics_summary include live hardware controllers and audio sinks
        from sendspin_bridge.services.audio.sink_inventory import LocalCard
        from sendspin_bridge.services.hardware.capabilities import build_capabilities
        from sendspin_bridge.services.hardware.inventory import (
            AudioFacts,
            ControllerFacts,
            EndpointFacts,
            EndpointOwnerFacts,
            InventoryRead,
        )

        fake_inv = InventoryRead(
            as_of="2026-10-31T00:00:00+00:00",
            stale=False,
            stale_after_s=2,
            capabilities=build_capabilities(
                bluetooth=True,
                dbus=True,
                server_name="PulseAudio",
                capture=False,
                default_sink=True,
            ),
            controllers=(
                ControllerFacts(
                    id="hci0",
                    id_synthetic=False,
                    mac="00:11:22:33:44:55",
                    name="bt-host",
                    alias="bt-host",
                    powered=True,
                    present=True,
                    class_of_device="0x6c0000",
                    device_macs=("AA:BB:CC:DD:EE:FF",),
                ),
            ),
            devices=(),
            audio=AudioFacts(
                cards=(
                    LocalCard(
                        name="bluez_card.AA_BB_CC_DD_EE_FF",
                        driver="module-bluez5-device.c",
                        active_profile="a2dp_sink",
                        profiles=(),
                        ports=(),
                    ),
                ),
                sinks=(
                    EndpointFacts(
                        kind="sink",
                        name="bluez_sink.AA_BB_CC_DD_EE_FF.a2dp_sink",
                        description="Kitchen JBL",
                        state="running",
                        sample_spec="s16le 2ch 44100Hz",
                        muted=False,
                        volume=50,
                        active_port=None,
                        active_port_available=None,
                        identifiers={},
                        monitor_of=None,
                        owner=EndpointOwnerFacts(kind="bluetooth", bluetooth="AA:BB:CC:DD:EE:FF"),
                    ),
                ),
                default_sink="sendspin_fallback",
            ),
            degraded=(),
        )
        with patch("sendspin_bridge.application.mcp.read_inventory", return_value=fake_inv):
            bs_call = _mcp_post(client, "tools/call", {"name": "bridge_status", "arguments": {}}, token=tok_ro)
            ds_call = _mcp_post(client, "tools/call", {"name": "diagnostics_summary", "arguments": {}}, token=tok_ro)
        assert bs_call.status_code == 200
        bs_data = bs_call.json()["result"]["structuredContent"]
        assert bs_data["adapters"] == [
            {
                "id": "hci0",
                "mac": "00:11:22:33:44:55",
                "name": "bt-host",
                "powered": True,
                "present": True,
                "device_count": 1,
            }
        ]
        ds_data = ds_call.json()["result"]["structuredContent"]
        assert ds_data["hardware"]["available"] is True
        assert ds_data["hardware"]["controllers"][0]["powered"] is True
        assert ds_data["hardware"]["audio_cards"] == [
            {"name": "bluez_card.AA_BB_CC_DD_EE_FF", "active_profile": "a2dp_sink"}
        ]
        assert ds_data["hardware"]["audio_sinks"][0]["owner_kind"] == "bluetooth"

        with patch("sendspin_bridge.application.assistant._safe_inventory", return_value=fake_inv):
            hw_call = _mcp_post(
                client,
                "tools/call",
                {"name": "hardware_entity_detail", "arguments": {"kind": "bt_controller", "entity_id": "hci0"}},
                token=tok_ro,
            )
            grp_call = _mcp_post(
                client,
                "tools/call",
                {"name": "sync_group_detail", "arguments": {}},
                token=tok_ro,
            )
            set_call = _mcp_post(
                client,
                "tools/call",
                {"name": "setting_info", "arguments": {"key": "MA_API_TOKEN"}},
                token=tok_ro,
            )
        assert hw_call.status_code == 200
        assert hw_call.json()["result"]["structuredContent"]["state"]["mac"] == "00:11:22:33:44:55"
        assert grp_call.status_code == 200
        assert "groups" in grp_call.json()["result"]["structuredContent"]
        assert set_call.status_code == 200
        assert set_call.json()["result"]["structuredContent"]["state"]["current"] == "<redacted>"

        ok_apply = _mcp_post(
            client,
            "tools/call",
            {
                "name": "apply_troubleshoot_settings",
                "arguments": {
                    "speaker": "Kitchen JBL",
                    "changes": [
                        {"scope": "device", "key": "prefer_sbc", "value": True},
                        {"scope": "bridge", "key": "PULSE_LATENCY_MSEC", "value": 600},
                    ],
                },
            },
            token=tok_ts,
        )
        assert ok_apply.status_code == 200
        assert ok_apply.json()["result"]["isError"] is False
        assert ok_apply.json()["result"]["structuredContent"]["restart_needed"] is True

        # Resources and prompts
        res_list = _mcp_post(client, "resources/list", token=tok_ro)
        assert {r["uri"] for r in res_list.json()["result"]["resources"]} == {
            "bridge://status",
            "bridge://diagnostics",
            "bridge://speakers",
        }
        prompt_list = _mcp_post(client, "prompts/list", token=tok_ro)
        assert {p["name"] for p in prompt_list.json()["result"]["prompts"]} == {
            "diagnose_dropouts",
            "diagnose_out_of_sync",
            "diagnose_no_sound",
        }
        prompt_get = _mcp_post(
            client,
            "prompts/get",
            {"name": "diagnose_dropouts", "arguments": {"speaker": "Kitchen JBL"}},
            token=tok_ro,
        )
        assert "troubleshoot_analyze" in prompt_get.json()["result"]["messages"][0]["content"]["text"]


def test_mcp_diagnostics_status_token_patch_and_ha_discovery_sync(monkeypatch, tmp_path):
    import time

    from sendspin_bridge.api.app import create_app

    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-tok")
    monkeypatch.setenv("HOSTNAME", "sendspin-addon")
    announced: list[dict] = []

    def _fake_announce(*, port: int, token: str, mcp_path: str = "/mcp", hostname: str | None = None):
        announced.append({"port": port, "token": token, "mcp_path": mcp_path})
        return "disc-uuid-99"

    monkeypatch.setattr("sendspin_bridge.application.mcp.announce_mcp_server", _fake_announce)
    monkeypatch.setattr("sendspin_bridge.application.mcp.resolve_web_port", lambda: 8080)
    monkeypatch.setattr(
        "sendspin_bridge.application.mcp.get_mcp_discovery_state",
        lambda: {
            "announced": bool(announced),
            "uuid": "disc-uuid-99" if announced else None,
            "url": None,
            "reason": "announced",
            "last_error": None,
        },
    )

    cfg = auth_tokens.load_config()
    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        # Startup sync runs asynchronously on the lifespan loop; wait briefly for thread completion.
        for _ in range(50):
            if announced:
                break
            time.sleep(0.02)
        assert len(announced) == 1
        ha_tok = announced[0]["token"]

        # Discovered HA token can query diagnostics/mcp and call control tools
        status_resp = client.get("/api/v1/diagnostics/mcp", headers={"Authorization": f"Bearer {ha_tok}"})
        assert status_resp.status_code == 200
        status_json = status_resp.json()
        assert status_json["enabled"] is True
        assert status_json["is_ha_addon"] is True
        assert status_json["auth_required"] is True
        assert status_json["port"] > 0
        assert status_json["direct_url"].endswith("/mcp")
        assert status_json["tool_counts"] == {"read_only": 10, "control": 16, "troubleshoot": 17}
        assert status_json["active_tokens_count"] >= 1

        ha_tools = _mcp_post(client, "tools/list", token=ha_tok)
        assert ha_tools.status_code == 200
        assert "speaker_reconnect" in {t["name"] for t in ha_tools.json()["result"]["tools"]}

    # Standalone auth-off allows token profile management and anonymous read_only access
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    cfg_path = tmp_path / "config.json"
    cfg_off = json.loads(cfg_path.read_text())
    cfg_off["AUTH_ENABLED"] = False
    cfg_path.write_text(json.dumps(cfg_off))

    app_off = create_app(config=cfg_off, serve_spa=False)
    with TestClient(app_off) as client:
        issued = client.post("/api/v1/auth/tokens", json={"label": "cursor", "mcp_profile": "read_only"})
        assert issued.status_code == 201
        tok_id = issued.json()["record"]["id"]
        patched = client.patch(f"/api/v1/auth/tokens/{tok_id}", json={"mcp_profile": "troubleshoot"})
        assert patched.status_code == 200
        assert patched.json()["mcp_profile"] == "troubleshoot"

        anon_list = _mcp_post(client, "tools/list")
        assert anon_list.status_code == 200
        assert "speaker_reconnect" not in {t["name"] for t in anon_list.json()["result"]["tools"]}
