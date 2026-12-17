"""Standard OpenAI-compatible HTTP chat completions client with SSE streaming and tool calling."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlparse

import aiohttp

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

_MAX_TOOL_RESULT_BYTES: Final[int] = 8192


@dataclass(frozen=True)
class OpenAICompatConfig:
    """Connection settings for an external OpenAI-compatible HTTP endpoint."""

    base_url: str
    api_key: str = ""
    model: str = ""
    timeout_s: float = 120.0


class OpenAICompatError(RuntimeError):
    """Structured error raised when an OpenAI-compatible provider call fails."""

    def __init__(self, code: str, detail: str, *, status: int = 502) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status


def _normalize_base_url(raw: str) -> str:
    candidate = str(raw or "").strip().rstrip("/")
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise OpenAICompatError(
            "invalid_ai_url",
            "AI_BASE_URL must be a valid http:// or https:// URL",
            status=400,
        )
    return candidate


def _auth_headers(api_key: str) -> dict[str, str]:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    clean_key = str(api_key or "").strip()
    if clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"
    return headers


def _extract_error_message(raw_text: str) -> str:
    text = str(raw_text or "").strip()
    if not text or text.startswith("<"):
        return ""
    try:
        parsed = json.loads(text)
    except ValueError:
        collapsed = " ".join(text.split())
        return collapsed[:237] + "..." if len(collapsed) > 240 else collapsed
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict):
            msg = err.get("message")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()[:240]
        elif isinstance(err, str) and err.strip():
            return err.strip()[:240]
        for key in ("message", "detail"):
            val = parsed.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()[:240]
    return ""


def _http_error(status: int, body_text: str) -> OpenAICompatError:
    msg = _extract_error_message(body_text)
    if status in (401, 403):
        return OpenAICompatError(
            "ai_auth_error",
            msg or f"AI endpoint rejected authentication (HTTP {status})",
            status=502,
        )
    if status == 429:
        return OpenAICompatError(
            "ai_rate_limited",
            msg or "AI endpoint rate-limited; try again shortly",
            status=429,
        )
    detail = f"AI endpoint returned HTTP {status}: {msg}" if msg else f"AI endpoint returned HTTP {status}"
    return OpenAICompatError("ai_provider_failed", detail, status=502)


async def test_openai_compatible(cfg: OpenAICompatConfig) -> dict[str, Any]:
    """Probe an OpenAI-compatible HTTP endpoint via ``/models`` (or minimal chat completion)."""
    base_url = _normalize_base_url(cfg.base_url)
    headers = _auth_headers(cfg.api_key)
    timeout = aiohttp.ClientTimeout(total=10.0)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{base_url}/models", headers=headers) as resp:
                raw = await resp.text()
                if resp.status == 200:
                    all_models: list[str] = []
                    try:
                        parsed = json.loads(raw)
                        data = parsed.get("data") if isinstance(parsed, dict) else None
                        if isinstance(data, list):
                            all_models = [
                                str(m.get("id") or "").strip()
                                for m in data
                                if isinstance(m, dict) and str(m.get("id") or "").strip()
                            ]
                    except ValueError:
                        all_models = []
                    wanted = str(cfg.model or "").strip()
                    return {
                        "ok": True,
                        "models": all_models[:25],
                        "configured_model_found": bool(wanted and wanted in all_models),
                    }
                if resp.status not in (404, 405):
                    raise _http_error(resp.status, raw)

            # Fallback when /models is not implemented on a minimal proxy
            wanted = str(cfg.model or "").strip()
            if not wanted:
                raise _http_error(404, "Endpoint does not expose /models and AI_MODEL is empty")
            probe_body = {
                "model": wanted,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
                "stream": False,
            }
            async with session.post(f"{base_url}/chat/completions", headers=headers, json=probe_body) as resp2:
                raw2 = await resp2.text()
                if resp2.status != 200:
                    raise _http_error(resp2.status, raw2)
                return {"ok": True, "models": [wanted], "configured_model_found": True}
    except OpenAICompatError:
        raise
    except (TimeoutError, aiohttp.ClientError, OSError) as exc:
        raise OpenAICompatError(
            "ai_unreachable",
            f"Could not reach AI endpoint ({type(exc).__name__})",
            status=502,
        ) from exc


def _looks_like_unsupported_tools(status: int, body_text: str) -> bool:
    if status not in (400, 422):
        return False
    lower = body_text.lower()
    return any(tok in lower for tok in ("tool", "function", "tool_choice"))


def _truncate_json_result(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False)
    raw_bytes = encoded.encode("utf-8")
    if len(raw_bytes) <= _MAX_TOOL_RESULT_BYTES:
        return encoded
    suffix = '..."[truncated]"}'
    budget = max(64, _MAX_TOOL_RESULT_BYTES - len(suffix.encode("utf-8")))
    prefix = raw_bytes[:budget].decode("utf-8", errors="ignore")
    return json.dumps({"truncated_preview": prefix})


async def stream_openai_compatible_chat(
    *,
    cfg: OpenAICompatConfig,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    execute_tool: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]],
    max_tool_rounds: int = 4,
) -> AsyncIterator[dict[str, Any]]:
    """Stream tokens and run up to *max_tool_rounds* read-only tool invocations."""
    base_url = _normalize_base_url(cfg.base_url)
    model = str(cfg.model or "").strip()
    if not model:
        raise OpenAICompatError("invalid_ai_model", "AI_MODEL must be configured", status=400)

    headers = _auth_headers(cfg.api_key)
    conversation = list(messages)
    tools_enabled = bool(tools)
    called_tools: list[dict[str, Any]] = []
    accumulated_text = ""
    timeout = aiohttp.ClientTimeout(total=cfg.timeout_s, sock_connect=10.0)

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for round_idx in range(max_tool_rounds + 1):
                body: dict[str, Any] = {
                    "model": model,
                    "messages": conversation,
                    "stream": True,
                }
                if tools_enabled and tools and round_idx < max_tool_rounds:
                    body["tools"] = tools
                    body["tool_choice"] = "auto"

                round_text = ""
                tool_acc: dict[int, dict[str, str]] = {}

                async with session.post(f"{base_url}/chat/completions", headers=headers, json=body) as resp:
                    if resp.status != 200:
                        err_body = await resp.text()
                        if tools_enabled and round_idx == 0 and _looks_like_unsupported_tools(resp.status, err_body):
                            tools_enabled = False
                            retry_body = {"model": model, "messages": conversation, "stream": True}
                            async with session.post(
                                f"{base_url}/chat/completions", headers=headers, json=retry_body
                            ) as resp2:
                                if resp2.status != 200:
                                    raise _http_error(resp2.status, await resp2.text())
                                round_text, tool_acc, deltas = await _consume_sse_round(resp2)
                                for chunk in deltas:
                                    accumulated_text += chunk
                                    yield {"type": "delta", "text": chunk}
                        else:
                            raise _http_error(resp.status, err_body)
                    else:
                        while True:
                            raw_line = await resp.content.readline()
                            if not raw_line:
                                break
                            line = raw_line.decode("utf-8", errors="replace").strip()
                            if not line or line.startswith(":") or not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                event_obj = json.loads(data_str)
                            except ValueError:
                                continue
                            chunk, parsed_tools = _extract_stream_chunk(event_obj, tool_acc)
                            if chunk:
                                round_text += chunk
                                accumulated_text += chunk
                                yield {"type": "delta", "text": chunk}
                            tool_acc = parsed_tools

                if not tool_acc or round_idx >= max_tool_rounds:
                    yield {"type": "final", "text": accumulated_text.strip(), "tool_calls": called_tools}
                    return

                # Execute requested read-only tools and continue next round
                ordered_indices = sorted(tool_acc)
                assistant_tool_calls: list[dict[str, Any]] = []
                for idx in ordered_indices:
                    tc = tool_acc[idx]
                    call_id = tc["id"] or f"call_{round_idx}_{idx}"
                    assistant_tool_calls.append(
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": tc["name"], "arguments": tc["arguments"] or "{}"},
                        }
                    )
                conversation.append(
                    {
                        "role": "assistant",
                        "content": round_text or None,
                        "tool_calls": assistant_tool_calls,
                    }
                )
                for tc_call in assistant_tool_calls:
                    fn_obj: dict[str, Any] = tc_call["function"]
                    fn_name = str(fn_obj["name"])
                    raw_args = str(fn_obj["arguments"])
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                        if not isinstance(parsed_args, dict):
                            parsed_args = {}
                    except ValueError:
                        parsed_args = {}

                    yield {"type": "tool_call", "name": fn_name, "status": "running"}
                    try:
                        tool_result = await execute_tool(fn_name, parsed_args)
                        status_str = "ok"
                    except Exception as exc:
                        tool_result = {"error": str(exc)}
                        status_str = "error"
                    called_tools.append({"name": fn_name, "status": status_str})
                    yield {"type": "tool_call", "name": fn_name, "status": status_str}
                    conversation.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc_call["id"],
                            "content": _truncate_json_result(tool_result),
                        }
                    )
    except OpenAICompatError:
        raise
    except (TimeoutError, aiohttp.ClientError, OSError) as exc:
        raise OpenAICompatError(
            "ai_unreachable",
            f"Could not reach AI endpoint ({type(exc).__name__})",
            status=502,
        ) from exc


def _extract_stream_chunk(
    event_obj: dict[str, Any],
    tool_acc: dict[int, dict[str, str]],
) -> tuple[str, dict[int, dict[str, str]]]:
    choices = event_obj.get("choices")
    if not isinstance(choices, list) or not choices:
        return "", tool_acc
    first = choices[0]
    if not isinstance(first, dict):
        return "", tool_acc
    delta = first.get("delta")
    if not isinstance(delta, dict):
        return "", tool_acc

    content = delta.get("content")
    text_chunk = content if isinstance(content, str) else ""

    raw_tc = delta.get("tool_calls")
    if isinstance(raw_tc, list):
        for item in raw_tc:
            if not isinstance(item, dict):
                continue
            idx = int(item.get("index", 0) or 0)
            entry = tool_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
            if isinstance(item.get("id"), str) and item["id"]:
                entry["id"] = item["id"]
            fn = item.get("function")
            if isinstance(fn, dict):
                if isinstance(fn.get("name"), str) and fn["name"]:
                    entry["name"] += fn["name"]
                if isinstance(fn.get("arguments"), str) and fn["arguments"]:
                    entry["arguments"] += fn["arguments"]

    return text_chunk, tool_acc


async def _consume_sse_round(
    resp: aiohttp.ClientResponse,
) -> tuple[str, dict[int, dict[str, str]], list[str]]:
    round_text = ""
    tool_acc: dict[int, dict[str, str]] = {}
    deltas: list[str] = []
    while True:
        raw_line = await resp.content.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line or line.startswith(":") or not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str == "[DONE]":
            break
        try:
            event_obj = json.loads(data_str)
        except ValueError:
            continue
        chunk, tool_acc = _extract_stream_chunk(event_obj, tool_acc)
        if chunk:
            round_text += chunk
            deltas.append(chunk)
    return round_text, tool_acc, deltas
