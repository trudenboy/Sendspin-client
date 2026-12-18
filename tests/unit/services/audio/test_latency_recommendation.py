from sendspin_bridge.services.audio.latency_recommendation import build_latency_recommendation


def test_bluez_report_has_precedence_over_codec_fallback():
    result = build_latency_recommendation(reported_bt_delay_ms=187.4, codec_name="sbc")

    assert result.value_ms == 187
    assert result.source == "bluez_delay_report"
    assert result.confidence == "medium"
    assert result.requires_confirmation is True


def test_codec_fallback_is_low_confidence():
    result = build_latency_recommendation(reported_bt_delay_ms=None, codec_name="aptx_ll")

    assert result.value_ms == 40
    assert result.source == "codec_fallback"
    assert result.confidence == "low"


def test_unknown_codec_does_not_invent_recommendation():
    result = build_latency_recommendation(reported_bt_delay_ms=None, codec_name="mystery")

    assert result.value_ms is None
    assert result.source == "unavailable"


def test_manual_calibration_has_highest_precedence():
    result = build_latency_recommendation(
        reported_bt_delay_ms=125,
        codec_name="sbc",
        calibrated_delay_ms=211,
        calibration_source="microphone_calibration",
    )

    assert result.value_ms == 211
    assert result.source == "microphone_calibration"
    assert result.confidence == "high"


def test_delay_profile_recommendation_is_high_confidence():
    result = build_latency_recommendation(
        reported_bt_delay_ms=125,
        codec_name="sbc",
        calibrated_delay_ms=142,
        calibration_source="delay_profile",
    )

    assert result.value_ms == 142
    assert result.source == "delay_profile"
    assert result.confidence == "high"
    assert "Cached delay profile" in result.explanation


def test_detect_delay_profile_mismatch_reports_drift_and_matching_profile():
    from sendspin_bridge.services.audio.latency_recommendation import detect_delay_profile_mismatch

    cal_profile = {
        "static_delay_ms": 140.0,
        "codec": "sbc",
        "sample_rate": 44100,
        "adapter": "AA:BB:CC:DD:EE:01",
        "avdtp_reported_ms": 120.0,
        "air_sensor_active": True,
        "air_host_offset_ms": 15.0,
    }
    profiles = {
        "aac:48000:AA:BB:CC:DD:EE:02": {
            "static_delay_ms": 175.0,
            "codec": "aac",
            "sample_rate": 48000,
            "adapter": "AA:BB:CC:DD:EE:02",
        }
    }

    # Sub-threshold fluctuations do not trigger mismatch.
    assert (
        detect_delay_profile_mismatch(
            calibrated_delay_ms=140,
            calibrated_source="music_assistant",
            calibrated_profile=cal_profile,
            active_codec="sbc",
            active_rate=44100,
            active_adapter="AA:BB:CC:DD:EE:01",
            active_avdtp_ms=135.0,
            active_air_sensor_active=True,
            active_air_host_offset_ms=22.0,
            delay_profiles=profiles,
        )
        is None
    )

    mismatch = detect_delay_profile_mismatch(
        calibrated_delay_ms=140,
        calibrated_source="music_assistant",
        calibrated_profile=cal_profile,
        active_codec="aac",
        active_rate=48000,
        active_adapter="AA:BB:CC:DD:EE:02",
        active_avdtp_ms=160.0,
        active_air_sensor_active=False,
        active_air_host_offset_ms=None,
        delay_profiles=profiles,
    )
    assert mismatch is not None
    assert mismatch["reasons"] == [
        "codec_changed",
        "adapter_changed",
        "avdtp_delay_shifted",
        "air_sensor_mode_changed",
    ]
    assert mismatch["avdtp_delta_ms"] == 40.0
    assert mismatch["matching_profile_delay_ms"] == 175

    # Grouped players report drift reasons but suppress profile auto-apply target.
    grouped_mismatch = detect_delay_profile_mismatch(
        calibrated_delay_ms=140,
        calibrated_source="music_assistant",
        calibrated_profile=cal_profile,
        active_codec="aac",
        active_rate=48000,
        active_adapter="AA:BB:CC:DD:EE:02",
        active_avdtp_ms=160.0,
        active_air_sensor_active=False,
        delay_profiles=profiles,
        is_grouped=True,
    )
    assert grouped_mismatch is not None
    assert grouped_mismatch["matching_profile_delay_ms"] is None
