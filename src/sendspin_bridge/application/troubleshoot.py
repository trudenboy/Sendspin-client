"""Application use cases for the guided troubleshooter and prompt builder."""

from __future__ import annotations

from typing import Any

from sendspin_bridge.application import config as cfg_uc
from sendspin_bridge.application import diagnostics as diag_uc
from sendspin_bridge.application import status as status_uc
from sendspin_bridge.application.errors import UseCaseError
from sendspin_bridge.application.jobs import Job, JobContext, jobs
from sendspin_bridge.services.diagnostics.troubleshooter import (
    MAX_DESCRIPTION_CHARS,
    build_ai_troubleshoot_prompt,
    evaluate_troubleshoot_symptoms,
    format_report_ai_analysis,
    parse_ai_reply,
    validate_ai_suggestions,
    validate_apply_changes,
)
from sendspin_bridge.services.ha.ha_ai_task import (
    HaAiTaskError,
    discover_ha_ai_tasks,
    query_ha_ai_task,
)
from sendspin_bridge.services.hardware.inventory import HardwareUnavailable, read_inventory


def _live_devices_and_target(
    *,
    config: dict[str, Any],
    device_id: str | None,
    auth_enabled: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    bridge_status = status_uc.build_status(auth_enabled=auth_enabled)
    live_devices = [device.model_dump() for device in bridge_status.devices]
    if not device_id:
        return live_devices, {"kind": "bridge", "device_id": None, "name": bridge_status.bridge.name}

    matched_live = next(
        (d for d in live_devices if d.get("id") == device_id or d.get("config_id") == device_id),
        None,
    )
    raw_players = config.get("players")
    players: list[Any] = raw_players if isinstance(raw_players, list) else []
    matched_cfg = next((p for p in players if isinstance(p, dict) and p.get("id") == device_id), None)
    if matched_live is None and matched_cfg is None:
        raise UseCaseError(404, "unknown_device", f"Unknown device: {device_id}")

    name = str((matched_live or matched_cfg or {}).get("name") or device_id)
    target_id = str((matched_live or {}).get("id") or device_id)
    return live_devices, {"kind": "device", "device_id": target_id, "name": name}


def _collect_context_inputs(*, device_id: str | None = None, auth_enabled: bool = False) -> dict[str, Any]:
    config = cfg_uc.get_config()
    live_devices, target = _live_devices_and_target(config=config, device_id=device_id, auth_enabled=auth_enabled)
    diag = diag_uc.diagnostics(auth_enabled=auth_enabled)
    raw_recovery = diag.get("recovery_assistant")
    recovery: dict[str, Any] = raw_recovery if isinstance(raw_recovery, dict) else {}
    raw_latency = recovery.get("latency_assistant")
    latency: dict[str, Any] = raw_latency if isinstance(raw_latency, dict) else {}
    return {
        "config": config,
        "live_devices": live_devices,
        "target": target,
        "diagnostics": diag,
        "recovery": recovery,
        "latency": latency,
    }


def _safe_hardware_summary() -> dict[str, Any]:
    """Read Bluetooth controllers and PulseAudio sinks for troubleshooting prompts cleanly."""
    try:
        inv = read_inventory()
    except (HardwareUnavailable, Exception):
        return {}
    return {
        "controllers": [
            {
                "id": c.id,
                "powered": bool(c.powered),
                "present": bool(c.present),
                "device_count": len(c.device_macs),
            }
            for c in inv.controllers
        ],
        "audio_sinks": [
            {
                "name": s.name,
                "state": s.state,
                "muted": s.muted,
                "owner_kind": s.owner.kind if s.owner else None,
            }
            for s in inv.audio.sinks
        ],
        "default_sink": inv.audio.default_sink,
    }


def _ai_availability_payload(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return live Home Assistant AI Task availability and discovered entities."""
    if not bool((config or {}).get("AI_ENABLED", False)):
        return {"ha_available": False, "ha_entities": [], "reason": "ai_disabled"}
    return discover_ha_ai_tasks().to_dict()


def get_troubleshoot_context(*, device_id: str | None = None, auth_enabled: bool = False) -> dict[str, Any]:
    """Return symptom-oriented diagnostics, actionable settings, and AI availability."""
    ctx = _collect_context_inputs(device_id=device_id, auth_enabled=auth_enabled)
    symptoms = evaluate_troubleshoot_symptoms(
        diagnostics=ctx["diagnostics"],
        recovery_snapshot=ctx["recovery"],
        config=ctx["config"],
        latency_recommendations=ctx["latency"],
        live_devices=ctx["live_devices"],
        device_id=ctx["target"]["device_id"],
    )
    issues = ctx["recovery"].get("issues") if isinstance(ctx["recovery"].get("issues"), list) else []
    return {
        "target": ctx["target"],
        "symptoms": symptoms,
        "active_issues_count": len(issues),
        "ai": _ai_availability_payload(ctx["config"]),
    }


def build_troubleshoot_prompt(
    *,
    description: str,
    device_id: str | None = None,
    auth_enabled: bool = False,
) -> dict[str, Any]:
    """Build a sanitized, budget-bounded troubleshooting prompt for external or HA LLMs."""
    clean = str(description or "").strip()
    if not clean:
        raise UseCaseError(400, "invalid_description", "Problem description must not be empty")
    if len(clean) > MAX_DESCRIPTION_CHARS:
        clean = clean[:MAX_DESCRIPTION_CHARS]

    ctx = _collect_context_inputs(device_id=device_id, auth_enabled=auth_enabled)
    logs = diag_uc._collect_recent_logs(100)
    prompt, _allowed, redacted_count = build_ai_troubleshoot_prompt(
        description=clean,
        diagnostics=ctx["diagnostics"],
        recovery_snapshot=ctx["recovery"],
        config=ctx["config"],
        log_lines=logs,
        live_devices=ctx["live_devices"],
        device_id=ctx["target"]["device_id"],
        hardware_summary=_safe_hardware_summary(),
    )
    return {
        "prompt": prompt,
        "char_count": len(prompt),
        "redacted_count": redacted_count,
    }


def apply_troubleshoot_changes(
    *,
    changes: list[dict[str, Any]],
    device_id: str | None = None,
) -> dict[str, Any]:
    """Validate and persist whitelisted troubleshoot setting changes."""
    config = cfg_uc.get_config()
    live_devices, target = _live_devices_and_target(config=config, device_id=device_id, auth_enabled=False)
    resolved_device_id = target["device_id"]

    try:
        bridge_updates, device_updates, restart_needed = validate_apply_changes(
            changes,
            config=config,
            device_id=resolved_device_id,
            live_devices=live_devices,
        )
    except ValueError as exc:
        raise UseCaseError(400, "invalid_troubleshoot_change", str(exc)) from exc

    applied: list[dict[str, Any]] = []
    if device_updates and resolved_device_id:
        cfg_uc.patch_player_settings(resolved_device_id, device_updates)
        for key, value in device_updates.items():
            applied.append({"scope": "device", "key": key, "value": value})

    if bridge_updates:
        # Omit players and _players_revision so save_config keeps existing speakers
        # untouched while preserving masked secrets and running post-save reconfig.
        partial_config = {
            k: v for k, v in config.items() if k not in ("players", "_players_revision") and not str(k).startswith("_")
        }
        partial_config.update(bridge_updates)
        result = cfg_uc.save_config(partial_config)
        reconfig = result.get("reconfig") if isinstance(result, dict) else None
        if isinstance(reconfig, dict) and reconfig.get("restart_needed"):
            restart_needed = True
        for key, value in bridge_updates.items():
            applied.append({"scope": "bridge", "key": key, "value": value})

    return {
        "applied": applied,
        "restart_needed": restart_needed,
    }


def start_ai_troubleshoot(
    *,
    description: str,
    device_id: str | None = None,
    entity_id: str | None = None,
    auth_enabled: bool = False,
) -> Job:
    """Validate target + HA AI entity, then launch async HA ``ai_task.generate_data`` job."""
    clean = str(description or "").strip()
    if len(clean) < 3 or len(clean) > MAX_DESCRIPTION_CHARS:
        raise UseCaseError(
            400,
            "invalid_description",
            f"Problem description must be between 3 and {MAX_DESCRIPTION_CHARS} characters",
        )

    config = cfg_uc.get_config()
    if not bool(config.get("AI_ENABLED", False)):
        raise UseCaseError(503, "ai_disabled", "AI features are disabled in settings")
    _live, target = _live_devices_and_target(config=config, device_id=device_id, auth_enabled=auth_enabled)
    resolved_device_id: str | None = target["device_id"]

    discovery = discover_ha_ai_tasks()
    if not discovery.available or not discovery.entities:
        raise UseCaseError(
            503,
            "ha_ai_unavailable",
            f"Home Assistant AI Task is unavailable ({discovery.reason})",
        )

    if entity_id:
        chosen = next((e for e in discovery.entities if e.entity_id == entity_id), None)
        if chosen is None:
            raise UseCaseError(400, "unknown_ai_entity", f"Unknown or unavailable AI Task entity: {entity_id}")
    else:
        chosen = discovery.entities[0]

    def _work(ctx: JobContext) -> dict[str, Any]:
        snapshot = _collect_context_inputs(device_id=resolved_device_id, auth_enabled=auth_enabled)
        logs = diag_uc._collect_recent_logs(100)
        prompt, allowed, _redacted = build_ai_troubleshoot_prompt(
            description=clean,
            diagnostics=snapshot["diagnostics"],
            recovery_snapshot=snapshot["recovery"],
            config=snapshot["config"],
            log_lines=logs,
            live_devices=snapshot["live_devices"],
            device_id=snapshot["target"]["device_id"],
            hardware_summary=_safe_hardware_summary(),
            allow_mcp_tools=chosen.entity_id.startswith("conversation."),
        )
        ctx.progress(stage="querying_ha", entity_id=chosen.entity_id, entity_name=chosen.name)
        try:
            raw_reply = query_ha_ai_task(prompt, entity_id=chosen.entity_id)
            parsed = parse_ai_reply(raw_reply)
        except HaAiTaskError as exc:
            raise UseCaseError(exc.status, exc.code, exc.detail) from exc
        except ValueError as exc:
            raise UseCaseError(502, "ha_ai_empty_reply", str(exc)) from exc

        suggestions, skipped_count = validate_ai_suggestions(parsed.settings, allowed)
        report_analysis = format_report_ai_analysis(parsed.analysis, suggestions)
        return {
            "entity_id": chosen.entity_id,
            "entity_name": chosen.name,
            "description": clean,
            "answer": parsed.answer,
            "analysis": report_analysis,
            "suggestions": suggestions,
            "skipped_suggestions_count": skipped_count,
            "parse_fallback": parsed.fallback,
        }

    return jobs.start(
        "diagnostics.ai_troubleshoot",
        _work,
        subject=resolved_device_id,
        exclusive=True,
        progress={"stage": "preparing", "entity_id": chosen.entity_id, "entity_name": chosen.name},
    )
