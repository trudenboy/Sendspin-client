"""Guided symptom troubleshooter, sanitized AI prompt builder, and strict suggestion validator."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Final, Literal
from urllib.parse import urlparse

from sendspin_bridge.services.diagnostics.log_analysis import extract_log_level, summarize_issue_logs

MAX_DESCRIPTION_CHARS: Final[int] = 1000
MAX_PROMPT_CHARS: Final[int] = 10_000
MAX_ERRORS: Final[int] = 5
MAX_SUGGESTIONS: Final[int] = 3
MAX_ANALYSIS_CHARS: Final[int] = 2000

_MAC_RE: Final = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
_IPV4_RE: Final = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
_URL_RE: Final = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
_CODE_FENCE_RE: Final = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)

PROMPT_INSTRUCTIONS: Final[str] = """\
You help a user of Sendspin Bluetooth Bridge, a service that bridges Music Assistant Sendspin \
audio streams to Bluetooth A2DP speakers (and PulseAudio/PipeWire sinks) over BlueZ and PulseAudio. \
Below is a problem in the user's own words, followed by sanitized runtime details, settings, and recent errors.

Reply with a single JSON object and nothing else, in this exact shape:
{"answer": "...", "settings": [{"scope": "bridge"|"device", "key": "...", "value": ...}], "analysis": "..."}

- answer: what most likely causes the problem and what the user can try, in plain text, in the \
language of the user's description, at most 120 words. Name any suggested setting clearly.
- settings: at most 3 changes from the settings listed below that are likely to help, each with \
its exact scope, key, and a valid value from its type/options/range that differs from its current value. \
Leave it as [] when no setting change helps.
- analysis: the likely technical cause for the developers of Sendspin Bluetooth Bridge, in English, at most 120 words."""

_MCP_TOOLS_HINT: Final[str] = (
    "If you have Sendspin Bluetooth Bridge MCP tools available (such as bridge_status, speaker_detail, "
    "diagnostics_summary, or tail_logs), you may call read-only tools first to verify live state before "
    "returning the single JSON object."
)


@dataclass(frozen=True)
class TroubleshootSettingSpec:
    """Whitelisted fixed-value setting safe to inspect, prompt, and validate."""

    key: str
    scope: Literal["bridge", "device"]
    label: str
    value_type: Literal["boolean", "integer", "enum"]
    default: bool | int | str
    description: str
    requires_restart: bool = False
    value_range: tuple[int, int] | None = None
    options: tuple[str, ...] = ()

    def to_prompt_dict(self, current: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "scope": self.scope,
            "key": self.key,
            "label": self.label,
            "current": current if current is not None else self.default,
            "default": self.default,
        }
        if self.options:
            payload["options"] = list(self.options)
        elif self.value_range:
            payload["range"] = [self.value_range[0], self.value_range[1]]
        return payload


BRIDGE_TROUBLESHOOT_SETTINGS: Final[tuple[TroubleshootSettingSpec, ...]] = (
    TroubleshootSettingSpec(
        key="PREFER_SBC_CODEC",
        scope="bridge",
        label="Prefer SBC codec",
        value_type="boolean",
        default=False,
        requires_restart=False,
        description="Prefer the universal SBC Bluetooth codec instead of AAC/aptX for better stability.",
    ),
    TroubleshootSettingSpec(
        key="PULSE_LATENCY_MSEC",
        scope="bridge",
        label="PulseAudio latency (ms)",
        value_type="integer",
        default=600,
        value_range=(50, 2000),
        requires_restart=True,
        description="Audio buffer latency in milliseconds; higher values absorb Bluetooth jitter.",
    ),
    TroubleshootSettingSpec(
        key="VOLUME_VIA_MA",
        scope="bridge",
        label="Sync volume via Music Assistant",
        value_type="boolean",
        default=True,
        requires_restart=False,
        description="Route volume and mute updates through the Music Assistant server API.",
    ),
    TroubleshootSettingSpec(
        key="BT_CHECK_INTERVAL",
        scope="bridge",
        label="Bluetooth check interval (s)",
        value_type="integer",
        default=10,
        value_range=(5, 120),
        requires_restart=True,
        description="Seconds between periodic Bluetooth connection watchdog checks.",
    ),
    TroubleshootSettingSpec(
        key="BT_MAX_RECONNECT_FAILS",
        scope="bridge",
        label="Auto-release after failed reconnects",
        value_type="integer",
        default=0,
        value_range=(0, 20),
        requires_restart=True,
        description="Consecutive reconnect failures before pausing reconnection attempts (0 disables).",
    ),
    TroubleshootSettingSpec(
        key="IDLE_DISCONNECT_MINUTES",
        scope="bridge",
        label="Idle auto-disconnect (minutes)",
        value_type="integer",
        default=0,
        value_range=(0, 480),
        requires_restart=False,
        description="Default minutes of idle playback before disconnecting speakers (0 disables).",
    ),
    TroubleshootSettingSpec(
        key="PLAYOUT_SYNC",
        scope="bridge",
        label="Experimental bridge sync",
        value_type="enum",
        default="off",
        options=("off", "measure", "loop"),
        requires_restart=True,
        description="Experimental Bluetooth air-latency measurement and compensation mode.",
    ),
)

DEVICE_TROUBLESHOOT_SETTINGS: Final[tuple[TroubleshootSettingSpec, ...]] = (
    TroubleshootSettingSpec(
        key="prefer_sbc",
        scope="device",
        label="Prefer SBC codec (speaker)",
        value_type="boolean",
        default=False,
        requires_restart=False,
        description="Override codec preference to SBC for this Bluetooth speaker.",
    ),
    TroubleshootSettingSpec(
        key="allow_call_mode",
        scope="device",
        label="Allow HFP/HSP call mode",
        value_type="boolean",
        default=False,
        requires_restart=False,
        description="Allow fallback from high-quality A2DP music profile to HFP/HSP headset mode.",
    ),
    TroubleshootSettingSpec(
        key="static_delay_ms",
        scope="device",
        label="Static output delay (ms)",
        value_type="integer",
        default=0,
        value_range=(-5000, 5000),
        requires_restart=False,
        description="Per-speaker static audio delay offset in milliseconds for multi-room sync.",
    ),
    TroubleshootSettingSpec(
        key="volume_controller",
        scope="device",
        label="Volume controller",
        value_type="enum",
        default="pa",
        options=("pa", "sendspin"),
        requires_restart=False,
        description="Whether hardware volume is driven by PulseAudio sink or Sendspin software gain.",
    ),
    TroubleshootSettingSpec(
        key="idle_mode",
        scope="device",
        label="Idle mode",
        value_type="enum",
        default="default",
        options=("default", "power_save", "auto_disconnect", "keep_alive"),
        requires_restart=False,
        description="Speaker behavior when idle between playback sessions.",
    ),
    TroubleshootSettingSpec(
        key="idle_disconnect_minutes",
        scope="device",
        label="Speaker idle disconnect (minutes)",
        value_type="integer",
        default=0,
        value_range=(0, 480),
        requires_restart=False,
        description="Minutes of inactivity before disconnecting this speaker (0 disables).",
    ),
    TroubleshootSettingSpec(
        key="keep_alive_method",
        scope="device",
        label="Keep-alive audio method",
        value_type="enum",
        default="infrasound",
        options=("infrasound", "silence", "none"),
        requires_restart=False,
        description="Signal sent when keep_alive idle mode prevents speaker auto-sleep.",
    ),
)

_BRIDGE_SPEC_MAP: Final[dict[str, TroubleshootSettingSpec]] = {s.key: s for s in BRIDGE_TROUBLESHOOT_SETTINGS}
_DEVICE_SPEC_MAP: Final[dict[str, TroubleshootSettingSpec]] = {s.key: s for s in DEVICE_TROUBLESHOOT_SETTINGS}


@dataclass(frozen=True)
class AllowedSetting:
    """Resolved setting spec paired with its live effective value for prompting & validation."""

    spec: TroubleshootSettingSpec
    current: bool | int | str


@dataclass(frozen=True)
class ParsedAiReply:
    """Normalized response extracted from an AI Task text reply."""

    answer: str
    analysis: str
    settings: list[Any] = field(default_factory=list)
    fallback: bool = False


def _setting_spec(scope: str, key: str) -> TroubleshootSettingSpec | None:
    if scope == "bridge":
        return _BRIDGE_SPEC_MAP.get(key)
    if scope == "device":
        return _DEVICE_SPEC_MAP.get(key)
    return None


def _coerce_setting_value(spec: TroubleshootSettingSpec, raw_value: object) -> bool | int | str | None:
    """Validate and coerce *raw_value* against *spec*; return None when invalid."""
    if spec.value_type == "boolean":
        return raw_value if isinstance(raw_value, bool) else None
    if spec.value_type == "integer":
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
            return None
        num = int(raw_value)
        if float(raw_value) != float(num):
            return None
        if spec.value_range and not (spec.value_range[0] <= num <= spec.value_range[1]):
            return None
        return num
    # enum
    if not isinstance(raw_value, str):
        return None
    if spec.options and raw_value not in spec.options:
        return None
    return raw_value


def _effective_bridge_value(config: dict[str, Any], spec: TroubleshootSettingSpec) -> bool | int | str:
    raw = config.get(spec.key)
    if spec.key == "PLAYOUT_SYNC" and raw is None:
        sync_cfg = config.get("PLAYOUT_SYNC")
        raw = sync_cfg if sync_cfg is not None else spec.default
    coerced = _coerce_setting_value(spec, raw)
    return spec.default if coerced is None else coerced


def _find_player_config(
    config: dict[str, Any],
    device_id: str | None,
    live_devices: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not device_id:
        return None
    players = config.get("players")
    if not isinstance(players, list):
        return None
    wanted_ids = [device_id]
    live_mac = ""
    if live_devices:
        live = _find_live_device(live_devices, device_id)
        if live:
            cid = str(live.get("config_id") or "").strip()
            if cid and cid not in wanted_ids:
                wanted_ids.insert(0, cid)
            bt = live.get("bluetooth") or {}
            live_mac = str(bt.get("mac") or "").strip().upper()
    for wanted in wanted_ids:
        for player in players:
            if isinstance(player, dict) and str(player.get("id") or "") == wanted:
                return player
    if live_mac:
        for player in players:
            if isinstance(player, dict):
                backend = player.get("backend")
                if isinstance(backend, dict) and str(backend.get("mac") or "").strip().upper() == live_mac:
                    return player
    return None


def _effective_device_value(player_cfg: dict[str, Any] | None, spec: TroubleshootSettingSpec) -> bool | int | str:
    if not player_cfg:
        return spec.default
    raw = player_cfg.get(spec.key)
    if raw is None and spec.key == "prefer_sbc":
        return False
    coerced = _coerce_setting_value(spec, raw)
    return spec.default if coerced is None else coerced


def _change_payload(
    spec: TroubleshootSettingSpec,
    *,
    current: bool | int | str,
    proposed: bool | int | str,
    reason: str = "",
) -> dict[str, Any]:
    return {
        "scope": spec.scope,
        "key": spec.key,
        "label": spec.label,
        "value_type": spec.value_type,
        "current": current,
        "proposed": proposed,
        "requires_restart": spec.requires_restart,
        "reason": reason,
    }


def _find_live_device(live_devices: list[dict[str, Any]], device_id: str | None) -> dict[str, Any] | None:
    if not device_id:
        return None
    for dev in live_devices:
        if str(dev.get("id") or "") == device_id or str(dev.get("config_id") or "") == device_id:
            return dev
    return None


def _parse_ma_major_minor(version: object) -> tuple[int, int] | None:
    if not isinstance(version, str):
        return None
    m = re.match(r"^\s*(\d+)\.(\d+)", version)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def evaluate_troubleshoot_symptoms(
    *,
    diagnostics: dict[str, Any],
    recovery_snapshot: dict[str, Any],
    config: dict[str, Any],
    latency_recommendations: dict[str, Any] | None = None,
    live_devices: list[dict[str, Any]] | None = None,
    device_id: str | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic symptom guidance cards for *device_id* (or bridge-wide)."""
    latency_recommendations = latency_recommendations or {}
    live_devices = live_devices or []
    target_live = _find_live_device(live_devices, device_id)
    player_cfg = _find_player_config(config, device_id, live_devices)
    target_name = str((target_live or {}).get("name") or (player_cfg or {}).get("name") or "")
    target_names = [target_name] if target_name else []
    is_pulse_sink = bool(
        isinstance((player_cfg or {}).get("backend"), dict)
        and (player_cfg or {}).get("backend", {}).get("type") == "pulse_sink"
    )
    recovery_issues = [i for i in (recovery_snapshot.get("issues") or []) if isinstance(i, dict)]
    issue_keys = {str(i.get("key") or "") for i in recovery_issues}

    raw_ma = diagnostics.get("ma_integration")
    ma_info: dict[str, Any] = raw_ma if isinstance(raw_ma, dict) else {}
    ma_configured = bool(ma_info.get("configured"))
    ma_connected = bool(ma_info.get("connected"))
    ma_ver = _parse_ma_major_minor(ma_info.get("version"))
    raw_adapters = diagnostics.get("adapters")
    adapters: list[Any] = raw_adapters if isinstance(raw_adapters, list) else []

    symptoms: list[dict[str, Any]] = []

    # 1. dropouts
    drop_findings: list[dict[str, Any]] = []
    drop_actions: list[dict[str, Any]] = []
    drop_changes: list[dict[str, Any]] = []

    if not is_pulse_sink:
        global_prefer_sbc = bool(_effective_bridge_value(config, _BRIDGE_SPEC_MAP["PREFER_SBC_CODEC"]))
        if device_id and player_cfg:
            bt = (target_live or {}).get("bluetooth") or {}
            codec_name = str(bt.get("codec_name") or "").upper()
            dev_prefer_sbc = bool(_effective_device_value(player_cfg, _DEVICE_SPEC_MAP["prefer_sbc"]))
            if not dev_prefer_sbc and not global_prefer_sbc and (not codec_name or codec_name != "SBC"):
                drop_changes.append(
                    _change_payload(
                        _DEVICE_SPEC_MAP["prefer_sbc"],
                        current=dev_prefer_sbc,
                        proposed=True,
                        reason="SBC uses less Bluetooth airtime than AAC/aptX and stabilizes weak links.",
                    )
                )
            rssi = bt.get("rssi_dbm")
            if isinstance(rssi, (int, float)) and rssi < -75:
                drop_findings.append(
                    {
                        "code": "weak_rssi",
                        "severity": "warning",
                        "params": {"rssi_dbm": int(rssi)},
                    }
                )
        elif not global_prefer_sbc:
            drop_changes.append(
                _change_payload(
                    _BRIDGE_SPEC_MAP["PREFER_SBC_CODEC"],
                    current=False,
                    proposed=True,
                    reason="Preferring SBC avoids AAC/aptX dropouts on congested 2.4 GHz environments.",
                )
            )

    lat_spec = _BRIDGE_SPEC_MAP["PULSE_LATENCY_MSEC"]
    cur_latency = int(_effective_bridge_value(config, lat_spec))
    rec_latency_raw = latency_recommendations.get("recommended_pulse_latency_msec")
    target_latency = int(rec_latency_raw) if isinstance(rec_latency_raw, (int, float)) else 600
    target_latency = max(50, min(2000, target_latency))
    if cur_latency < target_latency:
        drop_changes.append(
            _change_payload(
                lat_spec,
                current=cur_latency,
                proposed=target_latency,
                reason="A larger PulseAudio buffer absorbs wireless jitter before underruns happen.",
            )
        )

    symptoms.append(
        {
            "id": "dropouts",
            "findings": drop_findings,
            "actions": drop_actions,
            "suggested_changes": drop_changes,
            "has_automated_fixes": bool(drop_findings or drop_actions or drop_changes),
        }
    )

    # 2. out_of_sync
    sync_findings: list[dict[str, Any]] = []
    sync_actions: list[dict[str, Any]] = []
    sync_changes: list[dict[str, Any]] = []

    if "delay_profile_mismatch" in issue_keys:
        sync_findings.append({"code": "delay_profile_mismatch", "severity": "warning", "params": {}})
    if ma_connected and (ma_ver is None or ma_ver >= (2, 11)):
        sync_findings.append({"code": "sendspin_sync_available", "severity": "info", "params": {}})
    if device_id:
        sync_actions.append(
            {
                "key": "open_device_timing",
                "label": "Open speaker Timing tab",
                "device_names": target_names,
            }
        )
    else:
        sync_actions.append({"key": "open_latency_settings", "label": "Open audio settings"})

    symptoms.append(
        {
            "id": "out_of_sync",
            "findings": sync_findings,
            "actions": sync_actions,
            "suggested_changes": sync_changes,
            "has_automated_fixes": bool(sync_findings),
        }
    )

    # 3. silent
    silent_findings: list[dict[str, Any]] = []
    silent_actions: list[dict[str, Any]] = []
    silent_changes: list[dict[str, Any]] = []

    if target_live:
        audio = target_live.get("audio") or {}
        health = target_live.get("health") or {}
        if audio.get("muted") or audio.get("sink_muted"):
            silent_findings.append({"code": "speaker_muted", "severity": "warning", "params": {}})
            silent_actions.append({"key": "unmute_sink", "label": "Unmute speaker", "device_names": target_names})
        vol = audio.get("volume")
        if isinstance(vol, (int, float)) and vol == 0:
            silent_findings.append({"code": "zero_volume", "severity": "warning", "params": {}})
        if health.get("code") == "a2dp_unavailable":
            silent_findings.append({"code": "a2dp_unavailable", "severity": "error", "params": {}})
            if player_cfg and bool(_effective_device_value(player_cfg, _DEVICE_SPEC_MAP["allow_call_mode"])):
                silent_changes.append(
                    _change_payload(
                        _DEVICE_SPEC_MAP["allow_call_mode"],
                        current=True,
                        proposed=False,
                        reason="Prevent BlueZ from switching to low-bandwidth call (HFP/HSP) profile.",
                    )
                )
            silent_actions.append(
                {"key": "reconnect_device", "label": "Reconnect speaker", "device_names": target_names}
            )
    if "missing_sink" in issue_keys:
        silent_findings.append({"code": "missing_sink", "severity": "error", "params": {}})
        silent_actions.append({"key": "reconnect_device", "label": "Reconnect speaker", "device_names": target_names})

    symptoms.append(
        {
            "id": "silent",
            "findings": silent_findings,
            "actions": silent_actions,
            "suggested_changes": silent_changes,
            "has_automated_fixes": bool(silent_findings or silent_actions or silent_changes),
        }
    )

    # 4. disconnects
    disc_findings: list[dict[str, Any]] = []
    disc_actions: list[dict[str, Any]] = []
    disc_changes: list[dict[str, Any]] = []

    if "never_paired" in issue_keys or "auto_disabled_never_paired" in issue_keys:
        disc_findings.append({"code": "never_paired", "severity": "error", "params": {}})
        if "auto_disabled_never_paired" in issue_keys:
            disc_actions.append({"key": "enable_device", "label": "Enable speaker", "device_names": target_names})
        disc_actions.append({"key": "pair_device", "label": "Start pairing", "device_names": target_names})

    if device_id and player_cfg:
        idle_spec = _DEVICE_SPEC_MAP["idle_disconnect_minutes"]
        idle_val = int(_effective_device_value(player_cfg, idle_spec))
        if idle_val > 0:
            disc_changes.append(
                _change_payload(
                    idle_spec,
                    current=idle_val,
                    proposed=0,
                    reason="Disable speaker idle auto-disconnect so the Bluetooth link stays connected.",
                )
            )
        bt = (target_live or {}).get("bluetooth") or {}
        if target_live and not bt.get("connected") and not is_pulse_sink:
            disc_actions.append({"key": "reconnect_device", "label": "Reconnect speaker", "device_names": target_names})
    else:
        idle_bridge_spec = _BRIDGE_SPEC_MAP["IDLE_DISCONNECT_MINUTES"]
        idle_bridge_val = int(_effective_bridge_value(config, idle_bridge_spec))
        if idle_bridge_val > 0:
            disc_changes.append(
                _change_payload(
                    idle_bridge_spec,
                    current=idle_bridge_val,
                    proposed=0,
                    reason="Disable bridge-wide idle auto-disconnect so speakers stay connected.",
                )
            )

    symptoms.append(
        {
            "id": "disconnects",
            "findings": disc_findings,
            "actions": disc_actions,
            "suggested_changes": disc_changes,
            "has_automated_fixes": bool(disc_findings or disc_actions or disc_changes),
        }
    )

    # 5. not_found
    nf_findings: list[dict[str, Any]] = []
    nf_actions: list[dict[str, Any]] = []
    if not adapters:
        nf_findings.append({"code": "no_bluetooth_adapter", "severity": "error", "params": {}})
        nf_actions.append({"key": "open_bluetooth_adapters", "label": "Check Bluetooth adapters"})
    if ma_configured and not ma_connected:
        nf_findings.append({"code": "ma_not_connected", "severity": "error", "params": {}})
        nf_actions.append({"key": "open_ma_settings", "label": "Open Music Assistant settings"})
    nf_actions.append(
        {
            "key": "rerun_safe_check",
            "label": "Run Bluetooth check",
            "check_key": "bluetooth",
            "device_names": target_names,
        }
    )

    symptoms.append(
        {
            "id": "not_found",
            "findings": nf_findings,
            "actions": nf_actions,
            "suggested_changes": [],
            "has_automated_fixes": bool(nf_findings),
        }
    )

    # 6. volume
    vol_findings: list[dict[str, Any]] = []
    vol_actions: list[dict[str, Any]] = []
    vol_changes: list[dict[str, Any]] = []

    if device_id and player_cfg:
        vc_spec = _DEVICE_SPEC_MAP["volume_controller"]
        cur_vc = str(_effective_device_value(player_cfg, vc_spec))
        alt_vc = "sendspin" if cur_vc == "pa" else "pa"
        vol_changes.append(
            _change_payload(
                vc_spec,
                current=cur_vc,
                proposed=alt_vc,
                reason="Switch between PulseAudio hardware sink volume and Sendspin software gain.",
            )
        )
    else:
        vma_spec = _BRIDGE_SPEC_MAP["VOLUME_VIA_MA"]
        cur_vma = bool(_effective_bridge_value(config, vma_spec))
        vol_findings.append({"code": "volume_via_ma_state", "severity": "info", "params": {"enabled": cur_vma}})
        vol_actions.append({"key": "open_ma_settings", "label": "Open Music Assistant settings"})

    symptoms.append(
        {
            "id": "volume",
            "findings": vol_findings,
            "actions": vol_actions,
            "suggested_changes": vol_changes,
            "has_automated_fixes": bool(vol_findings or vol_changes),
        }
    )

    return symptoms


def _personal_identifiers(
    diagnostics: dict[str, Any],
    config: dict[str, Any],
    live_devices: list[dict[str, Any]],
) -> dict[str, str]:
    """Collect user-assigned names, hostnames, MACs, and IPs to scrub before prompting an AI."""
    replacements: dict[str, str] = {}
    bridge_name = str(config.get("BRIDGE_NAME") or "").strip()
    if bridge_name and bridge_name.lower() not in ("auto", "hostname"):
        replacements[bridge_name] = "<bridge>"

    for player in config.get("players") or []:
        if isinstance(player, dict):
            name = str(player.get("name") or "").strip()
            if name and len(name) >= 2:
                replacements[name] = "<speaker>"
            room = str(player.get("room_name") or "").strip()
            if room and len(room) >= 2:
                replacements[room] = "<room>"
    for dev in live_devices:
        name = str(dev.get("name") or "").strip()
        if name and len(name) >= 2:
            replacements[name] = "<speaker>"

    ma_url = str(config.get("MA_API_URL") or (diagnostics.get("ma_integration") or {}).get("url") or "").strip()
    if ma_url:
        host = urlparse(ma_url).hostname if "://" in ma_url else ma_url.split(":")[0]
        if host and host.lower() not in ("localhost", "127.0.0.1", "auto"):
            replacements[host] = "<host>"
    return replacements


def redact_text(text: str, replacements: dict[str, str]) -> tuple[str, int]:
    """Replace MACs, IPs, URLs, and personal names inside *text*."""
    count = 0
    result = str(text or "")

    def _sub(pattern: re.Pattern[str], token: str, s: str) -> tuple[str, int]:
        n = 0

        def _repl(_m: re.Match[str]) -> str:
            nonlocal n
            n += 1
            return token

        return pattern.sub(_repl, s), n

    result, n_url = _sub(_URL_RE, "<url>", result)
    result, n_mac = _sub(_MAC_RE, "<mac>", result)
    result, n_ip = _sub(_IPV4_RE, "<ip>", result)
    count += n_url + n_mac + n_ip

    for raw_name in sorted(replacements, key=len, reverse=True):
        token = replacements[raw_name]
        pat = re.compile(rf"(?<!\w){re.escape(raw_name)}(?!\w)", re.IGNORECASE)
        result, n_name = _sub(pat, token, result)
        count += n_name

    return result, count


def _allowed_settings_for_target(
    config: dict[str, Any],
    device_id: str | None,
    live_devices: list[dict[str, Any]] | None = None,
) -> dict[tuple[str, str], AllowedSetting]:
    allowed: dict[tuple[str, str], AllowedSetting] = {}
    for spec in BRIDGE_TROUBLESHOOT_SETTINGS:
        allowed[(spec.scope, spec.key)] = AllowedSetting(
            spec=spec,
            current=_effective_bridge_value(config, spec),
        )
    if device_id:
        player_cfg = _find_player_config(config, device_id, live_devices)
        if player_cfg is not None:
            for spec in DEVICE_TROUBLESHOOT_SETTINGS:
                allowed[(spec.scope, spec.key)] = AllowedSetting(
                    spec=spec,
                    current=_effective_device_value(player_cfg, spec),
                )
    return allowed


def _format_settings_block(
    allowed: dict[tuple[str, str], AllowedSetting],
    *,
    with_descriptions: bool,
) -> str:
    lines: list[str] = ["Settings (only suggest from this exact list):"]
    for item in allowed.values():
        spec = item.spec
        line = (
            f"- scope={json.dumps(spec.scope)} key={json.dumps(spec.key)} "
            f"({spec.label}): current={json.dumps(item.current)}, default={json.dumps(spec.default)}"
        )
        if spec.options:
            line += f", options={json.dumps(list(spec.options))}"
        elif spec.value_range:
            line += f", range={spec.value_range[0]}..{spec.value_range[1]}"
        if with_descriptions:
            line += f". {spec.description}"
        lines.append(line)
    return "\n".join(lines)


def _speaker_adapter_label(dev: dict[str, Any]) -> str:
    raw_bt = dev.get("bluetooth")
    bt: dict[str, Any] = raw_bt if isinstance(raw_bt, dict) else {}
    raw_bt_adapter = bt.get("adapter")
    bt_adapter: dict[str, Any] = raw_bt_adapter if isinstance(raw_bt_adapter, dict) else {}
    hci = str(bt_adapter.get("hci") or "").strip()
    if hci:
        return hci
    raw_backend = dev.get("backend")
    backend: dict[str, Any] = raw_backend if isinstance(raw_backend, dict) else {}
    return str(backend.get("adapter") or "unknown").strip() or "unknown"


def _speaker_aliases(live_devices: list[dict[str, Any]]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for idx, dev in enumerate(live_devices, start=1):
        alias = f"speaker_{idx}"
        for key in ("id", "config_id", "name"):
            val = str(dev.get(key) or "").strip()
            if val:
                aliases[val] = alias
    return aliases


def _format_issue_entry(issue: dict[str, Any], aliases: dict[str, str], replacements: dict[str, str]) -> str:
    key = str(issue.get("key") or issue.get("code") or "").strip()
    if not key:
        return ""
    raw_params = issue.get("params")
    params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
    dev_name = str(issue.get("device_name") or params.get("device") or "").strip()
    meta: list[str] = []
    if dev_name:
        alias = aliases.get(dev_name)
        if not alias:
            cleaned_name, _ = redact_text(dev_name, replacements)
            alias = cleaned_name
        meta.append(alias)
    attempt = params.get("attempt")
    if attempt is not None and not isinstance(attempt, bool):
        meta.append(f"attempt={attempt}")
    return f"{key} ({', '.join(meta)})" if meta else key


def _collect_prompt_log_lines(log_lines: list[str], *, max_lines: int) -> list[str]:
    issue_summary = summarize_issue_logs(log_lines, max_lines=max_lines)
    raw_issues = issue_summary.get("issue_lines")
    selected: list[str] = [str(line) for line in raw_issues][:max_lines] if isinstance(raw_issues, list) else []
    if len(selected) >= max_lines:
        return selected

    def _msg_sig(line: str, level: str) -> str:
        marker = f" - {level} - "
        return line.partition(marker)[2] or line

    seen_sigs: set[str] = set()
    for line in selected:
        lvl = extract_log_level(line)
        seen_sigs.add(_msg_sig(line, lvl) if lvl else line)

    extra_rev: list[str] = []
    for line in reversed(log_lines):
        lvl = extract_log_level(line)
        if lvl not in ("WARNING", "ERROR", "CRITICAL"):
            continue
        sig = _msg_sig(line, lvl)
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        extra_rev.append(line)
        if len(selected) + len(extra_rev) >= max_lines:
            break

    return (list(reversed(extra_rev)) + selected)[-max_lines:]


def build_ai_troubleshoot_prompt(
    *,
    description: str,
    diagnostics: dict[str, Any],
    recovery_snapshot: dict[str, Any],
    config: dict[str, Any],
    log_lines: list[str],
    live_devices: list[dict[str, Any]] | None = None,
    device_id: str | None = None,
    hardware_summary: dict[str, Any] | None = None,
    allow_mcp_tools: bool = False,
) -> tuple[str, dict[tuple[str, str], AllowedSetting], int]:
    """Assemble a sanitized, size-bounded LLM troubleshooting prompt."""
    clean_description = str(description or "").strip()[:MAX_DESCRIPTION_CHARS]
    if not clean_description:
        raise ValueError("Problem description must not be empty")

    live_devices = live_devices or []
    replacements = _personal_identifiers(diagnostics, config, live_devices)
    aliases = _speaker_aliases(live_devices)
    total_redactions = 0

    redacted_description, n_desc = redact_text(clean_description, replacements)
    total_redactions += n_desc

    raw_env = diagnostics.get("environment")
    env: dict[str, Any] = raw_env if isinstance(raw_env, dict) else {}
    raw_ma = diagnostics.get("ma_integration")
    ma_info: dict[str, Any] = raw_ma if isinstance(raw_ma, dict) else {}
    issues = [i for i in (recovery_snapshot.get("issues") or []) if isinstance(i, dict)]
    formatted_issues = [text for i in issues if (text := _format_issue_entry(i, aliases, replacements))]

    detail_lines = [
        f"Bridge version: {diagnostics.get('version', '?')}",
        f"Runtime: {diagnostics.get('runtime', '?')}",
        f"Audio backend: {env.get('audio_server', diagnostics.get('pulseaudio', '?'))}",
        f"BlueZ: {env.get('bluez', '?')} (daemon={diagnostics.get('bluetooth_daemon', '?')})",
        f"D-Bus available: {bool(diagnostics.get('dbus_available', False))}",
        f"Music Assistant: connected={bool(ma_info.get('connected'))}, version={ma_info.get('version') or 'unknown'}",
        f"Active recovery issues: {', '.join(formatted_issues) if formatted_issues else 'none'}",
    ]

    hw = hardware_summary if isinstance(hardware_summary, dict) else {}
    controllers = [c for c in (hw.get("controllers") or []) if isinstance(c, dict)]
    if controllers:
        detail_lines.append("Bluetooth controllers:")
        for ctrl in controllers[:8]:
            detail_lines.append(
                f"  {ctrl.get('id', '?')}: powered={bool(ctrl.get('powered'))}, "
                f"present={bool(ctrl.get('present'))}, devices={int(ctrl.get('device_count') or 0)}"
            )

    audio_sinks = [s for s in (hw.get("audio_sinks") or []) if isinstance(s, dict)]
    if audio_sinks:
        bt_sinks = sum(
            1
            for s in audio_sinks
            if s.get("owner_kind") == "bluetooth" or str(s.get("name") or "").startswith("bluez_")
        )
        raw_default_sink = str(hw.get("default_sink") or "unknown")
        clean_default_sink, n_sink = redact_text(raw_default_sink, replacements)
        total_redactions += n_sink
        detail_lines.append(
            f"Audio sinks: {len(audio_sinks)} total ({bt_sinks} bluetooth, default={clean_default_sink})"
        )

    target_live = _find_live_device(live_devices, device_id)
    if target_live:
        bt = target_live.get("bluetooth") or {}
        audio = target_live.get("audio") or {}
        playback = target_live.get("playback") or {}
        timing = target_live.get("timing") or {}
        health = target_live.get("health") or {}
        detail_lines.extend(
            [
                "Target speaker (anonymized):",
                f"  adapter={_speaker_adapter_label(target_live)}, "
                f"connected={bool(bt.get('connected'))}, streaming={bool(audio.get('streaming'))}, "
                f"codec={bt.get('codec_name') or 'unknown'}, rssi_dbm={bt.get('rssi_dbm')}",
                f"  muted={bool(audio.get('muted'))}, sink_muted={bool(audio.get('sink_muted'))}, "
                f"volume={audio.get('volume')}, server_connected={bool(playback.get('server_connected'))}",
                f"  static_delay_ms={audio.get('static_delay_ms') if audio.get('static_delay_ms') is not None else timing.get('static_delay_ms')}, "
                f"reported_delay_ms={bt.get('reported_delay_ms')}, reanchor_count={timing.get('reanchor_count')}",
                f"  health_code={health.get('code') or 'ok'}",
            ]
        )
    elif live_devices:
        detail_lines.append("Configured speakers (anonymized):")
        for idx, dev in enumerate(live_devices[:12], start=1):
            bt = dev.get("bluetooth") or {}
            audio = dev.get("audio") or {}
            timing = dev.get("timing") or {}
            health = dev.get("health") or {}
            delay_ms = (
                audio.get("static_delay_ms")
                if audio.get("static_delay_ms") is not None
                else timing.get("static_delay_ms")
            )
            detail_lines.append(
                f"  speaker_{idx}: adapter={_speaker_adapter_label(dev)}, "
                f"connected={bool(bt.get('connected'))}, streaming={bool(audio.get('streaming'))}, "
                f"codec={bt.get('codec_name') or 'unknown'}, rssi={bt.get('rssi_dbm')}, "
                f"delay_ms={delay_ms}, health={health.get('code') or 'ok'}"
            )

    raw_error_lines = _collect_prompt_log_lines(log_lines, max_lines=MAX_ERRORS)
    sanitized_errors: list[str] = []
    for line in raw_error_lines:
        clean_line, n_err = redact_text(line, replacements)
        total_redactions += n_err
        sanitized_errors.append(clean_line[:240])

    allowed = _allowed_settings_for_target(config, device_id, live_devices)

    prompt = ""
    for with_descriptions, with_errors in ((True, True), (False, True), (False, False)):
        parts = [
            PROMPT_INSTRUCTIONS,
            _MCP_TOOLS_HINT if allow_mcp_tools else "",
            "\n".join(detail_lines),
            f'The problem in the user\'s own words:\n"""\n{redacted_description}\n"""',
            _format_settings_block(allowed, with_descriptions=with_descriptions),
            "Recent errors:\n" + "\n".join(sanitized_errors) if (with_errors and sanitized_errors) else "",
        ]
        prompt = "\n\n".join(part for part in parts if part)
        if len(prompt) <= MAX_PROMPT_CHARS:
            break

    return prompt, allowed, total_redactions


def parse_ai_reply(raw_reply: str) -> ParsedAiReply:
    """Parse an LLM reply JSON object, gracefully falling back to plain text."""
    text = _CODE_FENCE_RE.sub("", str(raw_reply or "")).strip()
    if not text:
        raise ValueError("The AI engine gave an empty answer")

    data: Any = None
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        try:
            data = json.loads(text[start : end + 1])
        except (ValueError, json.JSONDecodeError):
            data = None

    if not isinstance(data, dict):
        return ParsedAiReply(answer=text, analysis=text, settings=[], fallback=True)

    answer = str(data.get("answer") or "").strip()
    analysis = str(data.get("analysis") or "").strip()
    if not answer and not analysis:
        raise ValueError("The AI engine gave no answer")

    raw_settings = data.get("settings")
    return ParsedAiReply(
        answer=answer or analysis,
        analysis=analysis or answer,
        settings=raw_settings if isinstance(raw_settings, list) else [],
        fallback=False,
    )


def validate_ai_suggestions(
    raw_suggestions: list[Any],
    allowed: dict[tuple[str, str], AllowedSetting],
) -> tuple[list[dict[str, Any]], int]:
    """Keep at most MAX_SUGGESTIONS valid, non-redundant whitelisted setting changes."""
    accepted: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    skipped = 0

    for item in raw_suggestions:
        if len(accepted) >= MAX_SUGGESTIONS:
            skipped += 1
            continue
        if not isinstance(item, dict):
            skipped += 1
            continue
        scope = str(item.get("scope") or "").strip()
        key = str(item.get("key") or "").strip()
        if (scope, key) not in allowed:
            # Allow inferring scope when key uniquely identifies a setting in the prompt
            matches = [k for k in allowed if k[1] == key]
            if len(matches) == 1:
                scope, key = matches[0]
            else:
                skipped += 1
                continue
        if (scope, key) in seen:
            skipped += 1
            continue

        entry = allowed[(scope, key)]
        coerced = _coerce_setting_value(entry.spec, item.get("value"))
        if coerced is None or coerced == entry.current:
            skipped += 1
            continue

        seen.add((scope, key))
        accepted.append(
            _change_payload(
                entry.spec,
                current=entry.current,
                proposed=coerced,
                reason="",
            )
        )

    return accepted, skipped


def format_report_ai_analysis(analysis: str, suggestions: list[dict[str, Any]]) -> str:
    """Format AI analysis + validated suggested settings for attaching to a bug report."""
    lines = [str(analysis or "").strip()[:MAX_ANALYSIS_CHARS]]
    if suggestions:
        lines.append("")
        lines.append("Suggested settings:")
        for s in suggestions:
            lines.append(f"- {s.get('label') or s.get('key')}: {s.get('proposed')} (was {s.get('current')})")
    return "\n".join(line for line in lines if line is not None).strip()[:MAX_ANALYSIS_CHARS]


def validate_apply_changes(
    changes: list[dict[str, Any]],
    *,
    config: dict[str, Any],
    device_id: str | None,
    live_devices: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """Validate client-submitted setting changes strictly against the whitelist."""
    if not isinstance(changes, list) or not changes:
        raise ValueError("At least one setting change must be provided")

    bridge_updates: dict[str, Any] = {}
    device_updates: dict[str, Any] = {}
    restart_needed = False
    target_player = _find_player_config(config, device_id, live_devices) if device_id else None

    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Each change must be an object")
        scope = str(change.get("scope") or "").strip()
        key = str(change.get("key") or "").strip()
        spec = _setting_spec(scope, key)
        if spec is None:
            raise ValueError(f"Setting '{scope}.{key}' is not allowed in troubleshoot apply")
        if scope == "device":
            if not device_id:
                raise ValueError("device_id is required when applying device settings")
            if target_player is None:
                raise ValueError(f"Unknown device_id '{device_id}'")
        value = _coerce_setting_value(spec, change.get("value"))
        if value is None:
            raise ValueError(f"Invalid value for setting '{key}'")
        if scope == "bridge":
            bridge_updates[key] = value
        else:
            device_updates[key] = value
        if spec.requires_restart:
            restart_needed = True

    return bridge_updates, device_updates, restart_needed
