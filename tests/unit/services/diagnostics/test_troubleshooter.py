"""Unit tests for the symptom troubleshooter, prompt sanitizer, and suggestion validator."""

from __future__ import annotations

import json

import pytest

from sendspin_bridge.services.diagnostics.troubleshooter import (
    MAX_PROMPT_CHARS,
    build_ai_troubleshoot_prompt,
    evaluate_troubleshoot_symptoms,
    format_report_ai_analysis,
    parse_ai_reply,
    redact_text,
    validate_ai_suggestions,
    validate_apply_changes,
)


def _sample_config() -> dict:
    return {
        "BRIDGE_NAME": "Living Room Bridge",
        "MA_API_URL": "http://ma.home.lan:8095",
        "MA_API_TOKEN": "super-secret-token-123",
        "PREFER_SBC_CODEC": False,
        "PULSE_LATENCY_MSEC": 250,
        "players": [
            {
                "id": "dev-1",
                "name": "JBL Charge",
                "room_name": "Living Room",
                "backend": {"type": "bluetooth_a2dp", "mac": "AA:BB:CC:DD:EE:FF"},
                "prefer_sbc": False,
                "allow_call_mode": True,
                "static_delay_ms": 0,
                "volume_controller": "pa",
                "idle_disconnect_minutes": 10,
            }
        ],
    }


def _sample_live_device() -> dict:
    return {
        "id": "rt-1",
        "config_id": "dev-1",
        "name": "JBL Charge",
        "bluetooth": {
            "mac": "AA:BB:CC:DD:EE:FF",
            "connected": True,
            "codec_name": "AAC",
            "rssi_dbm": -82,
            "reported_delay_ms": 140.0,
        },
        "audio": {"streaming": True, "muted": True, "sink_muted": False, "volume": 40},
        "playback": {"server_connected": True},
        "timing": {"static_delay_ms": 0.0, "reanchor_count": 2},
        "health": {"code": "a2dp_unavailable"},
    }


def _sample_diagnostics() -> dict:
    return {
        "version": "3.5.0-beta.4",
        "runtime": "ha_addon",
        "environment": {"audio_server": "pulseaudio 17.0", "bluez": "5.82"},
        "bluetooth_daemon": "running",
        "dbus_available": True,
        "adapters": [{"id": "hci0"}],
        "ma_integration": {
            "configured": True,
            "connected": True,
            "version": "2.11.0",
            "url": "http://ma.home.lan:8095",
        },
    }


def test_evaluate_symptoms_suggests_dropouts_silent_and_sync():
    recovery = {
        "issues": [
            {"key": "delay_profile_mismatch", "severity": "warning"},
            {"key": "missing_sink", "severity": "error"},
        ]
    }
    symptoms = evaluate_troubleshoot_symptoms(
        diagnostics=_sample_diagnostics(),
        recovery_snapshot=recovery,
        config=_sample_config(),
        latency_recommendations={"recommended_pulse_latency_msec": 600},
        live_devices=[_sample_live_device()],
        device_id="rt-1",
    )
    by_id = {s["id"]: s for s in symptoms}

    drop_keys = {(c["scope"], c["key"]): c["proposed"] for c in by_id["dropouts"]["suggested_changes"]}
    assert drop_keys[("device", "prefer_sbc")] is True
    assert drop_keys[("bridge", "PULSE_LATENCY_MSEC")] == 600
    assert any(f["code"] == "weak_rssi" for f in by_id["dropouts"]["findings"])

    sync_codes = {f["code"] for f in by_id["out_of_sync"]["findings"]}
    assert {"delay_profile_mismatch", "sendspin_sync_available"} <= sync_codes
    assert any(a["key"] == "open_device_timing" for a in by_id["out_of_sync"]["actions"])

    silent_codes = {f["code"] for f in by_id["silent"]["findings"]}
    assert {"speaker_muted", "a2dp_unavailable", "missing_sink"} <= silent_codes
    assert any(
        c["scope"] == "device" and c["key"] == "allow_call_mode" and c["proposed"] is False
        for c in by_id["silent"]["suggested_changes"]
    )
    assert any(a["key"] == "unmute_sink" for a in by_id["silent"]["actions"])


def test_evaluate_symptoms_skips_already_effective_settings():
    cfg = _sample_config()
    cfg["PREFER_SBC_CODEC"] = True
    cfg["PULSE_LATENCY_MSEC"] = 600
    cfg["players"][0]["prefer_sbc"] = True
    symptoms = evaluate_troubleshoot_symptoms(
        diagnostics=_sample_diagnostics(),
        recovery_snapshot={"issues": []},
        config=cfg,
        latency_recommendations={"recommended_pulse_latency_msec": 600},
        live_devices=[_sample_live_device()],
        device_id="dev-1",
    )
    dropouts = next(s for s in symptoms if s["id"] == "dropouts")
    assert dropouts["suggested_changes"] == []


def test_redact_text_and_prompt_hide_personal_names_macs_ips_and_secrets():
    cfg = _sample_config()
    logs = [
        "2026-12-17 - ERROR - JBL Charge (AA:BB:CC:DD:EE:FF) failed connecting to http://ma.home.lan:8095 (192.168.10.22)",
        "2026-12-17 - INFO - normal heartbeat ok",
        "2026-12-17 - WARNING - Living Room Bridge daemon stderr: timeout waiting on 10.0.0.5",
    ]
    prompt, allowed, redacted_count = build_ai_troubleshoot_prompt(
        description="My JBL Charge stutters when playing from ma.home.lan",
        diagnostics=_sample_diagnostics(),
        recovery_snapshot={"issues": [{"key": "weak_rssi"}]},
        config=cfg,
        log_lines=logs,
        live_devices=[_sample_live_device()],
        device_id="rt-1",
    )
    assert len(prompt) <= MAX_PROMPT_CHARS
    assert redacted_count >= 4
    for secret in (
        "super-secret-token-123",
        "JBL Charge",
        "AA:BB:CC:DD:EE:FF",
        "ma.home.lan",
        "192.168.10.22",
        "10.0.0.5",
        "Living Room Bridge",
    ):
        assert secret not in prompt
    assert "<speaker>" in prompt
    assert ("bridge", "PREFER_SBC_CODEC") in allowed
    assert ("device", "prefer_sbc") in allowed
    assert ("bridge", "MA_API_TOKEN") not in allowed


def test_redact_text_standalone():
    clean, count = redact_text(
        "Speaker Kitchen at 192.168.1.50 mac aa:bb:cc:11:22:33",
        {"Kitchen": "<speaker>"},
    )
    assert clean == "Speaker <speaker> at <ip> mac <mac>"
    assert count == 3


def test_parse_ai_reply_handles_fenced_json_and_plain_fallback():
    fenced = 'Sure, here is the JSON:\n```json\n{"answer": "Try SBC.", "settings": [{"scope": "device", "key": "prefer_sbc", "value": true}], "analysis": "AAC unstable"}\n```'
    parsed = parse_ai_reply(fenced)
    assert parsed.fallback is False
    assert parsed.answer == "Try SBC."
    assert parsed.analysis == "AAC unstable"
    assert len(parsed.settings) == 1

    plain = parse_ai_reply("Try moving the speaker closer to the host.")
    assert plain.fallback is True
    assert "closer" in plain.answer
    assert plain.settings == []

    with pytest.raises(ValueError):
        parse_ai_reply("   ")


def test_validate_ai_suggestions_filters_invalid_unknown_and_unchanged():
    cfg = _sample_config()
    _, allowed, _ = build_ai_troubleshoot_prompt(
        description="Stutters",
        diagnostics=_sample_diagnostics(),
        recovery_snapshot={"issues": []},
        config=cfg,
        log_lines=[],
        live_devices=[_sample_live_device()],
        device_id="rt-1",
    )
    raw = [
        {"scope": "bridge", "key": "MA_API_TOKEN", "value": "hack"},  # not whitelisted
        {"scope": "bridge", "key": "PREFER_SBC_CODEC", "value": False},  # already False
        {"scope": "bridge", "key": "PULSE_LATENCY_MSEC", "value": True},  # bool is invalid for int
        {"scope": "bridge", "key": "PULSE_LATENCY_MSEC", "value": 99999},  # out of range
        {"scope": "device", "key": "idle_mode", "value": "bogus"},  # invalid enum
        {"scope": "device", "key": "prefer_sbc", "value": True},  # valid 1
        {"scope": "device", "key": "prefer_sbc", "value": True},  # duplicate skipped
        {"key": "PULSE_LATENCY_MSEC", "value": 600},  # valid 2 (scope inferred)
        {"scope": "bridge", "key": "BT_CHECK_INTERVAL", "value": 20},  # valid 3
        {"scope": "device", "key": "allow_call_mode", "value": False},  # valid 4 -> capped at 3
    ]
    accepted, skipped = validate_ai_suggestions(raw, allowed)
    assert len(accepted) == 3
    assert skipped == 7
    assert [(a["scope"], a["key"], a["proposed"]) for a in accepted] == [
        ("device", "prefer_sbc", True),
        ("bridge", "PULSE_LATENCY_MSEC", 600),
        ("bridge", "BT_CHECK_INTERVAL", 20),
    ]

    formatted = format_report_ai_analysis("Likely RF interference", accepted)
    assert "Likely RF interference" in formatted
    assert "Suggested settings:" in formatted


def test_validate_apply_changes_rejects_unlisted_keys_and_computes_restart():
    cfg = _sample_config()
    live = [_sample_live_device()]
    with pytest.raises(ValueError, match="not allowed"):
        validate_apply_changes(
            [{"scope": "bridge", "key": "MA_API_TOKEN", "value": "x"}],
            config=cfg,
            device_id="rt-1",
            live_devices=live,
        )
    with pytest.raises(ValueError, match="device_id is required"):
        validate_apply_changes(
            [{"scope": "device", "key": "prefer_sbc", "value": True}],
            config=cfg,
            device_id=None,
            live_devices=live,
        )

    bridge_upd, dev_upd, restart = validate_apply_changes(
        [
            {"scope": "bridge", "key": "PULSE_LATENCY_MSEC", "value": 600},
            {"scope": "device", "key": "prefer_sbc", "value": True},
        ],
        config=cfg,
        device_id="rt-1",
        live_devices=live,
    )
    assert bridge_upd == {"PULSE_LATENCY_MSEC": 600}
    assert dev_upd == {"prefer_sbc": True}
    assert restart is True
    assert json.dumps(bridge_upd)


def test_bridge_prompt_includes_controllers_all_speakers_issue_attribution_warnings_and_mcp_hint():
    cfg = _sample_config()
    devices = [
        {
            "id": "rt-1",
            "config_id": "cfg-1",
            "name": "ENEBY20",
            "backend": {"type": "bluetooth_a2dp", "adapter": "hci0", "mac": "FC:58:FA:EB:08:6C"},
            "bluetooth": {
                "connected": True,
                "adapter": {"hci": "hci0"},
                "codec_name": "sbc",
                "rssi_dbm": -24,
            },
            "audio": {"streaming": True, "static_delay_ms": 0.0},
            "timing": {},
            "health": {"code": "streaming"},
        },
        {
            "id": "rt-2",
            "config_id": "cfg-2",
            "name": "Timebox-Evo-audio",
            "backend": {"type": "bluetooth_a2dp", "adapter": "hci1", "mac": "B1:21:81:CC:7E:77"},
            "bluetooth": {
                "connected": False,
                "adapter": {"hci": "hci1"},
                "codec_name": None,
                "rssi_dbm": None,
            },
            "audio": {"streaming": False, "static_delay_ms": 330.0},
            "timing": {},
            "health": {"code": "reconnecting"},
        },
    ]
    recovery = {
        "issues": [
            {
                "key": "disconnected",
                "device_name": "Timebox-Evo-audio",
                "params": {"device": "Timebox-Evo-audio", "attempt": 9},
            }
        ]
    }
    hardware_summary = {
        "controllers": [
            {"id": "hci0", "powered": True, "present": True, "device_count": 1},
            {"id": "hci1", "powered": True, "present": True, "device_count": 1},
        ],
        "audio_sinks": [
            {"name": "sendspin_fallback", "state": "idle", "muted": False, "owner_kind": "internal"},
            {
                "name": "bluez_sink.FC_58_FA_EB_08_6C.a2dp_sink",
                "state": "running",
                "muted": False,
                "owner_kind": "bluetooth",
            },
        ],
        "default_sink": "sendspin_fallback",
    }
    log_lines = [
        "2026-12-17 23:00:48,368 - sendspin_bridge.bluetooth.manager - WARNING - Failed to connect (not connected after 5 status checks): br-connection-page-timeout",
        "2026-12-17 23:01:09,604 - sendspin_bridge.bluetooth.manager - WARNING - Failed to connect (not connected after 5 status checks): br-connection-page-timeout",
        "2026-12-17 23:02:00,000 - sendspin_bridge.bluetooth.manager - WARNING - Timebox-Evo-audio adapter timeout on B1:21:81:CC:7E:77",
    ]

    prompt_no_mcp, _, _ = build_ai_troubleshoot_prompt(
        description="ENEBY20 works while adapter seems off",
        diagnostics=_sample_diagnostics(),
        recovery_snapshot=recovery,
        config=cfg,
        log_lines=log_lines,
        live_devices=devices,
        device_id=None,
        hardware_summary=hardware_summary,
        allow_mcp_tools=False,
    )
    assert "Bluetooth controllers:" in prompt_no_mcp
    assert "hci0: powered=True, present=True, devices=1" in prompt_no_mcp
    assert "Audio sinks: 2 total (1 bluetooth, default=sendspin_fallback)" in prompt_no_mcp
    assert "Active recovery issues: disconnected (speaker_2, attempt=9)" in prompt_no_mcp
    assert "Configured speakers (anonymized):" in prompt_no_mcp
    assert "speaker_1: adapter=hci0, connected=True, streaming=True, codec=sbc" in prompt_no_mcp
    assert "speaker_2: adapter=hci1, connected=False, streaming=False" in prompt_no_mcp
    assert "br-connection-page-timeout" in prompt_no_mcp
    assert prompt_no_mcp.count("br-connection-page-timeout") == 1
    assert "ENEBY20" not in prompt_no_mcp
    assert "Timebox-Evo-audio" not in prompt_no_mcp
    assert "B1:21:81:CC:7E:77" not in prompt_no_mcp
    assert "call read-only tools first" not in prompt_no_mcp

    prompt_with_mcp, _, _ = build_ai_troubleshoot_prompt(
        description="Check adapter state",
        diagnostics=_sample_diagnostics(),
        recovery_snapshot=recovery,
        config=cfg,
        log_lines=log_lines,
        live_devices=devices,
        device_id=None,
        hardware_summary=hardware_summary,
        allow_mcp_tools=True,
    )
    assert "Sendspin Bluetooth Bridge MCP tools" in prompt_with_mcp


def test_troubleshooter_specs_match_config_models_and_volume_bridge_scope():
    from sendspin_bridge.config.model import BridgeConfig
    from sendspin_bridge.config.players import Player
    from sendspin_bridge.services.diagnostics.troubleshooter import (
        BRIDGE_TROUBLESHOOT_SETTINGS,
        DEVICE_TROUBLESHOOT_SETTINGS,
    )

    bridge_fields = set(BridgeConfig.model_fields)
    player_fields = set(Player.model_fields)
    assert [s.key for s in BRIDGE_TROUBLESHOOT_SETTINGS if s.key not in bridge_fields] == []
    assert [s.key for s in DEVICE_TROUBLESHOOT_SETTINGS if s.key not in player_fields] == []

    symptoms = evaluate_troubleshoot_symptoms(
        diagnostics=_sample_diagnostics(),
        recovery_snapshot={"issues": []},
        config=_sample_config(),
        latency_recommendations={},
        live_devices=[_sample_live_device()],
        device_id=None,
    )
    volume_symptom = next(s for s in symptoms if s["id"] == "volume")
    assert all(f["code"] != "volume_via_ma_state" for f in volume_symptom["findings"])
    disconnects_symptom = next(s for s in symptoms if s["id"] == "disconnects")
    assert all(c["key"] != "IDLE_DISCONNECT_MINUTES" for c in disconnects_symptom["suggested_changes"])
