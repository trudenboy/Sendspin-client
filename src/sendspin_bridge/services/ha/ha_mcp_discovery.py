"""Home Assistant Supervisor discovery announcement for the built-in ``/mcp`` server."""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import urllib.request as _ur
from typing import Any, Final
from urllib.error import HTTPError, URLError

logger = logging.getLogger(__name__)

_SUPERVISOR_DISCOVERY_URL: Final[str] = "http://supervisor/discovery"
_REQUEST_TIMEOUT_SECONDS: Final[float] = 5.0

_state_lock = threading.Lock()
_discovery_uuid: str | None = None
_announced_url: str | None = None
_last_error: str | None = None
_reason: str = "not_announced"


def reset_mcp_discovery_state() -> None:
    """Clear tracked Supervisor discovery state (intended for tests)."""
    global _discovery_uuid, _announced_url, _last_error, _reason
    with _state_lock:
        _discovery_uuid = None
        _announced_url = None
        _last_error = None
        _reason = "not_announced"


def _supervisor_token() -> str:
    if os.environ.get("DEMO_MODE", "").strip().lower() == "true":
        return ""
    return os.environ.get("SUPERVISOR_TOKEN", "").strip()


def _resolve_addon_hostname(hostname: str | None) -> str:
    raw = (hostname or os.environ.get("HOSTNAME") or "").strip()
    if raw:
        return raw
    return socket.gethostname() or "localhost"


def _request_supervisor(
    method: str,
    url: str,
    *,
    token: str,
    body: dict[str, Any] | None = None,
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
    with _ur.urlopen(req, timeout=_REQUEST_TIMEOUT_SECONDS) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw) if raw.strip() else {}


def announce_mcp_server(
    *,
    port: int,
    token: str,
    mcp_path: str = "/mcp",
    hostname: str | None = None,
) -> str | None:
    """Announce the bridge's MCP server to Home Assistant via Supervisor ``/discovery``."""
    global _discovery_uuid, _announced_url, _last_error, _reason

    sv_token = _supervisor_token()
    if not sv_token:
        with _state_lock:
            _reason = "not_ha_runtime"
            _last_error = None
        return None

    clean_path = "/" + mcp_path.lstrip("/")
    host = _resolve_addon_hostname(hostname)
    mcp_url = f"http://{host}:{int(port)}{clean_path}"
    payload = {
        "service": "mcp",
        "config": {
            "url": mcp_url,
            "token": token,
        },
    }

    try:
        resp = _request_supervisor("POST", _SUPERVISOR_DISCOVERY_URL, token=sv_token, body=payload)
    except HTTPError as exc:
        if exc.code == 403:
            logger.info("Home Assistant Supervisor did not accept MCP discovery (HTTP 403)")
            with _state_lock:
                _discovery_uuid = None
                _announced_url = None
                _reason = "supervisor_refused_403"
                _last_error = "Supervisor refused MCP discovery (HTTP 403)"
            return None
        logger.warning("Failed to announce MCP server to Home Assistant Supervisor (HTTP %s)", exc.code)
        with _state_lock:
            _reason = "announce_failed"
            _last_error = f"Supervisor HTTP {exc.code}"
        return None
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("Failed to announce MCP server to Home Assistant Supervisor: %s", type(exc).__name__)
        with _state_lock:
            _reason = "announce_failed"
            _last_error = type(exc).__name__
        return None

    data = resp.get("data") if isinstance(resp, dict) and isinstance(resp.get("data"), dict) else resp
    uuid = str(data.get("uuid") or "").strip() if isinstance(data, dict) else ""
    with _state_lock:
        _discovery_uuid = uuid or _discovery_uuid
        _announced_url = mcp_url
        _reason = "announced"
        _last_error = None
    logger.info("Announced MCP server to Home Assistant Supervisor at %s", mcp_url)
    return _discovery_uuid


def withdraw_mcp_server() -> bool:
    """Withdraw a previously announced MCP server from Home Assistant Supervisor."""
    global _discovery_uuid, _announced_url, _last_error, _reason

    with _state_lock:
        uuid = _discovery_uuid

    sv_token = _supervisor_token()
    if not uuid or not sv_token:
        with _state_lock:
            _discovery_uuid = None
            _announced_url = None
            _last_error = None
            _reason = "not_ha_runtime" if not sv_token else "withdrawn"
        return False

    try:
        _request_supervisor("DELETE", f"{_SUPERVISOR_DISCOVERY_URL}/{uuid}", token=sv_token)
    except HTTPError as exc:
        if exc.code == 404:
            logger.debug("MCP Supervisor discovery %s already absent (404)", uuid)
        else:
            logger.debug("Failed to withdraw MCP discovery %s (HTTP %s)", uuid, exc.code)
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        logger.debug("Failed to withdraw MCP discovery %s: %s", uuid, type(exc).__name__)

    with _state_lock:
        _discovery_uuid = None
        _announced_url = None
        _last_error = None
        _reason = "withdrawn"
    return True


def get_mcp_discovery_state() -> dict[str, Any]:
    """Return a JSON-safe snapshot of Supervisor MCP discovery state."""
    with _state_lock:
        return {
            "announced": bool(_discovery_uuid),
            "uuid": _discovery_uuid,
            "url": _announced_url,
            "reason": _reason,
            "last_error": _last_error,
        }
