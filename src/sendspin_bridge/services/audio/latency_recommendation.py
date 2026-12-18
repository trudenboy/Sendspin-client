"""Pure latency recommendation model.

The model is pure and never mutates configuration.  Callers keep observed
transport delay, configured correction, and acoustic calibration separate;
new-device registration may consume one result as a one-time starting value.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from sendspin_bridge.config.players import normalize_mac, resolve_delay_profile

AVDTP_SHIFT_THRESHOLD_MS = 20.0
AIR_OFFSET_SHIFT_THRESHOLD_MS = 10.0

_CALIBRATED_SOURCES = frozenset(
    {
        "delay_profile",
        "group_sync",
        "manual",
        "manual_calibration",
        "microphone_calibration",
        "music_assistant",
        "recommendation",
    }
)

_CODEC_FALLBACK_MS = {
    "sbc": 125,
    "aac": 125,
    "aptx": 125,
    "ldac": 125,
    "aptx_ll": 40,
    "aptx-ll": 40,
    "faststream": 40,
    "lc3": 20,
}


@dataclass(frozen=True, slots=True)
class LatencyRecommendation:
    value_ms: int | None
    source: str
    confidence: str
    explanation: str
    requires_confirmation: bool = True
    observed_bt_delay_ms: float | None = None
    backend_adjustment_ms: float | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_latency_recommendation(
    *,
    reported_bt_delay_ms: float | None,
    codec_name: str | None,
    calibrated_delay_ms: float | None = None,
    calibration_source: str | None = None,
    current_delay_ms: float | None = None,
    current_source: str | None = None,
    grouped: bool = False,
    group_membership_known: bool = True,
) -> LatencyRecommendation:
    """Return the best available recommendation without mutating settings."""
    protected = current_source in {
        "manual",
        "recommendation",
        "music_assistant",
        "group_sync",
        "microphone_calibration",
        "manual_calibration",
    }
    if current_delay_ms not in (None, 0) and current_source not in {
        "auto_pending",
        "bluez_delay_report",
        "codec_fallback",
    }:
        protected = True
    if protected or grouped or not group_membership_known:
        reason = "group_relative" if grouped else "already_tuned" if protected else "group_unknown"
        return LatencyRecommendation(
            value_ms=None,
            source=reason,
            confidence="none",
            explanation=(
                "Wait for Music Assistant to report group membership before using an absolute delay."
                if reason == "group_unknown"
                else "Keep the current group or manual compensation; an absolute report would compensate twice."
            ),
            observed_bt_delay_ms=reported_bt_delay_ms,
        )
    if calibrated_delay_ms is not None:
        value = max(0, min(5000, round(calibrated_delay_ms)))
        src = calibration_source or "manual_calibration"
        explanation = (
            "Cached delay profile for this Bluetooth codec and adapter."
            if src == "delay_profile"
            else "Previously confirmed calibration for this device."
        )
        return LatencyRecommendation(
            value_ms=value,
            source=src,
            confidence="high",
            explanation=explanation,
            observed_bt_delay_ms=reported_bt_delay_ms,
        )
    if reported_bt_delay_ms is not None:
        value = max(0, min(5000, round(reported_bt_delay_ms)))
        return LatencyRecommendation(
            value_ms=value,
            source="bluez_delay_report",
            confidence="medium",
            explanation="Delay reported by the Bluetooth speaker through AVDTP.",
            observed_bt_delay_ms=reported_bt_delay_ms,
        )
    normalized_codec = str(codec_name or "").strip().lower().replace(" ", "_")
    fallback = _CODEC_FALLBACK_MS.get(normalized_codec)
    if fallback is not None:
        return LatencyRecommendation(
            value_ms=fallback,
            source="codec_fallback",
            confidence="low",
            explanation=f"Approximate starting point for the {normalized_codec} codec.",
        )
    return LatencyRecommendation(
        value_ms=None,
        source="unavailable",
        confidence="none",
        explanation="No speaker report or trustworthy codec fallback is available.",
    )


def _norm_codec(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower().replace(" ", "_")
    return cleaned or None


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    num = float(value)
    return num if math.isfinite(num) else None


def detect_delay_profile_mismatch(
    *,
    calibrated_delay_ms: float | None,
    calibrated_source: str | None,
    calibrated_profile: Mapping[str, Any] | None = None,
    calibrated_codec: str | None = None,
    calibrated_adapter: str | None = None,
    calibrated_avdtp_ms: float | None = None,
    calibrated_air_sensor_active: bool | None = None,
    calibrated_air_host_offset_ms: float | None = None,
    active_codec: str | None = None,
    active_rate: int | None = None,
    active_adapter: str | None = None,
    active_avdtp_ms: float | None = None,
    active_air_sensor_active: bool | None = None,
    active_air_host_offset_ms: float | None = None,
    delay_profiles: Mapping[str, Mapping[str, Any]] | None = None,
    is_grouped: bool = False,
) -> dict[str, Any] | None:
    """Detect when live Bluetooth transport conditions diverged from the calibrated path."""
    if calibrated_delay_ms is None or calibrated_source not in _CALIBRATED_SOURCES:
        return None

    profile = calibrated_profile if isinstance(calibrated_profile, Mapping) else {}
    cal_codec = _norm_codec(calibrated_codec if calibrated_codec is not None else profile.get("codec"))
    act_codec = _norm_codec(active_codec)
    cal_adapter = normalize_mac(calibrated_adapter if calibrated_adapter is not None else profile.get("adapter"))
    act_adapter = normalize_mac(active_adapter)
    cal_avdtp = _finite_float(
        calibrated_avdtp_ms if calibrated_avdtp_ms is not None else profile.get("avdtp_reported_ms")
    )
    act_avdtp = _finite_float(active_avdtp_ms)
    if calibrated_air_sensor_active is not None:
        cal_air_active: bool | None = bool(calibrated_air_sensor_active)
    elif "air_sensor_active" in profile:
        cal_air_active = bool(profile["air_sensor_active"])
    else:
        cal_air_active = None
    cal_air_offset = _finite_float(
        calibrated_air_host_offset_ms
        if calibrated_air_host_offset_ms is not None
        else profile.get("air_host_offset_ms")
    )
    act_air_offset = _finite_float(active_air_host_offset_ms)

    reasons: list[str] = []
    detail_parts: list[str] = []
    avdtp_delta_ms: float | None = None

    if cal_codec and act_codec and cal_codec != act_codec:
        reasons.append("codec_changed")
        detail_parts.append(f"codec {cal_codec.upper()} -> {act_codec.upper()}")

    if cal_adapter and act_adapter and cal_adapter != act_adapter:
        reasons.append("adapter_changed")
        detail_parts.append(f"adapter {cal_adapter} -> {act_adapter}")

    if cal_avdtp is not None and act_avdtp is not None:
        delta = act_avdtp - cal_avdtp
        if abs(delta) >= AVDTP_SHIFT_THRESHOLD_MS:
            reasons.append("avdtp_delay_shifted")
            avdtp_delta_ms = round(delta, 1)
            detail_parts.append(f"AVDTP {cal_avdtp:.0f} -> {act_avdtp:.0f} ms")

    if (
        cal_air_active is not None
        and active_air_sensor_active is not None
        and cal_air_active != active_air_sensor_active
    ):
        reasons.append("air_sensor_mode_changed")
        detail_parts.append("air sensor mode changed")
    elif (
        cal_air_offset is not None
        and act_air_offset is not None
        and abs(act_air_offset - cal_air_offset) >= AIR_OFFSET_SHIFT_THRESHOLD_MS
    ):
        reasons.append("air_sensor_mode_changed")
        detail_parts.append(f"air offset {cal_air_offset:.0f} -> {act_air_offset:.0f} ms")

    if not reasons:
        return None

    matching_profile_delay_ms: int | None = None
    if not is_grouped and delay_profiles and act_codec and act_adapter:
        match = resolve_delay_profile({"delay_profiles": delay_profiles}, act_codec, active_rate, act_adapter)
        if match is not None:
            matching_profile_delay_ms = round(float(match["static_delay_ms"]))

    return {
        "reasons": reasons,
        "detail": ", ".join(detail_parts),
        "calibrated_codec": cal_codec,
        "active_codec": act_codec,
        "calibrated_adapter": cal_adapter or None,
        "active_adapter": act_adapter or None,
        "avdtp_delta_ms": avdtp_delta_ms,
        "matching_profile_delay_ms": matching_profile_delay_ms,
    }
