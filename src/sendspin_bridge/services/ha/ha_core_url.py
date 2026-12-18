"""Resolve Home Assistant Core's internal add-on URL (port + TLS) via Supervisor.

In Home Assistant add-on mode the Supervisor DNS alias ``homeassistant`` reaches HA Core,
but operators may change ``http.server_port`` (e.g. ``443`` instead of ``8123``) or enable
``ssl: true``. Querying ``http://supervisor/core/info`` lets internal auth and WebSocket helpers
follow the live port and scheme without hardcoding ``:8123``.
"""

from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
import urllib.request as _ur
from urllib.error import URLError
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_DEFAULT_HA_CORE_URL = "http://homeassistant:8123"
_SUCCESS_TTL_SECONDS = 300.0
_FAILURE_TTL_SECONDS = 10.0

_cache_lock = threading.Lock()
_cached_url: str | None = None
_cached_token: str = ""
_cache_expires_at: float = 0.0


def reset_ha_core_url_cache() -> None:
    """Clear the cached Supervisor ``/core/info`` lookup (intended for tests)."""
    global _cached_url, _cached_token, _cache_expires_at
    with _cache_lock:
        _cached_url = None
        _cached_token = ""
        _cache_expires_at = 0.0


def _format_ha_core_url(*, use_ssl: bool, port: int) -> str:
    scheme = "https" if use_ssl else "http"
    if (use_ssl and port == 443) or (not use_ssl and port == 80):
        return f"{scheme}://homeassistant"
    return f"{scheme}://homeassistant:{port}"


def _fetch_core_url_from_supervisor(token: str) -> tuple[str, bool]:
    req = _ur.Request(
        "http://supervisor/core/info",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with _ur.urlopen(req, timeout=3.0) as resp:
            payload = json.loads(resp.read())
    except (URLError, OSError, ValueError, json.JSONDecodeError) as exc:
        logger.debug("Supervisor /core/info lookup failed (%s); using default %s", exc, _DEFAULT_HA_CORE_URL)
        return _DEFAULT_HA_CORE_URL, False

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        logger.debug("Supervisor /core/info returned unexpected payload; using default %s", _DEFAULT_HA_CORE_URL)
        return _DEFAULT_HA_CORE_URL, False

    raw_port = data.get("port", 8123)
    if isinstance(raw_port, bool) or not isinstance(raw_port, int) or not (1 <= raw_port <= 65535):
        port = 8123
    else:
        port = raw_port
    use_ssl = bool(data.get("ssl", False))
    resolved = _format_ha_core_url(use_ssl=use_ssl, port=port)
    if port != 8123 or use_ssl:
        logger.info("Resolved HA Core internal URL via Supervisor: %s", resolved)
    return resolved, True


def resolve_ha_core_url(*, force_refresh: bool = False) -> str:
    """Return the internal URL used to reach Home Assistant Core."""
    global _cached_url, _cached_token, _cache_expires_at
    env_url = os.environ.get("HA_CORE_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")

    try:
        from sendspin_bridge.config import load_config

        cfg_url = str((load_config() or {}).get("HA_CORE_URL") or "").strip()
        if cfg_url:
            return cfg_url.rstrip("/")
    except Exception:
        pass

    token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
    if not token:
        return _DEFAULT_HA_CORE_URL

    now = time.monotonic()
    with _cache_lock:
        if not force_refresh and _cached_url is not None and _cached_token == token and now < _cache_expires_at:
            return _cached_url

    resolved, ok = _fetch_core_url_from_supervisor(token)
    ttl = _SUCCESS_TTL_SECONDS if ok else _FAILURE_TTL_SECONDS
    with _cache_lock:
        _cached_url = resolved
        _cached_token = token
        _cache_expires_at = time.monotonic() + ttl
    return resolved


def ha_ws_url_for(ha_url: str | None = None) -> str:
    """Return the WebSocket URL corresponding to *ha_url* (or resolved HA Core URL)."""
    base = (ha_url or resolve_ha_core_url()).rstrip("/")
    parsed = urlparse(base)
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    return f"{ws_scheme}://{parsed.netloc}/api/websocket"


def ssl_context_for_ha_url(url: str) -> ssl.SSLContext | None:
    """Return an unverified SSLContext for Supervisor-internal ``homeassistant`` TLS calls.

    When HA Core enables ``ssl: true`` (often with a domain/DuckDNS certificate or local CA),
    the internal DNS name ``homeassistant`` will not match the public certificate SAN.
    Only relaxes verification for the exact ``homeassistant`` hostname in HA add-on mode.
    """
    if not os.environ.get("SUPERVISOR_TOKEN", "").strip():
        return None
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "wss"):
        return None
    if (parsed.hostname or "").lower() != "homeassistant":
        return None
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx
