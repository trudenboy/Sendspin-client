"""Unit tests for the OpenAI-compatible streaming HTTP client and /models probe."""

from __future__ import annotations

import json
from typing import Any

import pytest

from sendspin_bridge.services.ai import openai_provider
from sendspin_bridge.services.ai.openai_provider import (
    OpenAICompatConfig,
    OpenAICompatError,
    stream_openai_compatible_chat,
)
from sendspin_bridge.services.ai.openai_provider import (
    test_openai_compatible as probe_openai_compatible,
)


class _FakeContent:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)

    async def readline(self) -> bytes:
        return self._lines.pop(0) if self._lines else b""


class _FakeResponse:
    def __init__(self, *, status: int = 200, text: str = "", lines: list[bytes] | None = None) -> None:
        self.status = status
        self._text = text
        self.content = _FakeContent(lines or [])

    async def text(self) -> str:
        return self._text

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *_args: Any) -> None:
        return None


def _sse_bytes(objs: list[dict[str, Any]]) -> list[bytes]:
    out = [f"data: {json.dumps(o)}\n".encode() for o in objs]
    out.append(b"data: [DONE]\n")
    return out


async def test_test_openai_compatible_models_and_404_fallback(monkeypatch):
    calls: list[tuple[str, str]] = []

    class _Session:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def get(self, url: str, **_kwargs):
            calls.append(("GET", url))
            return _FakeResponse(
                status=200,
                text=json.dumps({"data": [{"id": "llama3.2"}, {"id": "deepseek-chat"}]}),
            )

    monkeypatch.setattr(openai_provider.aiohttp, "ClientSession", _Session)
    res = await probe_openai_compatible(OpenAICompatConfig(base_url="http://localhost:11434/v1/", model="llama3.2"))
    assert calls == [("GET", "http://localhost:11434/v1/models")]
    assert res == {"ok": True, "models": ["llama3.2", "deepseek-chat"], "configured_model_found": True}

    # Invalid URL rejected early
    with pytest.raises(OpenAICompatError) as err:
        await probe_openai_compatible(OpenAICompatConfig(base_url="ftp://bad-host"))
    assert err.value.code == "invalid_ai_url"

    # /models returning 404 falls back to minimal chat/completions
    class _FallbackSession:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def get(self, url: str, **_kwargs):
            return _FakeResponse(status=404, text="not found")

        def post(self, url: str, **kwargs):
            assert url == "http://127.0.0.1:8000/v1/chat/completions"
            assert kwargs["json"]["model"] == "local-llm"
            return _FakeResponse(status=200, text="{}")

    monkeypatch.setattr(openai_provider.aiohttp, "ClientSession", _FallbackSession)
    res2 = await probe_openai_compatible(OpenAICompatConfig(base_url="http://127.0.0.1:8000/v1", model="local-llm"))
    assert res2["ok"] is True
    assert res2["configured_model_found"] is True


async def test_stream_openai_compatible_tool_call_and_unsupported_fallback(monkeypatch):
    posted_bodies: list[dict[str, Any]] = []

    round0_lines = _sse_bytes(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "id": "call_1", "function": {"name": "bridge_sta", "arguments": "{"}}
                            ]
                        }
                    }
                ]
            },
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "tus", "arguments": "}"}}]}}]},
        ]
    )
    round1_lines = _sse_bytes(
        [
            {"choices": [{"delta": {"content": "Bridge is "}}]},
            {"choices": [{"delta": {"content": "healthy."}}]},
        ]
    )
    rounds = [round0_lines, round1_lines]

    class _StreamSession:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def post(self, _url: str, **kwargs):
            posted_bodies.append(kwargs["json"])
            return _FakeResponse(status=200, lines=rounds.pop(0))

    monkeypatch.setattr(openai_provider.aiohttp, "ClientSession", _StreamSession)

    async def _exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        assert name == "bridge_status"
        assert args == {}
        return {"verdict": {"level": "ok"}}

    events = []
    async for ev in stream_openai_compatible_chat(
        cfg=OpenAICompatConfig(base_url="http://localhost:11434/v1", model="qwen2.5"),
        messages=[{"role": "user", "content": "Status?"}],
        tools=[{"type": "function", "function": {"name": "bridge_status", "parameters": {"type": "object"}}}],
        execute_tool=_exec_tool,
    ):
        events.append(ev)

    assert [e["type"] for e in events] == ["tool_call", "tool_call", "delta", "delta", "final"]
    assert events[0] == {"type": "tool_call", "name": "bridge_status", "status": "running"}
    assert events[1] == {"type": "tool_call", "name": "bridge_status", "status": "ok"}
    assert events[-1] == {
        "type": "final",
        "text": "Bridge is healthy.",
        "tool_calls": [{"name": "bridge_status", "status": "ok"}],
    }
    assert "tools" in posted_bodies[0]
    assert posted_bodies[1]["messages"][-1]["role"] == "tool"

    # Retry without tools if server returns HTTP 400 rejecting tool calling
    retry_bodies: list[dict[str, Any]] = []

    class _NoToolsSession:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def post(self, _url: str, **kwargs):
            retry_bodies.append(kwargs["json"])
            if "tools" in kwargs["json"]:
                return _FakeResponse(status=400, text='{"error":{"message":"tool_choice is not supported"}}')
            return _FakeResponse(status=200, lines=_sse_bytes([{"choices": [{"delta": {"content": "Plain OK"}}]}]))

    monkeypatch.setattr(openai_provider.aiohttp, "ClientSession", _NoToolsSession)
    events2 = []
    async for ev in stream_openai_compatible_chat(
        cfg=OpenAICompatConfig(base_url="http://localhost:11434/v1", model="gemma2"),
        messages=[{"role": "user", "content": "Hi"}],
        tools=[{"type": "function", "function": {"name": "bridge_status", "parameters": {"type": "object"}}}],
        execute_tool=_exec_tool,
    ):
        events2.append(ev)

    assert len(retry_bodies) == 2
    assert "tools" in retry_bodies[0]
    assert "tools" not in retry_bodies[1]
    assert events2 == [{"type": "delta", "text": "Plain OK"}, {"type": "final", "text": "Plain OK", "tool_calls": []}]


async def test_test_openai_compatible_detects_model_beyond_first_25(monkeypatch):
    many_models = [{"id": f"model-{i}"} for i in range(30)] + [{"id": "qwen2.5:7b"}]

    class _ManyModelsSession:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def get(self, _url: str, **_kwargs):
            return _FakeResponse(status=200, text=json.dumps({"data": many_models}))

    monkeypatch.setattr(openai_provider.aiohttp, "ClientSession", _ManyModelsSession)
    res_many = await probe_openai_compatible(
        OpenAICompatConfig(base_url="http://localhost:11434/v1", model="qwen2.5:7b")
    )
    assert res_many["ok"] is True
    assert len(res_many["models"]) == 25
    assert res_many["configured_model_found"] is True
