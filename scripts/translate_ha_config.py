#!/usr/bin/env python3
"""Translate /data/options.json (HA Supervisor) to /data/config.json.

Called by entrypoint.sh when running as a Home Assistant addon.
Produces a config.json that the Python application reads uniformly,
regardless of whether it runs as a Docker container or HA addon.

All field types are validated and coerced here so the rest of the app
can trust the types it receives from config.json.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


def _load_config_helpers() -> Callable[[], str]:
    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from sendspin_bridge.config import CONFIG_SCHEMA_VERSION
    from sendspin_bridge.services.ha.ha_addon import get_self_delivery_channel

    globals()["CONFIG_SCHEMA_VERSION"] = CONFIG_SCHEMA_VERSION
    return get_self_delivery_channel


get_self_delivery_channel = _load_config_helpers()
CONFIG_SCHEMA_VERSION = globals()["CONFIG_SCHEMA_VERSION"]

logger = logging.getLogger(__name__)

OPTIONS_FILE = os.getenv("SENDSPIN_HA_OPTIONS_FILE", "/data/options.json")
CONFIG_FILE = os.getenv("SENDSPIN_HA_CONFIG_FILE", "/data/config.json")


def _mac_to_hci(mac: str) -> str:
    """Return hciN interface name for a BT adapter MAC using sysfs, or empty string.

    Thin wrapper over :func:`services.bluetooth.resolve_hci_for_mac` to keep
    a single sysfs-walking implementation.  Imported lazily so the script
    keeps working when invoked outside the bridge runtime.
    """
    try:
        from sendspin_bridge.services.bluetooth import resolve_hci_for_mac
    except Exception as exc:
        logger.debug("sysfs adapter lookup helper import failed: %s", exc)
        return ""
    return resolve_hci_for_mac(mac)


def _detect_adapters() -> list[dict]:
    """Return list of {id, mac, name} dicts for detected BT controllers."""
    detected: list[dict] = []
    try:
        out = subprocess.check_output(["bluetoothctl", "list"], stderr=subprocess.DEVNULL, timeout=5).decode()
        for line in out.strip().splitlines():
            m = re.search(r"Controller\s+([0-9A-Fa-f:]{17})\s+(.*?)(\s+\[default\])?$", line)
            if m:
                mac = m.group(1)
                hci_name = _mac_to_hci(mac) or f"hci{len(detected)}"
                detected.append(
                    {
                        "id": hci_name,
                        "mac": mac,
                        "name": m.group(2).strip() or hci_name,
                    }
                )
    except Exception as exc:
        logger.debug("detect adapters via bluetoothctl failed: %s", exc)
    return detected


def _merge_adapters(detected: list[dict], raw_adapters: list[dict]) -> list[dict]:
    """Merge user-supplied adapter options with detected hardware adapters."""

    def _mac_key(a: dict) -> str | None:
        mac = a.get("mac")
        return mac.upper() if isinstance(mac, str) and mac else None

    # Key by UPPER(mac) so a user option whose MAC differs only in case still
    # matches the detected adapter (else it's dropped AND appended as a dupe).
    existing_macs = {key: a for a in detected if (key := _mac_key(a))}
    existing_ids = {a["id"]: a for a in detected if a.get("id")}
    for a in raw_adapters:
        opt_name = (a.get("name") or "").strip()
        opt_class = (a.get("device_class") or "").strip()
        mac_key = _mac_key(a)
        if mac_key and mac_key in existing_macs:
            if opt_name:
                existing_macs[mac_key]["name"] = opt_name
            if opt_class:
                existing_macs[mac_key]["device_class"] = opt_class
        elif a.get("id") and a["id"] in existing_ids:
            if opt_name:
                existing_ids[a["id"]]["name"] = opt_name
            if opt_class:
                existing_ids[a["id"]]["device_class"] = opt_class
        elif mac_key and mac_key not in existing_macs:
            entry = {"id": a.get("id", ""), "mac": a["mac"], "name": opt_name or a.get("id", "")}
            if opt_class:
                entry["device_class"] = opt_class
            detected.append(entry)
            existing_macs[mac_key] = entry
        elif a.get("id") and a["id"] not in existing_ids:
            entry = {"id": a["id"], "mac": a.get("mac", ""), "name": opt_name or a["id"]}
            if opt_class:
                entry["device_class"] = opt_class
            detected.append(entry)
    return detected


def _int_opt(opts: dict, key: str, default: int) -> int:
    """Return opts[key] as int, falling back to *default* only when absent/None."""
    v = opts.get(key)
    return int(v) if v is not None else default


def _optional_int_opt(opts: dict, key: str) -> int | None:
    """Return opts[key] as int, or None when absent/blank."""
    v = opts.get(key)
    if v in (None, ""):
        return None
    return int(v)


def _translate_ha_integration(block: dict) -> dict:
    """Re-nest the flat ``ha_integration`` addon options into the structured
    bridge config shape (``HA_INTEGRATION.mqtt.*``, ``HA_INTEGRATION.rest.*``)."""
    if not isinstance(block, dict):
        block = {}
    return {
        "enabled": bool(block.get("enabled", False)),
        "mode": str(block.get("mode") or "off"),
        "mqtt": {
            "broker": str(block.get("mqtt_broker") or "auto"),
            "port": int(block.get("mqtt_port") or 1883),
            "username": str(block.get("mqtt_username") or ""),
            "password": str(block.get("mqtt_password") or ""),
            "discovery_prefix": str(block.get("mqtt_discovery_prefix") or "homeassistant"),
            "tls": bool(block.get("mqtt_tls", False)),
            "client_id": str(block.get("mqtt_client_id") or ""),
        },
        "rest": {
            "advertise_mdns": bool(block.get("advertise_mdns", True)),
            "supervisor_pair": bool(block.get("supervisor_pair", True)),
        },
    }


_DROPPED_LEGACY_KEYS = frozenset(
    {
        "EXPERIMENTAL_PAIR_JUST_WORKS",
        "ALLOW_HFP_PROFILE",
        "MA_WEBSOCKET_MONITOR",
        "VOLUME_VIA_MA",
        "MUTE_VIA_MA",
        "SMOOTH_RESTART",
    }
)


def main() -> None:
    if not os.path.exists(OPTIONS_FILE):
        print(f"[translate_ha_config] {OPTIONS_FILE} not found — nothing to do")
        sys.exit(0)

    with open(OPTIONS_FILE) as f:
        opts: dict = json.load(f)

    tz: str = (opts.get("tz") or "").strip() or os.environ.get("TZ", "") or "UTC"

    # Previous config.json (best effort: a missing / malformed file is fine).
    # Start from a deep copy of *existing* so any Web UI setting outside the
    # minimal HA add-on bootstrap options survives every restart untouched.
    from sendspin_bridge.config.model import new_install_settings

    existing: dict = {}
    try:
        with open(CONFIG_FILE) as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            existing = loaded
    except FileNotFoundError:
        existing = new_install_settings()
    except Exception as exc:
        logger.warning("Skipping preservation of existing config settings: %s", exc)

    config: dict = copy.deepcopy(existing)
    for dropped_key in _DROPPED_LEGACY_KEYS:
        config.pop(dropped_key, None)

    detected = _detect_adapters()
    existing_adapters = [dict(a) for a in (existing.get("BLUETOOTH_ADAPTERS") or []) if isinstance(a, dict)]
    adapters = _merge_adapters(detected, existing_adapters)
    raw_adapters: list[dict] = opts.get("bluetooth_adapters", []) or []
    if raw_adapters:
        adapters = _merge_adapters(adapters, raw_adapters)

    # Minimal HA add-on bootstrap options owned by ha-addon/config.yaml:
    config["CONFIG_SCHEMA_VERSION"] = CONFIG_SCHEMA_VERSION
    config["SENDSPIN_SERVER"] = str(opts.get("sendspin_server") or "auto")
    config["SENDSPIN_PORT"] = _int_opt(opts, "sendspin_port", 8927)
    config["BRIDGE_NAME"] = str(opts.get("bridge_name") or "")
    config["TZ"] = tz
    config["LOG_LEVEL"] = (opts.get("log_level") or "info").upper()
    config["WEB_PORT"] = None
    config["UPDATE_CHANNEL"] = get_self_delivery_channel()
    config["BLUETOOTH_ADAPTERS"] = adapters

    base_listen = _optional_int_opt(opts, "base_listen_port")
    if base_listen is not None:
        config["BASE_LISTEN_PORT"] = base_listen
    elif "BASE_LISTEN_PORT" in existing and existing["BASE_LISTEN_PORT"] not in (None, ""):
        try:
            config["BASE_LISTEN_PORT"] = int(existing["BASE_LISTEN_PORT"])
        except (TypeError, ValueError):
            config["BASE_LISTEN_PORT"] = None
    else:
        config["BASE_LISTEN_PORT"] = None

    # Bootstrap defaults for settings that have moved to the Web UI (only set
    # when absent from existing config.json so operator edits always survive).
    config.setdefault("SENDSPIN_PAIRING", False)
    config.setdefault("SENDSPIN_OWN_SERVER_ONLY", True)
    config.setdefault("COMPENSATE_OUTPUT_LATENCY", True)
    config.setdefault("PLAYOUT_DIAG", False)
    if "HA_AREA_NAME_ASSIST_ENABLED" not in config:
        config["HA_AREA_NAME_ASSIST_ENABLED"] = bool(opts.get("ha_area_name_assist_enabled", True))
    if "BT_MAX_RECONNECT_FAILS" not in config:
        config["BT_MAX_RECONNECT_FAILS"] = _int_opt(opts, "bt_max_reconnect_fails", 0)
    if "HA_INTEGRATION" not in config:
        config["HA_INTEGRATION"] = _translate_ha_integration(opts.get("ha_integration") or {})

    # Optional legacy override if an un-upgraded options.json still passes it.
    if "sendspin_source" in opts:
        config["SENDSPIN_SOURCE"] = bool(opts["sendspin_source"])

    # Speakers: once config.json holds v6 ``players`` it is the only source of
    # truth and any legacy ``bluetooth_devices`` option is ignored.  Otherwise
    # (first start after upgrade / fresh install) hand the legacy list to the
    # bridge, whose load_config() migrates it into ``players``.
    existing_players = existing.get("players") if isinstance(existing.get("players"), list) else None
    options_devices = list(opts.get("bluetooth_devices") or [])
    if existing_players is not None:
        config["players"] = existing_players
        config["PLAYER_STATE"] = existing.get("PLAYER_STATE") or {}
        config.pop("BLUETOOTH_DEVICES", None)
        if options_devices:
            print(
                "[translate_ha_config] bluetooth_devices in the add-on options is ignored: "
                "speakers are managed in the bridge's web interface"
            )
    else:
        legacy_devices = existing.get("BLUETOOTH_DEVICES")
        if not options_devices and isinstance(legacy_devices, list):
            # The add-on schema no longer has ``bluetooth_devices`` and the
            # Supervisor strips unknown options, so on the first start after the
            # upgrade options.json carries no list.  Keep the v5 speakers; the
            # bridge's load_config() migrates them into ``players``.
            options_devices = copy.deepcopy(legacy_devices)
        config["BLUETOOTH_DEVICES"] = options_devices

    # Normalize: devices without explicit 'enabled' field default to True
    for dev in config.get("BLUETOOTH_DEVICES", []):
        if isinstance(dev, dict):
            dev.setdefault("enabled", True)
            raw_delay = dev.get("static_delay_ms")
            if raw_delay is not None:
                try:
                    normalized_delay = int(float(raw_delay))
                except (TypeError, ValueError):
                    normalized_delay = 0
                dev["static_delay_ms"] = max(0, min(5000, normalized_delay))

    # Preserve v5 per-device web UI settings when merging a legacy
    # options.json device list over an existing v5 config.json.
    try:
        existing_devs = {
            d["mac"].strip().upper(): d
            for d in existing.get("BLUETOOTH_DEVICES", [])
            if isinstance(d, dict) and isinstance(d.get("mac"), str) and d["mac"].strip()
        }
        for dev in config.get("BLUETOOTH_DEVICES", []):
            raw_mac = dev.get("mac") if isinstance(dev, dict) else None
            mac = raw_mac.strip().upper() if isinstance(raw_mac, str) else None
            if mac and mac in existing_devs:
                for field in (
                    "keepalive_silence",
                    "keepalive_interval",
                    "room_id",
                    "room_name",
                    "idle_disconnect_minutes",
                    "idle_mode",
                    "warm_hold_seconds",
                    "power_save_delay_minutes",
                    "playout_sync_enabled",
                    "static_delay_ms",
                    "released",
                ):
                    if field not in dev and field in existing_devs[mac]:
                        dev[field] = existing_devs[mac][field]
    except Exception as exc:
        logger.warning("Skipping preservation of existing v5 device settings: %s", exc)

    # Write atomically so an interrupted run (power loss / OOM kill) can't leave
    # a truncated config.json that fails to parse on the next startup.
    tmp_path = f"{CONFIG_FILE}.tmp"
    with open(tmp_path, "w") as f:
        json.dump(config, f, indent=2)
    os.replace(tmp_path, CONFIG_FILE)

    print(
        f"[translate_ha_config] Generated {CONFIG_FILE} with "
        f"{len(config.get('players') or config.get('BLUETOOTH_DEVICES') or [])} device(s), "
        f"TZ={config['TZ']}, "
        f"{len(config['BLUETOOTH_ADAPTERS'])} adapter(s)"
    )


if __name__ == "__main__":
    main()
