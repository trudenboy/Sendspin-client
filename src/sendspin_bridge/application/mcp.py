"""Application use cases for the built-in Model Context Protocol (MCP) server."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Final

from sendspin_bridge.application import config as cfg_uc
from sendspin_bridge.application import devices as dev_uc
from sendspin_bridge.application import diagnostics as diag_uc
from sendspin_bridge.application import playback as playback_uc
from sendspin_bridge.application import status as status_uc
from sendspin_bridge.application import troubleshoot as ts_uc
from sendspin_bridge.application.errors import UseCaseError
from sendspin_bridge.application.jobs import jobs
from sendspin_bridge.config import load_config, resolve_web_port
from sendspin_bridge.config.network import get_local_ip
from sendspin_bridge.services.diagnostics.auth_tokens import (
    extract_bearer,
    find_matching_token,
    list_tokens,
    normalize_mcp_profile,
    revoke_tokens_by_label,
    rotate_labeled_token,
    update_token_mcp_profile,
)
from sendspin_bridge.services.diagnostics.log_analysis import extract_log_level
from sendspin_bridge.services.diagnostics.troubleshooter import _personal_identifiers, redact_text
from sendspin_bridge.services.ha.ha_mcp_discovery import (
    announce_mcp_server,
    get_mcp_discovery_state,
    withdraw_mcp_server,
)
from sendspin_bridge.services.hardware.inventory import HardwareUnavailable, read_inventory

logger = logging.getLogger(__name__)

MCP_PROFILES: Final[tuple[str, ...]] = ("read_only", "control", "troubleshoot")
_PROFILE_TOOL_COUNTS: Final[dict[str, int]] = {"read_only": 10, "control": 16, "troubleshoot": 17}
_HA_DISCOVERY_TOKEN_LABEL: Final[str] = "ha-mcp-discovery"
_VALID_CHECK_KEYS: Final[frozenset[str]] = frozenset({"bluetooth", "audio", "runtime_access", "sendspin_connection"})
_VALID_SYMPTOMS: Final[frozenset[str]] = frozenset(
    {"all", "dropouts", "out_of_sync", "silent", "disconnects", "not_found", "volume"}
)
_MAX_LOG_LINES: Final[int] = 200
_MAX_LOG_BYTES: Final[int] = 32 * 1024

_ha_discovery_lock = threading.Lock()
_ha_discovery_plain_token: str | None = None
_ha_discovery_token_id: str | None = None
_ha_discovery_profile: str | None = None


def reset_ha_mcp_runtime_state() -> None:
    """Clear cached in-memory HA discovery token metadata (intended for tests)."""
    global _ha_discovery_plain_token, _ha_discovery_token_id, _ha_discovery_profile
    with _ha_discovery_lock:
        _ha_discovery_plain_token = None
        _ha_discovery_token_id = None
        _ha_discovery_profile = None


def is_mcp_enabled(config: dict[str, Any] | None = None) -> bool:
    """Return True when the built-in MCP server is enabled in bridge configuration."""
    cfg = config if config is not None else load_config()
    return bool(cfg.get("MCP_ENABLED", False))


def ha_discovery_profile(config: dict[str, Any] | None = None) -> str:
    """Return the configured capability profile for HA Supervisor MCP discovery."""
    cfg = config if config is not None else load_config()
    return normalize_mcp_profile(cfg.get("MCP_HA_DISCOVERY_PROFILE"), default="control")


def audit_mcp_call(*, actor: str, profile: str, tool: str, outcome: str) -> None:
    """Emit a fixed-field MCP security audit record without secrets or arguments."""
    logger.info(
        "MCP audit: actor=%s profile=%s tool=%s outcome=%s",
        actor or "anonymous",
        profile,
        tool,
        outcome,
    )


def verify_mcp_bearer(authorization_header: str | None) -> tuple[bool, str | None, str]:
    """Verify a presented ``Authorization: Bearer ...`` header for ``/mcp``.

    Returns ``(present_and_valid, actor, mcp_profile)``.
    When ``present_and_valid`` is False: if header was present, caller presented an invalid token.
    """
    plain = extract_bearer({"Authorization": authorization_header} if authorization_header else {})
    if not plain:
        return False, None, "disabled"
    record = find_matching_token(plain)
    if record is None:
        return False, None, "disabled"
    return True, f"token:{record.id}:{record.label}", record.mcp_profile


def _resolve_speaker(speaker: str) -> tuple[str, dict[str, Any] | None]:
    """Resolve *speaker* by id, config_id, or case-insensitive name."""
    query = str(speaker or "").strip()
    if not query:
        raise UseCaseError(400, "speaker_required", "Speaker id or name is required")

    bridge_status = status_uc.build_status(auth_enabled=False)
    live_devices = [d.model_dump() for d in bridge_status.devices]
    for dev in live_devices:
        if str(dev.get("id") or "") == query or str(dev.get("config_id") or "") == query:
            return str(dev["id"]), dev

    name_matches = [dev for dev in live_devices if str(dev.get("name") or "").strip().casefold() == query.casefold()]
    if len(name_matches) == 1:
        return str(name_matches[0]["id"]), name_matches[0]
    if len(name_matches) > 1:
        raise UseCaseError(409, "ambiguous_speaker", f"Multiple speakers match {query!r}; specify speaker id")

    # Fallback to disabled / configured players
    cfg = load_config()
    raw_players = cfg.get("players")
    players: list[dict[str, Any]] = (
        [p for p in raw_players if isinstance(p, dict)] if isinstance(raw_players, list) else []
    )
    for p in players:
        if str(p.get("id") or "") == query:
            return query, None
    cfg_matches = [p for p in players if str(p.get("name") or "").strip().casefold() == query.casefold()]
    if len(cfg_matches) == 1:
        return str(cfg_matches[0].get("id") or ""), None
    if len(cfg_matches) > 1:
        raise UseCaseError(409, "ambiguous_speaker", f"Multiple speakers match {query!r}; specify speaker id")

    raise UseCaseError(404, "unknown_device", f"Unknown speaker: {query}")


# ---------------------------------------------------------------------------
# Read-only tools
# ---------------------------------------------------------------------------


def _hardware_summary_for_mcp() -> dict[str, Any]:
    """Return live Bluetooth controller and audio sink states for MCP tools."""
    try:
        inv = read_inventory()
    except (HardwareUnavailable, Exception):
        return {
            "available": False,
            "controllers": [],
            "audio_cards": [],
            "audio_sinks": [],
            "default_sink": None,
        }
    return {
        "available": True,
        "controllers": [
            {
                "id": c.id,
                "mac": c.mac,
                "name": c.alias or c.name,
                "powered": bool(c.powered),
                "present": bool(c.present),
                "device_count": len(c.device_macs),
            }
            for c in inv.controllers
        ],
        "audio_cards": [
            {
                "name": card.name,
                "active_profile": card.active_profile,
            }
            for card in inv.audio.cards
        ],
        "audio_sinks": [
            {
                "name": s.name,
                "state": s.state,
                "muted": s.muted,
                "volume": s.volume,
                "owner_kind": s.owner.kind if s.owner else None,
            }
            for s in inv.audio.sinks
        ],
        "default_sink": inv.audio.default_sink,
    }


def tool_bridge_status() -> dict[str, Any]:
    """Return compact bridge status and speaker overview."""
    st = status_uc.build_status(auth_enabled=False)
    bridge = st.bridge
    hw = _hardware_summary_for_mcp()
    speakers: list[dict[str, Any]] = []
    for dev in st.devices:
        bt = dev.bluetooth
        adapter_id = (bt.adapter.hci or dev.backend.adapter) if bt else dev.backend.adapter
        speakers.append(
            {
                "id": dev.id,
                "config_id": dev.config_id,
                "name": dev.name,
                "enabled": dev.enabled,
                "adapter": adapter_id,
                "connected": bool(bt.connected) if bt else dev.playback.connected,
                "streaming": dev.audio.streaming,
                "muted": dev.audio.muted or dev.audio.sink_muted,
                "volume": dev.audio.volume,
                "codec": bt.codec_name if bt else None,
                "rssi_dbm": bt.rssi_dbm if bt else None,
                "static_delay_ms": dev.audio.static_delay_ms,
                "health_code": dev.health.code,
                "last_error": dev.last_error,
            }
        )
    return {
        "name": bridge.name,
        "version": bridge.version,
        "runtime": bridge.runtime,
        "uptime": bridge.uptime,
        "ma_connected": bridge.ma_connected,
        "verdict": bridge.verdict.model_dump(),
        "device_count": bridge.device_count,
        "adapters": hw["controllers"],
        "speakers": speakers,
        "disabled_devices": [d.model_dump() for d in bridge.disabled_devices],
    }


def tool_speaker_detail(speaker: str) -> dict[str, Any]:
    """Return detailed runtime telemetry for a single speaker."""
    resolved_id, live = _resolve_speaker(speaker)
    if live is None:
        cfg = cfg_uc.get_config()
        raw_players = cfg.get("players")
        players = raw_players if isinstance(raw_players, list) else []
        player = next((p for p in players if isinstance(p, dict) and p.get("id") == resolved_id), None)
        if player is None:
            raise UseCaseError(404, "unknown_device", f"Unknown speaker: {resolved_id}")
        return {"id": resolved_id, "enabled": False, "configured": True, "name": player.get("name")}
    detail = dict(live)
    events = detail.get("recent_events")
    if isinstance(events, list):
        detail["recent_events"] = events[-10:]
    return detail


def tool_diagnostics_summary() -> dict[str, Any]:
    """Return preflight checks, active recovery issues, guidance, and MA integration health."""
    diag = diag_uc.diagnostics(auth_enabled=False)
    raw_recovery = diag.get("recovery_assistant")
    recovery: dict[str, Any] = raw_recovery if isinstance(raw_recovery, dict) else {}
    raw_guidance = diag.get("operator_guidance")
    guidance: dict[str, Any] = raw_guidance if isinstance(raw_guidance, dict) else {}
    raw_ma = diag.get("ma_integration")
    ma_raw: dict[str, Any] = raw_ma if isinstance(raw_ma, dict) else {}
    raw_env = diag.get("environment")
    env_raw: dict[str, Any] = raw_env if isinstance(raw_env, dict) else {}
    return {
        "version": diag.get("version"),
        "runtime": diag.get("runtime"),
        "dbus_available": diag.get("dbus_available"),
        "bluetooth_daemon": diag.get("bluetooth_daemon"),
        "pulseaudio": diag.get("pulseaudio"),
        "environment": {
            "platform": env_raw.get("platform"),
            "arch": env_raw.get("arch"),
            "bluez": env_raw.get("bluez"),
            "audio_server": env_raw.get("audio_server"),
        },
        "ma_integration": {
            "configured": bool(ma_raw.get("configured")),
            "connected": bool(ma_raw.get("connected")),
            "version": ma_raw.get("version"),
        },
        "issues": recovery.get("issues") or [],
        "latency_assistant": recovery.get("latency_assistant") or {},
        "hardware": _hardware_summary_for_mcp(),
        "guidance_mode": guidance.get("mode"),
        "header_status": guidance.get("header_status"),
    }


def tool_troubleshoot_analyze(symptom: str = "all", speaker: str | None = None) -> dict[str, Any]:
    """Run deterministic troubleshooter symptom analysis for the bridge or one speaker."""
    clean_symptom = str(symptom or "all").strip().lower()
    if clean_symptom not in _VALID_SYMPTOMS:
        raise UseCaseError(
            400,
            "invalid_symptom",
            f"symptom must be one of {sorted(_VALID_SYMPTOMS)}",
        )
    device_id: str | None = None
    if speaker is not None and str(speaker).strip():
        device_id, _ = _resolve_speaker(speaker)
    ctx = ts_uc.get_troubleshoot_context(device_id=device_id, auth_enabled=False)
    if clean_symptom != "all":
        ctx["symptoms"] = [s for s in ctx.get("symptoms", []) if s.get("id") == clean_symptom]
    return ctx


def tool_tail_logs(lines: int = 100, level: str | None = None, search: str | None = None) -> dict[str, Any]:
    """Return redacted, byte-bounded recent bridge logs."""
    clamped_lines = max(1, min(_MAX_LOG_LINES, int(lines)))
    raw_lines = diag_uc._collect_recent_logs(clamped_lines)

    wanted_level = str(level or "").strip().upper()
    if wanted_level and wanted_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        raise UseCaseError(400, "invalid_log_level", "level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
    needle = str(search or "").strip().lower()

    st = status_uc.build_status(auth_enabled=False)
    live_devices = [d.model_dump() for d in st.devices]
    cfg = load_config()
    diag = {"ma_integration": {"url": cfg.get("MA_API_URL") or ""}}
    replacements = _personal_identifiers(diag, cfg, live_devices)

    selected: list[str] = []
    redacted_count = 0
    total_bytes = 0
    truncated = False

    for line in raw_lines:
        if wanted_level and extract_log_level(line) != wanted_level:
            continue
        if needle and needle not in line.lower():
            continue
        clean, n_redacted = redact_text(line, replacements)
        redacted_count += n_redacted
        encoded_len = len(clean.encode("utf-8")) + 1
        if total_bytes + encoded_len > _MAX_LOG_BYTES:
            truncated = True
            break
        selected.append(clean)
        total_bytes += encoded_len

    return {
        "lines": selected,
        "count": len(selected),
        "bytes": total_bytes,
        "redacted_count": redacted_count,
        "truncated": truncated,
    }


def tool_recovery_timeline(limit: int = 30) -> dict[str, Any]:
    """Return bounded recovery timeline entries."""
    clamped = max(1, min(100, int(limit)))
    payload = diag_uc.recovery_timeline()
    entries = payload.get("entries")
    if isinstance(entries, list):
        payload = dict(payload)
        payload["entries"] = entries[-clamped:]
    return payload


_VALID_HW_ENTITY_KINDS: Final[frozenset[str]] = frozenset(
    {"bt_controller", "bt_device", "audio_card", "audio_sink", "audio_source"}
)


def tool_hardware_entity_detail(kind: str, entity_id: str) -> dict[str, Any]:
    """Return live state, relations, capabilities, and signals for a Bluetooth/audio hardware entity."""
    clean_kind = str(kind or "").strip()
    if clean_kind not in _VALID_HW_ENTITY_KINDS:
        raise UseCaseError(
            400,
            "invalid_entity_kind",
            f"kind must be one of {sorted(_VALID_HW_ENTITY_KINDS)}",
        )
    clean_id = str(entity_id or "").strip()
    if not clean_id:
        raise UseCaseError(400, "invalid_entity_id", "entity_id must not be empty")

    from sendspin_bridge.application import assistant as assistant_uc

    ctx = assistant_uc.resolve_entity_contexts(
        [{"kind": clean_kind, "id": clean_id}], auth_enabled=False, require_enabled=False
    )
    return ctx["entities"][0]


def tool_sync_group_detail(group_id: str | None = None) -> dict[str, Any]:
    """Return live state and member details for one sync group or a summary of all groups."""
    st = status_uc.build_status(auth_enabled=False)
    if group_id is None or not str(group_id).strip():
        groups = [g.model_dump() for g in st.groups if g.id]
        return {"count": len(groups), "groups": groups}

    from sendspin_bridge.application import assistant as assistant_uc

    ctx = assistant_uc.resolve_entity_contexts(
        [{"kind": "sync_group", "id": str(group_id).strip()}], auth_enabled=False, require_enabled=False
    )
    return ctx["entities"][0]


def tool_setting_info(key: str) -> dict[str, Any]:
    """Return sanitized setting value, schema metadata, default, and reconfig scope for a config key or section."""
    clean_key = str(key or "").strip()
    if not clean_key:
        raise UseCaseError(400, "invalid_setting_key", "key must not be empty")

    from sendspin_bridge.application import assistant as assistant_uc

    ctx = assistant_uc.resolve_entity_contexts(
        [{"kind": "setting", "id": clean_key}], auth_enabled=False, require_enabled=False
    )
    return ctx["entities"][0]


def tool_run_safe_check(check_key: str, speaker: str | None = None) -> dict[str, Any]:
    """Re-run a safe diagnostic check (`bluetooth`, `audio`, `runtime_access`, `sendspin_connection`)."""
    clean_key = str(check_key or "").strip()
    if clean_key not in _VALID_CHECK_KEYS:
        raise UseCaseError(
            400,
            "invalid_check_key",
            f"check_key must be one of {sorted(_VALID_CHECK_KEYS)}",
        )
    device_names: list[str] | None = None
    if speaker is not None and str(speaker).strip():
        _id, live = _resolve_speaker(speaker)
        if live and live.get("name"):
            device_names = [str(live["name"])]
    return diag_uc.rerun_check(clean_key, device_names)


# ---------------------------------------------------------------------------
# Control tools
# ---------------------------------------------------------------------------


def tool_speaker_volume(speaker: str, level: int | None = None, muted: bool | None = None) -> dict[str, Any]:
    """Set volume (0-100) and/or mute state on a speaker."""
    if level is None and muted is None:
        raise UseCaseError(400, "missing_argument", "Provide level and/or muted")
    device_id, _ = _resolve_speaker(speaker)
    result: dict[str, Any] = {"device_id": device_id}
    if level is not None:
        if isinstance(level, bool) or not (0 <= int(level) <= 100):
            raise UseCaseError(400, "invalid_volume", "level must be an integer between 0 and 100")
        result.update(playback_uc.set_device_volume(device_id, int(level)))
    if muted is not None:
        result.update(playback_uc.set_device_mute(device_id, bool(muted)))
        if not muted:
            try:
                playback_uc.unmute_sink(device_id)
            except UseCaseError:
                pass
    return result


def tool_speaker_reconnect(speaker: str) -> dict[str, Any]:
    """Start an asynchronous Bluetooth reconnect job for a speaker."""
    device_id, _ = _resolve_speaker(speaker)
    job = dev_uc.reconnect(device_id)
    return job.model_dump()


def tool_speaker_standby(speaker: str, standby: bool) -> dict[str, Any]:
    """Put a speaker into standby (true) or wake it (false)."""
    device_id, _ = _resolve_speaker(speaker)
    if standby:
        dev_uc.standby(device_id)
    else:
        dev_uc.wake(device_id)
    return {"device_id": device_id, "standby": bool(standby)}


def tool_speaker_management(speaker: str, enabled: bool) -> dict[str, Any]:
    """Reclaim (true) or release (false) Bluetooth ownership for a speaker."""
    device_id, _ = _resolve_speaker(speaker)
    return dev_uc.set_management(device_id, bool(enabled))


def tool_speaker_set_enabled(speaker: str, enabled: bool) -> dict[str, Any]:
    """Enable or disable a speaker on the bridge."""
    device_id, _ = _resolve_speaker(speaker)
    return dev_uc.set_enabled(device_id, bool(enabled))


def tool_get_job(job_id: str) -> dict[str, Any]:
    """Inspect status and result of a background job."""
    clean_id = str(job_id or "").strip()
    if not clean_id:
        raise UseCaseError(400, "job_id_required", "job_id is required")
    return jobs.get(clean_id).model_dump()


# ---------------------------------------------------------------------------
# Troubleshoot write tools
# ---------------------------------------------------------------------------


def tool_apply_troubleshoot_settings(changes: list[dict[str, Any]], speaker: str | None = None) -> dict[str, Any]:
    """Apply validated, whitelisted bridge/speaker troubleshooter settings."""
    device_id: str | None = None
    if speaker is not None and str(speaker).strip():
        device_id, _ = _resolve_speaker(speaker)
    return ts_uc.apply_troubleshoot_changes(changes=changes, device_id=device_id)


# ---------------------------------------------------------------------------
# Prompts & Supervisor Discovery synchronization
# ---------------------------------------------------------------------------


def render_diagnostic_prompt(kind: str, speaker: str = "") -> str:
    """Return a concise step-by-step investigation playbook for an AI agent."""
    target_hint = f" for speaker '{speaker}'" if speaker.strip() else ""
    if kind == "diagnose_dropouts":
        return (
            f"Investigate audio stuttering/dropouts{target_hint}:\n"
            "1. Call bridge_status and speaker_detail to inspect RSSI, active codec, and last_error.\n"
            "2. Call troubleshoot_analyze(symptom='dropouts') and tail_logs(lines=80).\n"
            "3. Explain the likely root cause. Only suggest or apply prefer_sbc / PULSE_LATENCY_MSEC if appropriate."
        )
    if kind == "diagnose_out_of_sync":
        return (
            f"Investigate audio sync drift{target_hint}:\n"
            "1. Call speaker_detail and diagnostics_summary to inspect static_delay_ms, reported_delay_ms, "
            "reanchor_count, and latency_assistant.\n"
            "2. Call troubleshoot_analyze(symptom='out_of_sync').\n"
            "3. Recommend Sendspin Sync in Music Assistant (if connected) or static_delay_ms adjustment."
        )
    return (
        f"Investigate silent speaker / no audio{target_hint}:\n"
        "1. Call speaker_detail to check connected, streaming, muted, sink_muted, volume, and health.code.\n"
        "2. Call troubleshoot_analyze(symptom='silent') and tail_logs(level='ERROR', lines=50).\n"
        "3. If muted or A2DP failed, use speaker_volume(muted=false) or speaker_reconnect after explaining."
    )


def sync_ha_mcp_discovery(*, config: dict[str, Any] | None = None, port: int | None = None) -> dict[str, Any]:
    """Synchronize HA Supervisor MCP discovery and dedicated discovery token with config."""
    global _ha_discovery_plain_token, _ha_discovery_token_id, _ha_discovery_profile

    cfg = config if config is not None else load_config()
    sv_token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
    is_demo = os.environ.get("DEMO_MODE", "").strip().lower() == "true"
    if not sv_token or is_demo:
        return get_mcp_discovery_state()

    enabled = is_mcp_enabled(cfg)
    profile = ha_discovery_profile(cfg)

    with _ha_discovery_lock:
        if enabled:
            if _ha_discovery_plain_token is None or _ha_discovery_token_id is None:
                plain, record = rotate_labeled_token(_HA_DISCOVERY_TOKEN_LABEL, mcp_profile=profile)
                _ha_discovery_plain_token = plain
                _ha_discovery_token_id = record.id
                _ha_discovery_profile = profile
            elif _ha_discovery_profile != profile:
                updated = update_token_mcp_profile(_ha_discovery_token_id, profile)
                if updated is None:
                    plain, record = rotate_labeled_token(_HA_DISCOVERY_TOKEN_LABEL, mcp_profile=profile)
                    _ha_discovery_plain_token = plain
                    _ha_discovery_token_id = record.id
                _ha_discovery_profile = profile

            token_to_send = _ha_discovery_plain_token
            resolved_port = int(port) if port is not None else int(resolve_web_port())
            announce_mcp_server(port=resolved_port, token=token_to_send, mcp_path="/mcp")
        else:
            withdraw_mcp_server()
            revoke_tokens_by_label(_HA_DISCOVERY_TOKEN_LABEL)
            _ha_discovery_plain_token = None
            _ha_discovery_token_id = None
            _ha_discovery_profile = None

    return get_mcp_discovery_state()


def mcp_status() -> dict[str, Any]:
    """Return runtime status of the built-in MCP server, connection endpoints, and HA discovery."""
    cfg = load_config()
    is_demo = os.environ.get("DEMO_MODE", "").strip().lower() == "true"
    is_ha_addon = (not is_demo) and bool(os.environ.get("SUPERVISOR_TOKEN", "").strip())
    port = 8080 if is_demo else int(resolve_web_port())
    local_ip = "192.168.1.50" if is_demo else (get_local_ip() or "127.0.0.1")
    ha_discovery = get_mcp_discovery_state()
    internal_url = ha_discovery.get("url") if is_ha_addon else None
    active_tokens_count = sum(1 for tok in list_tokens() if tok.mcp_profile != "disabled")
    return {
        "enabled": is_mcp_enabled(cfg),
        "endpoint": "/mcp",
        "port": port,
        "direct_url": f"http://{local_ip}:{port}/mcp",
        "internal_url": internal_url,
        "is_ha_addon": is_ha_addon,
        "ingress_port_dynamic": is_ha_addon and not bool(cfg.get("WEB_PORT")),
        "auth_required": is_ha_addon or bool(cfg.get("AUTH_ENABLED", False)),
        "ha_discovery_profile": ha_discovery_profile(cfg),
        "ha_discovery": ha_discovery,
        "profiles": list(MCP_PROFILES),
        "tool_counts": dict(_PROFILE_TOOL_COUNTS),
        "active_tokens_count": active_tokens_count,
    }
