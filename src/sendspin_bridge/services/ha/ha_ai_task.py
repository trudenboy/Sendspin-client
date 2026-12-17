"""Home Assistant AI Task (``ai_task.generate_data``) discovery and query client."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request as _ur
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final
from urllib.error import HTTPError, URLError

if TYPE_CHECKING:
    import ssl

from sendspin_bridge.services.ha.ha_core_url import resolve_ha_core_url, ssl_context_for_ha_url

logger = logging.getLogger(__name__)

_AI_TASK_GENERATE_DATA_FEATURE: Final[int] = 1
_DISCOVERY_SUCCESS_TTL_SECONDS: Final[float] = 300.0
_DISCOVERY_FAILURE_TTL_SECONDS: Final[float] = 30.0
_DISCOVERY_TIMEOUT_SECONDS: Final[float] = 5.0
_DEFAULT_QUERY_TIMEOUT_SECONDS: Final[float] = 150.0
_TASK_NAME: Final[str] = "sendspin_bt_bridge_troubleshoot"
_EXCLUDED_CONVERSATION_ENTITIES: Final[frozenset[str]] = frozenset({"conversation.home_assistant"})

_cache_lock = threading.Lock()
_cached_target_key: str = ""
_cached_discovery: HaAiTaskDiscovery | None = None
_cache_expires_at: float = 0.0


@dataclass(frozen=True)
class HaAiTaskEntity:
    """An available Home Assistant ``ai_task.*`` entity capable of ``generate_data``."""

    entity_id: str
    name: str

    def to_dict(self) -> dict[str, str]:
        return {"entity_id": self.entity_id, "name": self.name}


@dataclass(frozen=True)
class HaAiReply:
    """Reply text paired with an optional HA Assist ``conversation_id``."""

    text: str
    conversation_id: str | None = None


@dataclass(frozen=True)
class HaAiTaskDiscovery:
    """Result of probing Home Assistant Core for available ``ai_task`` entities."""

    available: bool
    entities: tuple[HaAiTaskEntity, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ha_available": self.available,
            "ha_entities": [e.to_dict() for e in self.entities],
            "reason": self.reason,
        }


class HaAiTaskError(RuntimeError):
    """Structured failure raised when calling Home Assistant ``ai_task.generate_data``."""

    def __init__(self, code: str, detail: str, *, status: int = 502) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status


def reset_ha_ai_task_cache() -> None:
    """Clear the cached Home Assistant AI Task discovery result (intended for tests)."""
    global _cached_target_key, _cached_discovery, _cache_expires_at
    with _cache_lock:
        _cached_target_key = ""
        _cached_discovery = None
        _cache_expires_at = 0.0


def _resolve_ha_rest_target() -> tuple[str, str, ssl.SSLContext | None] | None:
    """Return ``(api_base_url, bearer_token, ssl_context)`` or ``None`` outside HA."""
    if os.environ.get("DEMO_MODE", "").strip().lower() == "true":
        return None
    supervisor_token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
    if supervisor_token:
        return "http://supervisor/core/api", supervisor_token, None

    ha_url = os.environ.get("HA_CORE_URL", "").strip()
    ha_token = os.environ.get("HA_ACCESS_TOKEN", "").strip()
    if ha_url and ha_token:
        base = resolve_ha_core_url().rstrip("/") + "/api"
        return base, ha_token, ssl_context_for_ha_url(base)
    return None


def _open_json_request(
    url: str,
    *,
    token: str,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 5.0,
    ssl_ctx: ssl.SSLContext | None = None,
) -> Any:
    headers: dict[str, str] = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    data_bytes: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(body).encode("utf-8")

    req = _ur.Request(url, data=data_bytes, headers=headers, method=method)
    kwargs: dict[str, Any] = {"timeout": timeout}
    if ssl_ctx is not None:
        kwargs["context"] = ssl_ctx
    with _ur.urlopen(req, **kwargs) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw) if raw.strip() else {}


def _parse_ai_task_entities(states: Any) -> tuple[HaAiTaskEntity, ...]:
    if not isinstance(states, list):
        return ()
    ai_task_entities: list[HaAiTaskEntity] = []
    conversation_entities: list[HaAiTaskEntity] = []
    for item in states:
        if not isinstance(item, dict):
            continue
        entity_id = str(item.get("entity_id") or "").strip()
        is_ai_task = entity_id.startswith("ai_task.")
        is_conversation = entity_id.startswith("conversation.") and entity_id not in _EXCLUDED_CONVERSATION_ENTITIES
        if not (is_ai_task or is_conversation):
            continue
        state_val = str(item.get("state") or "").strip().lower()
        # HA ai_task.*/conversation.* entities normally report "unknown" before their first run
        # (their state is the timestamp of the last execution); only "unavailable" means offline.
        if state_val == "unavailable":
            continue
        raw_attrs = item.get("attributes")
        attrs: dict[str, Any] = raw_attrs if isinstance(raw_attrs, dict) else {}
        if is_ai_task:
            try:
                features = int(attrs.get("supported_features") or 0)
            except (TypeError, ValueError):
                features = 0
            if not (features & _AI_TASK_GENERATE_DATA_FEATURE):
                continue
        friendly_name = str(attrs.get("friendly_name") or entity_id).strip() or entity_id
        target_list = ai_task_entities if is_ai_task else conversation_entities
        target_list.append(HaAiTaskEntity(entity_id=entity_id, name=friendly_name))
    ai_task_entities.sort(key=lambda e: (e.name.casefold(), e.entity_id))
    conversation_entities.sort(key=lambda e: (e.name.casefold(), e.entity_id))
    return tuple(ai_task_entities + conversation_entities)


def discover_ha_ai_tasks(*, force_refresh: bool = False) -> HaAiTaskDiscovery:
    """Discover available Home Assistant ``ai_task.*`` entities with TTL caching."""
    global _cached_target_key, _cached_discovery, _cache_expires_at

    target = _resolve_ha_rest_target()
    if target is None:
        return HaAiTaskDiscovery(available=False, entities=(), reason="not_ha_runtime")

    base_url, token, ssl_ctx = target
    target_key = f"{base_url}:{hash(token)}"
    now = time.monotonic()
    with _cache_lock:
        if (
            not force_refresh
            and _cached_discovery is not None
            and _cached_target_key == target_key
            and now < _cache_expires_at
        ):
            return _cached_discovery

    ok = False
    try:
        states = _open_json_request(
            f"{base_url}/states",
            token=token,
            method="GET",
            timeout=_DISCOVERY_TIMEOUT_SECONDS,
            ssl_ctx=ssl_ctx,
        )
        entities = _parse_ai_task_entities(states)
        if entities:
            discovery = HaAiTaskDiscovery(available=True, entities=entities, reason="ok")
            ok = True
        else:
            discovery = HaAiTaskDiscovery(available=False, entities=(), reason="no_ai_task_entities")
            ok = True
    except HTTPError as exc:
        if exc.code in (401, 403):
            logger.debug("Home Assistant AI Task discovery rejected (%s)", exc.code)
            discovery = HaAiTaskDiscovery(available=False, entities=(), reason="ha_auth_error")
        else:
            logger.debug("Home Assistant AI Task discovery HTTP %s", exc.code)
            discovery = HaAiTaskDiscovery(available=False, entities=(), reason="ha_unreachable")
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        logger.debug("Home Assistant AI Task discovery failed: %s", type(exc).__name__)
        discovery = HaAiTaskDiscovery(available=False, entities=(), reason="ha_unreachable")

    ttl = _DISCOVERY_SUCCESS_TTL_SECONDS if ok else _DISCOVERY_FAILURE_TTL_SECONDS
    with _cache_lock:
        _cached_target_key = target_key
        _cached_discovery = discovery
        _cache_expires_at = time.monotonic() + ttl
    return discovery


def _extract_http_error_message(exc: HTTPError) -> str:
    """Extract a short, safe error summary from a Home Assistant HTTP error body."""
    try:
        raw = exc.read(2048)
    except Exception:
        return ""
    text = raw.decode("utf-8", errors="replace").strip() if isinstance(raw, (bytes, bytearray)) else str(raw).strip()
    if not text or text.startswith("<"):
        return ""
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        for key in ("message", "error", "detail"):
            val = parsed.get(key)
            if isinstance(val, str) and val.strip():
                text = val.strip()
                break
        else:
            return ""
    collapsed = " ".join(text.split())
    return collapsed[:237] + "..." if len(collapsed) > 240 else collapsed


def _extract_conversation_reply(payload: dict[str, Any]) -> str:
    raw_service_response = payload.get("service_response")
    service_response: dict[str, Any] = raw_service_response if isinstance(raw_service_response, dict) else {}
    raw_response = service_response.get("response") if "response" in service_response else payload.get("response")
    response_obj: dict[str, Any] = raw_response if isinstance(raw_response, dict) else {}
    raw_speech = response_obj.get("speech")
    speech_obj: dict[str, Any] = raw_speech if isinstance(raw_speech, dict) else {}
    raw_plain = speech_obj.get("plain")
    plain_obj: dict[str, Any] = raw_plain if isinstance(raw_plain, dict) else {}
    speech = str(plain_obj.get("speech") or "").strip()
    if response_obj.get("response_type") == "error":
        raise HaAiTaskError(
            "ha_ai_failed",
            f"Home Assistant Assist agent error: {speech or 'unknown error'}",
            status=502,
        )
    if not speech:
        raise HaAiTaskError("ha_ai_failed", "Home Assistant Assist agent returned an empty response", status=502)
    return speech


def query_ha_ai_reply(
    prompt: str,
    *,
    entity_id: str | None = None,
    conversation_id: str | None = None,
    language: str | None = None,
    timeout: float = _DEFAULT_QUERY_TIMEOUT_SECONDS,
) -> HaAiReply:
    """Execute ``ai_task.generate_data`` or ``conversation.process`` and return text + thread id."""
    target = _resolve_ha_rest_target()
    if target is None:
        raise HaAiTaskError("ha_ai_unavailable", "Home Assistant runtime is not configured", status=503)

    base_url, token, ssl_ctx = target
    is_conversation = bool(entity_id and entity_id.startswith("conversation."))
    if is_conversation:
        endpoint = f"{base_url}/services/conversation/process?return_response"
        body: dict[str, Any] = {
            "agent_id": entity_id,
            "text": prompt,
        }
        if conversation_id:
            body["conversation_id"] = conversation_id
        if language:
            body["language"] = language
    else:
        endpoint = f"{base_url}/services/ai_task/generate_data?return_response"
        body = {
            "task_name": _TASK_NAME,
            "instructions": prompt,
        }
        if entity_id:
            body["entity_id"] = entity_id

    try:
        payload = _open_json_request(
            endpoint,
            token=token,
            method="POST",
            body=body,
            timeout=timeout,
            ssl_ctx=ssl_ctx,
        )
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise HaAiTaskError(
                "ha_auth_error",
                f"Home Assistant rejected AI Task authorization (HTTP {exc.code})",
                status=502,
            ) from exc
        if exc.code == 404:
            raise HaAiTaskError(
                "ha_ai_task_unsupported",
                "Home Assistant ai_task.generate_data service is unavailable (requires HA 2025.8+)",
                status=502,
            ) from exc
        if exc.code == 429:
            raise HaAiTaskError(
                "ha_ai_rate_limited",
                "Home Assistant AI Task provider is rate-limited; try again shortly",
                status=429,
            ) from exc
        msg = _extract_http_error_message(exc)
        detail = (
            f"Home Assistant AI Task returned HTTP {exc.code}: {msg}"
            if msg
            else f"Home Assistant AI Task returned HTTP {exc.code}"
        )
        raise HaAiTaskError(
            "ha_ai_failed",
            detail,
            status=502,
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise HaAiTaskError(
            "ha_ai_failed",
            f"Could not reach Home Assistant AI Task ({type(exc).__name__})",
            status=502,
        ) from exc
    except (ValueError, json.JSONDecodeError) as exc:
        raise HaAiTaskError(
            "ha_ai_failed",
            "Home Assistant AI Task returned an unreadable JSON response",
            status=502,
        ) from exc

    if not isinstance(payload, dict):
        raise HaAiTaskError("ha_ai_failed", "Home Assistant AI Task returned an unexpected payload", status=502)

    if is_conversation:
        speech = _extract_conversation_reply(payload)
        raw_sr = payload.get("service_response")
        sr: dict[str, Any] = raw_sr if isinstance(raw_sr, dict) else {}
        returned_cid_raw = sr.get("conversation_id") or payload.get("conversation_id")
        returned_cid = (
            str(returned_cid_raw).strip() if isinstance(returned_cid_raw, str) and returned_cid_raw.strip() else None
        )
        return HaAiReply(text=speech, conversation_id=returned_cid or conversation_id)

    service_response = payload.get("service_response")
    if isinstance(service_response, dict) and "data" in service_response:
        data = service_response.get("data")
    else:
        data = payload.get("data")

    if data is None:
        raise HaAiTaskError("ha_ai_failed", "Home Assistant AI Task returned no data", status=502)
    if isinstance(data, dict):
        text = json.dumps(data, ensure_ascii=False)
    else:
        text = str(data).strip()
    if not text:
        raise HaAiTaskError("ha_ai_failed", "Home Assistant AI Task returned an empty response", status=502)
    return HaAiReply(text=text, conversation_id=None)


def query_ha_ai_task(
    prompt: str,
    *,
    entity_id: str | None = None,
    timeout: float = _DEFAULT_QUERY_TIMEOUT_SECONDS,
) -> str:
    """Execute ``ai_task.generate_data`` or ``conversation.process`` on Home Assistant."""
    return query_ha_ai_reply(prompt, entity_id=entity_id, timeout=timeout).text
