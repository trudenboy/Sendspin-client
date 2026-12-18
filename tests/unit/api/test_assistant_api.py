"""API tests for contextual AI assistant endpoints and SSE streaming."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from sendspin_bridge.application.assistant import reset_assistant_sessions
from sendspin_bridge.services.ha.ha_ai_task import HaAiReply, HaAiTaskDiscovery, HaAiTaskEntity, HaAiTaskError


@pytest.fixture(autouse=True)
def _clean_sessions():
    reset_assistant_sessions()
    yield
    reset_assistant_sessions()


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    frames: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            frames.append((event_name, json.loads("\n".join(data_lines))))
    return frames


def test_assistant_disabled_by_default(monkeypatch, tmp_path):
    from sendspin_bridge.api.app import create_app

    cfg_path = tmp_path / "config.json"
    cfg = {"BRIDGE_NAME": "Default Bridge", "AUTH_ENABLED": False, "players": []}
    cfg_path.write_text(json.dumps(cfg))

    import sendspin_bridge.application.config as config_uc
    import sendspin_bridge.config as config_mod

    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_path)
    monkeypatch.setattr(config_uc, "CONFIG_FILE", cfg_path)

    def _should_not_discover():
        raise AssertionError("discover_ha_ai_tasks must not run when AI_ENABLED is False")

    monkeypatch.setattr("sendspin_bridge.application.assistant.discover_ha_ai_tasks", _should_not_discover)

    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        st = client.get("/api/v1/assistant/status")
        assert st.status_code == 200
        body = st.json()
        assert body["enabled"] is False
        assert body["provider"] == "disabled"
        assert body["ha"] == {"ha_available": False, "ha_entities": [], "reason": "ai_disabled"}

        ctx_resp = client.post(
            "/api/v1/assistant/context",
            json={"entities": [{"kind": "bridge", "id": "self"}], "mode": "inspect"},
        )
        assert ctx_resp.status_code == 503
        assert ctx_resp.json()["code"] == "ai_disabled"

        stream_resp = client.post(
            "/api/v1/assistant/messages/stream",
            json={"entities": [{"kind": "bridge", "id": "self"}], "question": "Status?", "mode": "chat"},
        )
        assert stream_resp.status_code == 503
        assert stream_resp.json()["code"] == "ai_disabled"


def test_assistant_status_context_stream_multiturn_and_delete(monkeypatch, tmp_path):
    from sendspin_bridge.api.app import create_app

    cfg_path = tmp_path / "config.json"
    cfg = {
        "BRIDGE_NAME": "Test Bridge",
        "AI_ENABLED": True,
        "MCP_ENABLED": True,
        "AUTH_ENABLED": False,
        "PULSE_LATENCY_MSEC": 600,
        "players": [],
    }
    cfg_path.write_text(json.dumps(cfg))

    import sendspin_bridge.application.config as config_uc
    import sendspin_bridge.config as config_mod

    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_path)
    monkeypatch.setattr(config_uc, "CONFIG_FILE", cfg_path)
    monkeypatch.setattr(
        "sendspin_bridge.application.assistant.discover_ha_ai_tasks",
        lambda: HaAiTaskDiscovery(
            available=True,
            entities=(
                HaAiTaskEntity("conversation.deepseek", "DeepSeek"),
                HaAiTaskEntity("ai_task.openai", "OpenAI Task"),
            ),
            reason="ok",
        ),
    )

    recorded_calls: list[dict] = []

    def _fake_reply(prompt: str, *, entity_id=None, conversation_id=None, language=None, timeout=150.0):
        recorded_calls.append(
            {"prompt": prompt, "entity_id": entity_id, "conversation_id": conversation_id, "language": language}
        )
        idx = len(recorded_calls)
        return HaAiReply(text=f"Reply {idx}", conversation_id="ha-conv-42")

    monkeypatch.setattr("sendspin_bridge.application.assistant.query_ha_ai_reply", _fake_reply)

    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        st = client.get("/api/v1/assistant/status")
        assert st.status_code == 200
        assert st.json()["provider"] == "ha"
        assert st.json()["mcp_enabled"] is True

        ctx_resp = client.post(
            "/api/v1/assistant/context",
            json={"entities": [{"kind": "setting", "id": "PULSE_LATENCY_MSEC"}], "mode": "inspect", "language": "ru"},
        )
        assert ctx_resp.status_code == 200
        ctx_body = ctx_resp.json()
        assert ctx_body["entities"][0]["kind"] == "setting"
        assert "<entity_context>" in ctx_body["prompt"]

        # Turn 1 (SSE stream)
        s1 = client.post(
            "/api/v1/assistant/messages/stream",
            json={
                "entities": [{"kind": "bridge", "id": "self"}],
                "question": "",
                "mode": "inspect",
                "agent_id": "conversation.deepseek",
                "language": "ru",
            },
        )
        assert s1.status_code == 200
        events1 = _parse_sse(s1.text)
        assert [e[0] for e in events1] == ["context", "message", "done"]
        sid = events1[0][1]["session_id"]
        assert events1[1][1]["text"] == "Reply 1"
        assert events1[1][1]["conversation_id"] == "ha-conv-42"
        assert "<entity_context>" in recorded_calls[0]["prompt"]
        assert recorded_calls[0]["conversation_id"] is None

        # Turn 2 reuses ha_conversation_id for follow-up question
        s2 = client.post(
            "/api/v1/assistant/messages/stream",
            json={
                "entities": [{"kind": "bridge", "id": "self"}],
                "question": "Why is latency 600?",
                "session_id": sid,
                "mode": "chat",
                "agent_id": "conversation.deepseek",
                "language": "ru",
            },
        )
        assert s2.status_code == 200
        events2 = _parse_sse(s2.text)
        assert events2[1][1]["text"] == "Reply 2"
        assert recorded_calls[1]["conversation_id"] == "ha-conv-42"

        # Delete session
        d_resp = client.delete(f"/api/v1/assistant/sessions/{sid}")
        assert d_resp.status_code == 200
        assert d_resp.json() == {"deleted": True}


def test_assistant_stream_handles_ha_error_and_unavailable(monkeypatch, tmp_path):
    import sendspin_bridge.application.config as config_uc
    import sendspin_bridge.config as config_mod
    from sendspin_bridge.api.app import create_app

    cfg_path = tmp_path / "config.json"
    cfg = {"AI_ENABLED": True, "AUTH_ENABLED": False, "players": []}
    cfg_path.write_text(json.dumps(cfg))
    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_path)
    monkeypatch.setattr(config_uc, "CONFIG_FILE", cfg_path)

    monkeypatch.setattr(
        "sendspin_bridge.application.assistant.discover_ha_ai_tasks",
        lambda: HaAiTaskDiscovery(available=False, entities=(), reason="no_ai_task_entities"),
    )
    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        st = client.get("/api/v1/assistant/status")
        assert st.status_code == 200
        assert st.json()["provider"] == "prompt_only"

        fail = client.post(
            "/api/v1/assistant/messages/stream",
            json={"entities": [{"kind": "bridge", "id": "self"}], "question": "Status?", "mode": "chat"},
        )
        assert fail.status_code == 503
        assert fail.json()["code"] == "ha_no_ai_task_entities"

        # When HA AI fails mid-stream, SSE emits structured error event + done
        monkeypatch.setattr(
            "sendspin_bridge.application.assistant.discover_ha_ai_tasks",
            lambda: HaAiTaskDiscovery(
                available=True,
                entities=(HaAiTaskEntity("ai_task.openai", "OpenAI Task"),),
                reason="ok",
            ),
        )

        def _boom(*_args, **_kwargs):
            raise HaAiTaskError("ha_ai_rate_limited", "Rate limited", status=429)

        monkeypatch.setattr("sendspin_bridge.application.assistant.query_ha_ai_reply", _boom)
        resp = client.post(
            "/api/v1/assistant/messages/stream",
            json={"entities": [{"kind": "bridge", "id": "self"}], "question": "Status?", "mode": "chat"},
        )
        assert resp.status_code == 200
        events = _parse_sse(resp.text)
        assert [e[0] for e in events] == ["context", "error", "done"]
        assert events[1][1]["code"] == "ha_ai_rate_limited"


def test_assistant_openai_compatible_stream_test_and_secret_preservation(monkeypatch, tmp_path):
    import sendspin_bridge.application.config as config_uc
    import sendspin_bridge.config as config_mod
    from sendspin_bridge.api.app import create_app

    cfg_path = tmp_path / "config.json"
    cfg = {
        "BRIDGE_NAME": "Standalone Bridge",
        "AI_ENABLED": True,
        "AUTH_ENABLED": False,
        "AI_PROVIDER": "openai_compatible",
        "AI_BASE_URL": "http://127.0.0.1:11434/v1",
        "AI_MODEL": "qwen2.5",
        "AI_API_KEY": "sk-secret-value-1234",
        "players": [],
    }
    cfg_path.write_text(json.dumps(cfg))
    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_path)
    monkeypatch.setattr(config_uc, "CONFIG_FILE", cfg_path)
    monkeypatch.setattr(config_uc, "_sync_ha_options", lambda *_: None)

    async def _fake_probe(oai_cfg):
        assert oai_cfg.base_url == "http://127.0.0.1:11434/v1"
        assert oai_cfg.api_key == "sk-secret-value-1234"
        assert oai_cfg.model == "qwen2.5"
        return {"ok": True, "models": ["qwen2.5"], "configured_model_found": True}

    async def _fake_stream(*, cfg, messages, tools, execute_tool, max_tool_rounds=4):
        assert cfg.api_key == "sk-secret-value-1234"
        assert len(tools) == 9
        yield {"type": "tool_call", "name": "bridge_status", "status": "running"}
        res = await execute_tool("bridge_status", {})
        assert "name" in res
        yield {"type": "tool_call", "name": "bridge_status", "status": "ok"}
        yield {"type": "delta", "text": "Hello "}
        yield {"type": "delta", "text": "world."}
        yield {
            "type": "final",
            "text": "Hello world.",
            "tool_calls": [{"name": "bridge_status", "status": "ok"}],
        }

    monkeypatch.setattr("sendspin_bridge.application.assistant.test_openai_compatible", _fake_probe)
    monkeypatch.setattr("sendspin_bridge.application.assistant.stream_openai_compatible_chat", _fake_stream)

    app = create_app(config=cfg, serve_spa=False)
    with TestClient(app) as client:
        st = client.get("/api/v1/assistant/status")
        assert st.status_code == 200
        assert st.json()["provider"] == "openai_compatible"
        assert st.json()["openai_compatible"] == {
            "configured": True,
            "base_url_configured": True,
            "model": "qwen2.5",
        }

        # Config GET redacts AI_API_KEY and PUT with sentinel preserves stored secret
        got_cfg = client.get("/api/v1/config").json()
        assert got_cfg["AI_API_KEY"] == "***REDACTED***"
        save_resp = client.put(
            "/api/v1/config", json={**got_cfg, "AI_API_KEY": "***REDACTED***", "AI_MODEL": "qwen2.5"}
        )
        assert save_resp.status_code == 200
        assert json.loads(cfg_path.read_text())["AI_API_KEY"] == "sk-secret-value-1234"

        # Probe uses stored secret when draft sends redacted sentinel for matching base_url
        probe = client.post(
            "/api/v1/assistant/test",
            json={"base_url": "http://127.0.0.1:11434/v1", "api_key": "***REDACTED***", "model": "qwen2.5"},
        )
        assert probe.status_code == 200
        assert probe.json() == {"ok": True, "models": ["qwen2.5"], "configured_model_found": True}

        # OpenAI-compatible SSE stream
        s = client.post(
            "/api/v1/assistant/messages/stream",
            json={"entities": [{"kind": "bridge", "id": "self"}], "question": "", "mode": "inspect"},
        )
        assert s.status_code == 200
        events = _parse_sse(s.text)
        assert [e[0] for e in events] == ["context", "tool_call", "tool_call", "delta", "delta", "message", "done"]
        assert events[5][1]["text"] == "Hello world."
        assert events[5][1]["tool_calls"] == [{"name": "bridge_status", "status": "ok"}]
