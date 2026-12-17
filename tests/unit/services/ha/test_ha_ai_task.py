"""Unit tests for Home Assistant AI Task (ai_task.generate_data) adapter."""

from __future__ import annotations

import io
import json
from urllib.error import HTTPError, URLError

import pytest

from sendspin_bridge.services.ha import ha_ai_task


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
def _reset_env_and_cache(monkeypatch):
    ha_ai_task.reset_ha_ai_task_cache()
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("HA_CORE_URL", raising=False)
    monkeypatch.delenv("HA_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    yield
    ha_ai_task.reset_ha_ai_task_cache()


def test_discovery_short_circuits_outside_ha_and_in_demo_mode(monkeypatch):
    called = False

    def _fail(*_a, **_k):
        nonlocal called
        called = True
        raise AssertionError("Should not touch network outside HA runtime")

    monkeypatch.setattr(ha_ai_task._ur, "urlopen", _fail)

    res = ha_ai_task.discover_ha_ai_tasks()
    assert res.available is False
    assert res.reason == "not_ha_runtime"
    assert res.entities == ()
    assert called is False

    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-secret")
    monkeypatch.setenv("DEMO_MODE", "true")
    demo_res = ha_ai_task.discover_ha_ai_tasks()
    assert demo_res.available is False
    assert demo_res.reason == "not_ha_runtime"
    assert called is False


def test_discovery_filters_features_unavailable_and_caches(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-secret-token")
    calls: list[str] = []

    states = [
        {
            "entity_id": "sensor.temp",
            "state": "21",
            "attributes": {"supported_features": 1},
        },
        {
            "entity_id": "ai_task.image_only",
            "state": "unknown",
            "attributes": {"friendly_name": "Image Bot", "supported_features": 2},
        },
        {
            "entity_id": "ai_task.offline",
            "state": "unavailable",
            "attributes": {"friendly_name": "Offline LLM", "supported_features": 1},
        },
        {
            "entity_id": "ai_task.openai",
            "state": "unknown",
            "attributes": {"friendly_name": "OpenAI Data", "supported_features": 7},
        },
        {
            "entity_id": "ai_task.ollama",
            "state": "idle",
            "attributes": {"friendly_name": "Alpha Ollama", "supported_features": 1},
        },
        {
            "entity_id": "conversation.home_assistant",
            "state": "unknown",
            "attributes": {"friendly_name": "Home Assistant", "supported_features": 1},
        },
        {
            "entity_id": "conversation.offline",
            "state": "unavailable",
            "attributes": {"friendly_name": "Offline Agent", "supported_features": 1},
        },
        {
            "entity_id": "conversation.deepseek_flash_2",
            "state": "unknown",
            "attributes": {"friendly_name": "deepseek-flash", "supported_features": 1},
        },
    ]

    def _urlopen(req, **_kw):
        calls.append(req.full_url)
        assert req.get_header("Authorization") == "Bearer sv-secret-token"
        return _FakeResponse(states)

    monkeypatch.setattr(ha_ai_task._ur, "urlopen", _urlopen)

    first = ha_ai_task.discover_ha_ai_tasks()
    assert first.available is True
    assert first.reason == "ok"
    assert [e.entity_id for e in first.entities] == [
        "ai_task.ollama",
        "ai_task.openai",
        "conversation.deepseek_flash_2",
    ]
    assert first.entities[0].name == "Alpha Ollama"
    assert len(calls) == 1

    # Second call uses cache
    second = ha_ai_task.discover_ha_ai_tasks()
    assert second == first
    assert len(calls) == 1

    # Reset forces fresh lookup
    ha_ai_task.reset_ha_ai_task_cache()
    ha_ai_task.discover_ha_ai_tasks()
    assert len(calls) == 2


def test_query_ha_ai_task_success_and_errors(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "very-secret-bearer")

    def _ok_urlopen(req, **_kw):
        assert req.full_url == "http://supervisor/core/api/services/ai_task/generate_data?return_response"
        body = json.loads(req.data.decode("utf-8"))
        assert body["entity_id"] == "ai_task.ollama"
        assert body["instructions"] == "why does audio stutter?"
        return _FakeResponse({"changed_states": [], "service_response": {"data": '{"answer":"Use SBC"}'}})

    monkeypatch.setattr(ha_ai_task._ur, "urlopen", _ok_urlopen)
    reply = ha_ai_task.query_ha_ai_task("why does audio stutter?", entity_id="ai_task.ollama")
    assert reply == '{"answer":"Use SBC"}'

    # Empty data -> HaAiTaskError
    monkeypatch.setattr(ha_ai_task._ur, "urlopen", lambda *_a, **_k: _FakeResponse({"service_response": {}}))
    with pytest.raises(ha_ai_task.HaAiTaskError) as err_empty:
        ha_ai_task.query_ha_ai_task("hi")
    assert err_empty.value.code == "ha_ai_failed"

    # HTTP error codes mapped cleanly without leaking token
    for code, expected_err in (
        (401, "ha_auth_error"),
        (404, "ha_ai_task_unsupported"),
        (429, "ha_ai_rate_limited"),
        (500, "ha_ai_failed"),
    ):

        def _http_err(req, *_a, _c=code, **_k):
            raise HTTPError(req.full_url, _c, "err", {}, io.BytesIO(b""))

        monkeypatch.setattr(ha_ai_task._ur, "urlopen", _http_err)
        with pytest.raises(ha_ai_task.HaAiTaskError) as exc_info:
            ha_ai_task.query_ha_ai_task("hi", entity_id="ai_task.ollama")
        assert exc_info.value.code == expected_err
        assert "very-secret-bearer" not in exc_info.value.detail

    # HTTP 500 JSON message (e.g. OpenAI billing error from HA) is surfaced cleanly
    def _openai_err(req, *_a, **_k):
        payload = json.dumps({"message": "Insufficient funds for OpenAI"}).encode("utf-8")
        raise HTTPError(req.full_url, 500, "Internal Server Error", {}, io.BytesIO(payload))

    monkeypatch.setattr(ha_ai_task._ur, "urlopen", _openai_err)
    with pytest.raises(ha_ai_task.HaAiTaskError) as err_500:
        ha_ai_task.query_ha_ai_task("hi", entity_id="ai_task.openai_ai_task")
    assert err_500.value.code == "ha_ai_failed"
    assert err_500.value.detail == "Home Assistant AI Task returned HTTP 500: Insufficient funds for OpenAI"

    # Network error
    monkeypatch.setattr(ha_ai_task._ur, "urlopen", lambda *_a, **_k: (_ for _ in ()).throw(URLError("down")))
    with pytest.raises(ha_ai_task.HaAiTaskError) as net_err:
        ha_ai_task.query_ha_ai_task("hi")
    assert net_err.value.code == "ha_ai_failed"


def test_query_conversation_agent_success_and_error(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "conv-secret-token")

    def _ok_conv(req, **_kw):
        assert req.full_url == "http://supervisor/core/api/services/conversation/process?return_response"
        body = json.loads(req.data.decode("utf-8"))
        assert body == {"agent_id": "conversation.deepseek_flash_2", "text": "why stutter?"}
        return _FakeResponse(
            {
                "service_response": {
                    "response": {
                        "response_type": "action_done",
                        "speech": {"plain": {"speech": '{"answer":"Increase latency"}'}},
                    }
                }
            }
        )

    monkeypatch.setattr(ha_ai_task._ur, "urlopen", _ok_conv)
    reply = ha_ai_task.query_ha_ai_task("why stutter?", entity_id="conversation.deepseek_flash_2")
    assert reply == '{"answer":"Increase latency"}'

    monkeypatch.setattr(
        ha_ai_task._ur,
        "urlopen",
        lambda *_a, **_k: _FakeResponse(
            {
                "service_response": {
                    "response": {
                        "response_type": "error",
                        "speech": {"plain": {"speech": "Model timed out"}},
                    }
                }
            }
        ),
    )
    with pytest.raises(ha_ai_task.HaAiTaskError) as conv_err:
        ha_ai_task.query_ha_ai_task("hi", entity_id="conversation.deepseek_flash_2")
    assert conv_err.value.code == "ha_ai_failed"
    assert "Model timed out" in conv_err.value.detail


def test_query_ha_ai_reply_preserves_conversation_id_and_language(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "sv-secret-token")

    def _conv_with_cid(req, timeout=0, context=None):
        body = json.loads(req.data.decode("utf-8"))
        assert body == {
            "agent_id": "conversation.deepseek",
            "text": "follow up",
            "conversation_id": "cid-1",
            "language": "ru",
        }
        return _FakeResponse(
            {
                "service_response": {
                    "conversation_id": "cid-2",
                    "response": {
                        "response_type": "action_done",
                        "speech": {"plain": {"speech": "Answer"}},
                    },
                }
            }
        )

    monkeypatch.setattr(ha_ai_task._ur, "urlopen", _conv_with_cid)
    reply = ha_ai_task.query_ha_ai_reply(
        "follow up",
        entity_id="conversation.deepseek",
        conversation_id="cid-1",
        language="ru",
    )
    assert reply == ha_ai_task.HaAiReply(text="Answer", conversation_id="cid-2")
