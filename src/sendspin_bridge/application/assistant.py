"""Application use cases for the contextual AI assistant and in-memory sessions."""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from sendspin_bridge.application import config as cfg_uc
from sendspin_bridge.application import diagnostics as diag_uc
from sendspin_bridge.application import source as source_uc
from sendspin_bridge.application import status as status_uc
from sendspin_bridge.application.errors import UseCaseError
from sendspin_bridge.config.model import BridgeConfig, _extra_scope
from sendspin_bridge.services.ai.entity_context import (
    ENTITY_KINDS,
    MAX_CONTEXT_BYTES,
    EntityContextBundle,
    EntityRef,
    build_assistant_prompt,
    build_entity_context,
    extract_secret_values,
    render_context_markdown,
)
from sendspin_bridge.services.ha.ha_ai_task import (
    HaAiTaskError,
    discover_ha_ai_tasks,
    query_ha_ai_reply,
)
from sendspin_bridge.services.hardware.inventory import HardwareUnavailable, read_inventory

_MAX_SESSIONS: Final[int] = 20
_SESSION_TTL_S: Final[float] = 7200.0
_MAX_SESSION_MESSAGES: Final[int] = 24
_MAX_ENTITIES_PER_TURN: Final[int] = 4
_MAX_QUESTION_CHARS: Final[int] = 2000


@dataclass
class _AssistantSession:
    session_id: str
    entity_sig: tuple[tuple[str, str], ...]
    agent_id: str | None = None
    ha_conversation_id: str | None = None
    messages: list[dict[str, str]] = field(default_factory=list)
    updated_at: float = field(default_factory=time.monotonic)


_sessions_lock = threading.Lock()
_sessions: dict[str, _AssistantSession] = {}


def reset_assistant_sessions() -> None:
    """Clear in-memory assistant conversation state (intended for tests)."""
    with _sessions_lock:
        _sessions.clear()


def _prune_sessions_locked(now: float) -> None:
    expired = [sid for sid, sess in _sessions.items() if now - sess.updated_at > _SESSION_TTL_S]
    for sid in expired:
        _sessions.pop(sid, None)
    while len(_sessions) > _MAX_SESSIONS:
        oldest_sid = min(_sessions, key=lambda sid: _sessions[sid].updated_at)
        _sessions.pop(oldest_sid, None)


@lru_cache(maxsize=1)
def _schema_properties() -> dict[str, Any]:
    schema_path = Path(__file__).resolve().parents[1] / "config" / "schema.json"
    raw_props: dict[str, Any] = {}
    if schema_path.exists():
        data = json.loads(schema_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("properties"), dict):
            raw_props = dict(data["properties"])
    merged: dict[str, Any] = {}
    for key, val in raw_props.items():
        entry = dict(val) if isinstance(val, dict) else {}
        field_info = BridgeConfig.model_fields.get(key)
        if field_info is not None and "x-reconfig-scope" not in entry:
            entry["x-reconfig-scope"] = _extra_scope(field_info)
        merged[key] = entry
    return merged


def _safe_inventory() -> Any | None:
    try:
        return read_inventory()
    except (HardwareUnavailable, Exception):
        return None


def _parse_entity_refs(raw_entities: list[dict[str, Any]] | None) -> list[EntityRef]:
    if not raw_entities:
        return [EntityRef(kind="bridge", id="self", label="")]
    if len(raw_entities) > _MAX_ENTITIES_PER_TURN:
        raise UseCaseError(
            400,
            "too_many_entities",
            f"At most {_MAX_ENTITIES_PER_TURN} entities may be attached at once",
        )
    refs: list[EntityRef] = []
    seen: set[tuple[str, str]] = set()
    for item in raw_entities:
        kind = str(item.get("kind") or "").strip()
        entity_id = str(item.get("id") or "").strip()
        label = str(item.get("label") or "").strip()
        if kind not in ENTITY_KINDS:
            raise UseCaseError(400, "invalid_entity_kind", f"Unsupported entity kind: {kind}")
        if not entity_id:
            if kind in ("bridge", "source_mode", "issue"):
                entity_id = "overview" if kind == "issue" else "self"
            else:
                raise UseCaseError(400, "invalid_entity_id", f"Entity id is required for {kind}")
        sig = (kind, entity_id)
        if sig in seen:
            continue
        seen.add(sig)
        refs.append(EntityRef(kind=kind, id=entity_id, label=label))
    return refs or [EntityRef(kind="bridge", id="self", label="")]


def _collect_bundles(
    refs: list[EntityRef],
    *,
    auth_enabled: bool = False,
) -> tuple[list[EntityContextBundle], list[str]]:
    cfg = cfg_uc.get_config()
    bridge_status = status_uc.build_status(auth_enabled=auth_enabled).model_dump()
    diag = diag_uc.diagnostics(auth_enabled=auth_enabled)
    inv = _safe_inventory()
    try:
        src_status = asdict(source_uc.status(cfg, inventory=inv))
    except Exception:
        src_status = None
    is_ha_addon = (bridge_status.get("bridge") or {}).get("runtime") == "ha_addon"
    props = _schema_properties()
    bundles = [
        build_entity_context(
            ref,
            bridge_status=bridge_status,
            config=cfg,
            diagnostics=diag,
            inventory=inv,
            source_status=src_status,
            schema_properties=props,
            is_ha_addon=is_ha_addon,
        )
        for ref in refs
    ]
    return bundles, extract_secret_values(cfg)


def assistant_status() -> dict[str, Any]:
    """Return available AI provider mode, discovered HA agents, MCP state, and supported entity kinds."""
    ha = discover_ha_ai_tasks()
    cfg = cfg_uc.get_config()
    return {
        "provider": "ha" if ha.available else "prompt_only",
        "ha": ha.to_dict(),
        "mcp_enabled": bool(cfg.get("MCP_ENABLED", False)),
        "supported_entity_kinds": list(ENTITY_KINDS),
    }


def resolve_entity_contexts(
    entities: list[dict[str, Any]] | None,
    *,
    question: str = "",
    mode: str = "inspect",
    language: str | None = None,
    auth_enabled: bool = False,
) -> dict[str, Any]:
    """Build sanitized entity contexts and an exportable prompt preview."""
    refs = _parse_entity_refs(entities)
    clean_mode = "inspect" if mode == "inspect" else "chat"
    bundles, secrets = _collect_bundles(refs, auth_enabled=auth_enabled)
    markdown = "\n\n".join(
        render_context_markdown(bundle, secrets=secrets, max_bytes=MAX_CONTEXT_BYTES // max(1, len(bundles)))
        for bundle in bundles
    )
    prompt = build_assistant_prompt(
        question=question or "Summarize current status, capabilities, and any issues.",
        contexts=bundles,
        mode=clean_mode,
        language=language,
        allow_mcp_tools=False,
        secrets=secrets,
    )
    return {
        "entities": [b.to_summary_dict() for b in bundles],
        "markdown": markdown,
        "prompt": prompt,
    }


@dataclass(frozen=True)
class PreparedMessageTurn:
    """Prepared inputs and context payload for a single assistant message turn."""

    session_id: str
    entity_sig: tuple[tuple[str, str], ...]
    agent_id: str
    question: str
    prompt: str
    ha_conversation_id: str | None
    entities: list[dict[str, Any]]
    markdown: str
    export_prompt: str


def prepare_message_turn(
    *,
    entities: list[dict[str, Any]] | None,
    question: str,
    session_id: str | None = None,
    mode: str = "chat",
    agent_id: str | None = None,
    language: str | None = None,
    auth_enabled: bool = False,
) -> PreparedMessageTurn:
    """Resolve live entity contexts, select HA agent, and assemble prompt before calling LLM."""
    clean_q = str(question or "").strip()
    if len(clean_q) > _MAX_QUESTION_CHARS:
        clean_q = clean_q[:_MAX_QUESTION_CHARS]
    clean_mode = "inspect" if mode == "inspect" else "chat"
    if not clean_q:
        if clean_mode == "inspect":
            clean_q = "Summarize current status, capabilities, and any issues."
        else:
            raise UseCaseError(400, "invalid_question", "Question must not be empty")

    refs = _parse_entity_refs(entities)
    bundles, secrets = _collect_bundles(refs, auth_enabled=auth_enabled)
    entity_sig = tuple((r.kind, r.id) for r in refs)
    markdown = "\n\n".join(
        render_context_markdown(bundle, secrets=secrets, max_bytes=MAX_CONTEXT_BYTES // max(1, len(bundles)))
        for bundle in bundles
    )
    export_prompt = build_assistant_prompt(
        question=clean_q,
        contexts=bundles,
        mode=clean_mode,
        language=language,
        allow_mcp_tools=False,
        secrets=secrets,
    )

    discovery = discover_ha_ai_tasks()
    if not discovery.available:
        raise UseCaseError(503, f"ha_{discovery.reason}", f"Home Assistant AI is unavailable ({discovery.reason})")

    wanted_agent = str(agent_id or "").strip()
    if wanted_agent:
        if not any(ent.entity_id == wanted_agent for ent in discovery.entities):
            raise UseCaseError(400, "unknown_ha_ai_entity", f"Unknown Home Assistant AI entity: {wanted_agent}")
        chosen_agent = wanted_agent
    else:
        chosen_agent = discovery.entities[0].entity_id

    now = time.monotonic()
    sid = str(session_id or "").strip() or uuid.uuid4().hex
    reuse_ha_cid: str | None = None
    prior_turns: list[dict[str, str]] = []
    with _sessions_lock:
        _prune_sessions_locked(now)
        sess = _sessions.get(sid)
        if sess is None:
            sess = _AssistantSession(session_id=sid, entity_sig=entity_sig, agent_id=chosen_agent, updated_at=now)
            _sessions[sid] = sess
        else:
            if (
                chosen_agent.startswith("conversation.")
                and sess.agent_id == chosen_agent
                and sess.entity_sig == entity_sig
                and sess.ha_conversation_id
            ):
                reuse_ha_cid = sess.ha_conversation_id
            prior_turns = list(sess.messages)
            sess.agent_id = chosen_agent
            sess.entity_sig = entity_sig
            sess.updated_at = now

    is_conversation = chosen_agent.startswith("conversation.")
    cfg = cfg_uc.get_config()
    mcp_on = bool(cfg.get("MCP_ENABLED", False))
    prompt = build_assistant_prompt(
        question=clean_q,
        contexts=bundles,
        mode=clean_mode,
        language=language,
        allow_mcp_tools=is_conversation and mcp_on,
        prior_turns=prior_turns,
        is_followup_same_thread=bool(reuse_ha_cid),
        secrets=secrets,
    )

    return PreparedMessageTurn(
        session_id=sid,
        entity_sig=entity_sig,
        agent_id=chosen_agent,
        question=clean_q,
        prompt=prompt,
        ha_conversation_id=reuse_ha_cid,
        entities=[b.to_summary_dict() for b in bundles],
        markdown=markdown,
        export_prompt=export_prompt,
    )


def execute_message_turn(prepared: PreparedMessageTurn, *, language: str | None = None) -> dict[str, Any]:
    """Execute the prepared query against Home Assistant and update session memory."""
    try:
        reply = query_ha_ai_reply(
            prepared.prompt,
            entity_id=prepared.agent_id,
            conversation_id=prepared.ha_conversation_id,
            language=language,
        )
    except HaAiTaskError as exc:
        raise UseCaseError(exc.status, exc.code, exc.detail) from exc

    now = time.monotonic()
    with _sessions_lock:
        _prune_sessions_locked(now)
        sess = _sessions.get(prepared.session_id)
        if sess is None:
            sess = _AssistantSession(
                session_id=prepared.session_id,
                entity_sig=prepared.entity_sig,
                agent_id=prepared.agent_id,
            )
            _sessions[prepared.session_id] = sess
        sess.agent_id = prepared.agent_id
        sess.entity_sig = prepared.entity_sig
        sess.ha_conversation_id = reply.conversation_id or sess.ha_conversation_id
        sess.messages.append({"role": "user", "content": prepared.question})
        sess.messages.append({"role": "assistant", "content": reply.text})
        if len(sess.messages) > _MAX_SESSION_MESSAGES:
            sess.messages = sess.messages[-_MAX_SESSION_MESSAGES:]
        sess.updated_at = now

    return {
        "session_id": prepared.session_id,
        "agent_id": prepared.agent_id,
        "conversation_id": reply.conversation_id,
        "text": reply.text,
    }


def delete_session(session_id: str) -> bool:
    """Delete an in-memory assistant conversation session by id."""
    clean = str(session_id or "").strip()
    if not clean:
        return False
    with _sessions_lock:
        return _sessions.pop(clean, None) is not None
