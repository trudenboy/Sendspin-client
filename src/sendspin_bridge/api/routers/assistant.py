"""Contextual AI assistant REST + SSE endpoints."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from sendspin_bridge.api.auth import auth_settings, require_principal
from sendspin_bridge.api.errors import PROBLEM_RESPONSES
from sendspin_bridge.application import assistant as assistant_uc
from sendspin_bridge.application.errors import UseCaseError

router = APIRouter(dependencies=[Depends(require_principal)], responses=PROBLEM_RESPONSES)


class EntityRefIn(BaseModel):
    kind: str = Field(min_length=1, max_length=40)
    id: str = Field(default="", max_length=256)
    label: str = Field(default="", max_length=200)


class AssistantContextIn(BaseModel):
    entities: list[EntityRefIn] = Field(default_factory=list, max_length=4)
    question: str = Field(default="", max_length=2000)
    mode: Literal["inspect", "chat"] = "inspect"
    language: str | None = Field(default=None, max_length=32)


class AssistantStreamIn(BaseModel):
    entities: list[EntityRefIn] = Field(default_factory=list, max_length=4)
    question: str = Field(default="", max_length=2000)
    session_id: str | None = Field(default=None, max_length=128)
    mode: Literal["inspect", "chat"] = "chat"
    agent_id: str | None = Field(default=None, max_length=200)
    language: str | None = Field(default=None, max_length=32)


class AiProviderTestIn(BaseModel):
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    model: str | None = Field(default=None, max_length=200)


def _sse_frame(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/assistant/status", response_model=dict[str, Any], tags=["assistant"], summary="AI assistant availability")
async def assistant_status() -> dict[str, Any]:
    return await asyncio.to_thread(assistant_uc.assistant_status)


@router.post("/assistant/context", response_model=dict[str, Any], tags=["assistant"], summary="Resolve entity contexts")
async def assistant_context(body: AssistantContextIn, request: Request) -> dict[str, Any]:
    auth_enabled = auth_settings(request).enabled
    entities = [e.model_dump() for e in body.entities]
    return await asyncio.to_thread(
        assistant_uc.resolve_entity_contexts,
        entities,
        question=body.question,
        mode=body.mode,
        language=body.language,
        auth_enabled=auth_enabled,
    )


@router.post(
    "/assistant/test", response_model=dict[str, Any], tags=["assistant"], summary="Test OpenAI-compatible endpoint"
)
async def assistant_test(body: AiProviderTestIn | None = None) -> dict[str, Any]:
    return await assistant_uc.test_ai_provider(
        base_url=body.base_url if body else None,
        api_key=body.api_key if body else None,
        model=body.model if body else None,
    )


@router.post("/assistant/messages/stream", tags=["assistant"], summary="Stream contextual AI assistant reply")
async def assistant_stream_message(body: AssistantStreamIn, request: Request) -> StreamingResponse:
    auth_enabled = auth_settings(request).enabled
    entities = [e.model_dump() for e in body.entities]
    prepared = await asyncio.to_thread(
        assistant_uc.prepare_message_turn,
        entities=entities,
        question=body.question,
        session_id=body.session_id,
        mode=body.mode,
        agent_id=body.agent_id,
        language=body.language,
        auth_enabled=auth_enabled,
    )

    async def _stream():
        yield _sse_frame(
            "context",
            {
                "session_id": prepared.session_id,
                "agent_id": prepared.agent_id,
                "entities": prepared.entities,
                "markdown": prepared.markdown,
                "prompt": prepared.export_prompt,
            },
        )
        try:
            if prepared.provider == "openai_compatible":
                async for item in assistant_uc.stream_openai_turn(prepared):
                    yield _sse_frame(item["event"], item["data"])
            else:
                task = asyncio.create_task(
                    asyncio.to_thread(assistant_uc.execute_message_turn, prepared, language=body.language)
                )
                try:
                    while not task.done():
                        done, _ = await asyncio.wait({task}, timeout=10.0)
                        if not done:
                            yield ": keepalive\n\n"
                    result = await task
                except asyncio.CancelledError:
                    task.cancel()
                    raise
                yield _sse_frame("message", result)
        except UseCaseError as exc:
            yield _sse_frame("error", {"code": exc.code, "detail": exc.detail})
        except asyncio.CancelledError:
            raise
        except Exception:
            yield _sse_frame("error", {"code": "assistant_failed", "detail": "Assistant request failed"})
        yield _sse_frame("done", {})

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.delete(
    "/assistant/sessions/{session_id}",
    response_model=dict[str, Any],
    tags=["assistant"],
    summary="Clear in-memory assistant session",
)
def assistant_delete_session(session_id: str) -> dict[str, Any]:
    return {"deleted": assistant_uc.delete_session(session_id)}
