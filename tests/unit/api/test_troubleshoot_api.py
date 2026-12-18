"""API tests for the guided troubleshooter endpoints."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from tests.support.config_v6 import v6_config


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    import sendspin_bridge.application.config as config_uc
    import sendspin_bridge.config as config

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(config_uc, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(config_uc, "_sync_ha_options", lambda *_: None)
    initial = v6_config(
        players=[
            {
                "id": "spk-1",
                "name": "Bedroom JBL",
                "backend": {"type": "bluetooth_a2dp", "mac": "11:22:33:44:55:66"},
                "prefer_sbc": False,
            }
        ],
        PREFER_SBC_CODEC=False,
        PULSE_LATENCY_MSEC=250,
    )
    (tmp_path / "config.json").write_text(json.dumps(initial))


@pytest.fixture()
def client():
    from tests.support.api_client import make_client

    return make_client()


def test_troubleshoot_context_bridge_and_unknown_device(client):
    resp = client.get("/api/v1/diagnostics/troubleshoot")
    assert resp.status_code == 200
    body = resp.json()
    assert body["target"]["kind"] == "bridge"
    symptom_ids = [s["id"] for s in body["symptoms"]]
    assert symptom_ids == ["dropouts", "out_of_sync", "silent", "disconnects", "not_found", "volume"]
    assert body["ai"]["ha_available"] is False
    assert body["ai"]["reason"] == "ai_disabled"

    resp_dev = client.get("/api/v1/diagnostics/troubleshoot?device_id=spk-1")
    assert resp_dev.status_code == 200
    assert resp_dev.json()["target"] == {"kind": "device", "device_id": "spk-1", "name": "Bedroom JBL"}

    resp_missing = client.get("/api/v1/diagnostics/troubleshoot?device_id=does-not-exist")
    assert resp_missing.status_code == 404


def test_troubleshoot_prompt_redacts_secrets_and_names(client):
    with patch(
        "sendspin_bridge.application.diagnostics._collect_recent_logs",
        return_value=["2026-12-17 - ERROR - Bedroom JBL failed at 192.168.1.99"],
    ):
        resp = client.post(
            "/api/v1/diagnostics/troubleshoot/prompt",
            json={"description": "Audio drops on Bedroom JBL", "device_id": "spk-1"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert "Bedroom JBL" not in data["prompt"]
    assert "192.168.1.99" not in data["prompt"]
    assert "<speaker>" in data["prompt"]
    assert data["redacted_count"] >= 2


def test_troubleshoot_apply_validates_and_persists_bridge_and_device_settings(client):
    # Invalid key rejected
    bad = client.post(
        "/api/v1/diagnostics/troubleshoot/apply",
        json={"device_id": "spk-1", "changes": [{"scope": "bridge", "key": "MA_API_TOKEN", "value": "x"}]},
    )
    assert bad.status_code == 400

    # Valid apply updates both device and bridge without losing players
    ok = client.post(
        "/api/v1/diagnostics/troubleshoot/apply",
        json={
            "device_id": "spk-1",
            "changes": [
                {"scope": "device", "key": "prefer_sbc", "value": True},
                {"scope": "bridge", "key": "PULSE_LATENCY_MSEC", "value": 600},
            ],
        },
    )
    assert ok.status_code == 200
    res = ok.json()
    assert res["restart_needed"] is True
    assert {"scope": "device", "key": "prefer_sbc", "value": True} in res["applied"]
    assert {"scope": "bridge", "key": "PULSE_LATENCY_MSEC", "value": 600} in res["applied"]

    cfg = client.get("/api/v1/config").json()
    assert cfg["PULSE_LATENCY_MSEC"] == 600
    assert cfg["players"][0]["prefer_sbc"] is True


def _poll_job_until_done(client, job_id: str) -> dict:
    import time

    for _ in range(50):
        resp = client.get(f"/api/v1/jobs/{job_id}")
        assert resp.status_code == 200
        job = resp.json()
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError(f"Job {job_id} did not finish in time")


def test_troubleshoot_ai_job_lifecycle_and_validation(client, monkeypatch, tmp_path):
    from sendspin_bridge.application.jobs import jobs
    from sendspin_bridge.services.ha import ha_ai_task
    from sendspin_bridge.services.ha.ha_ai_task import HaAiTaskDiscovery, HaAiTaskEntity, HaAiTaskError

    jobs.clear()

    # 0. AI_ENABLED is False by default -> 503 ai_disabled without calling HA
    resp_disabled = client.post(
        "/api/v1/diagnostics/troubleshoot/ai",
        json={"description": "My speaker stutters", "device_id": "spk-1"},
    )
    assert resp_disabled.status_code == 503
    assert resp_disabled.json()["code"] == "ai_disabled"

    # Enable experimental AI for the remaining HA AI Task lifecycle checks
    cfg_file = tmp_path / "config.json"
    updated_cfg = json.loads(cfg_file.read_text())
    updated_cfg["AI_ENABLED"] = True
    cfg_file.write_text(json.dumps(updated_cfg))

    # 1. Unavailable HA AI returns 503
    monkeypatch.setattr(
        "sendspin_bridge.application.troubleshoot.discover_ha_ai_tasks",
        lambda: HaAiTaskDiscovery(available=False, entities=(), reason="not_ha_runtime"),
    )
    resp_unavail = client.post(
        "/api/v1/diagnostics/troubleshoot/ai",
        json={"description": "My speaker stutters", "device_id": "spk-1"},
    )
    assert resp_unavail.status_code == 503

    # 2. Available HA AI updates GET /diagnostics/troubleshoot and rejects unknown entity_id
    discovery = HaAiTaskDiscovery(
        available=True,
        entities=(HaAiTaskEntity(entity_id="ai_task.ollama", name="Local Ollama"),),
        reason="ok",
    )
    monkeypatch.setattr("sendspin_bridge.application.troubleshoot.discover_ha_ai_tasks", lambda: discovery)

    ctx_resp = client.get("/api/v1/diagnostics/troubleshoot?device_id=spk-1")
    assert ctx_resp.status_code == 200
    assert ctx_resp.json()["ai"] == {
        "ha_available": True,
        "ha_entities": [{"entity_id": "ai_task.ollama", "name": "Local Ollama"}],
        "reason": "ok",
    }

    bad_ent = client.post(
        "/api/v1/diagnostics/troubleshoot/ai",
        json={"description": "My speaker stutters", "device_id": "spk-1", "entity_id": "ai_task.bogus"},
    )
    assert bad_ent.status_code == 400

    # 3. Happy path returns 202 Job and completes with validated suggestions + English analysis
    monkeypatch.setattr(
        "sendspin_bridge.application.troubleshoot.query_ha_ai_task",
        lambda _prompt, entity_id=None: json.dumps(
            {
                "answer": "Switch the speaker to SBC to reduce Bluetooth packet loss.",
                "settings": [
                    {"scope": "device", "key": "prefer_sbc", "value": True},
                    {"scope": "bridge", "key": "MA_API_TOKEN", "value": "should-be-filtered"},
                ],
                "analysis": "AAC frames drop under weak RSSI.",
            }
        ),
    )
    start_resp = client.post(
        "/api/v1/diagnostics/troubleshoot/ai",
        json={"description": "Sound breaks up across the room", "device_id": "spk-1"},
    )
    assert start_resp.status_code == 202
    finished = _poll_job_until_done(client, start_resp.json()["id"])
    assert finished["status"] == "succeeded"
    result = finished["result"]
    assert result["entity_id"] == "ai_task.ollama"
    assert len(result["suggestions"]) == 1
    assert result["suggestions"][0]["key"] == "prefer_sbc"
    assert result["skipped_suggestions_count"] == 1
    assert "AAC frames drop under weak RSSI." in result["analysis"]

    # 4. HA AI error transitions Job to failed cleanly
    jobs.clear()

    def _boom(*_a, **_k):
        raise HaAiTaskError("ha_ai_failed", "Ollama timed out", status=502)

    monkeypatch.setattr("sendspin_bridge.application.troubleshoot.query_ha_ai_task", _boom)
    fail_resp = client.post(
        "/api/v1/diagnostics/troubleshoot/ai",
        json={"description": "Sound drops again", "device_id": "spk-1"},
    )
    assert fail_resp.status_code == 202
    failed_job = _poll_job_until_done(client, fail_resp.json()["id"])
    assert failed_job["status"] == "failed"
    assert failed_job["error"]["code"] == "ha_ai_failed"
    assert ha_ai_task is not None
