"""Unit tests for per-token MCP capability profiles and discovery token rotation."""

from __future__ import annotations

import json

import pytest

from sendspin_bridge.services.diagnostics import auth_tokens


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    import sendspin_bridge.config as config

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    (tmp_path / "config.json").write_text(json.dumps({}))


def test_legacy_v2_token_defaults_to_disabled_mcp_profile(tmp_path):
    plain, rec = auth_tokens.issue_token("legacy-ha")
    assert rec.mcp_profile == "disabled"
    assert rec.to_public_dict()["mcp_profile"] == "disabled"

    # Simulate pre-existing stored record lacking mcp_profile
    cfg = json.loads((tmp_path / "config.json").read_text())
    del cfg["AUTH_TOKENS"][0]["mcp_profile"]
    (tmp_path / "config.json").write_text(json.dumps(cfg))

    listed = auth_tokens.list_tokens()
    assert len(listed) == 1
    assert listed[0].mcp_profile == "disabled"

    matched = auth_tokens.find_matching_token(plain)
    assert matched is not None
    assert matched.mcp_profile == "disabled"


def test_issue_update_rotate_and_revoke_mcp_tokens():
    plain1, rec1 = auth_tokens.issue_token("claude", mcp_profile="read_only")
    assert rec1.mcp_profile == "read_only"

    matched = auth_tokens.find_matching_token(plain1)
    assert matched is not None
    assert matched.mcp_profile == "read_only"

    updated = auth_tokens.update_token_mcp_profile(rec1.id, "troubleshoot")
    assert updated is not None
    assert updated.mcp_profile == "troubleshoot"
    assert auth_tokens.find_matching_token(plain1).mcp_profile == "troubleshoot"  # type: ignore[union-attr]

    assert auth_tokens.update_token_mcp_profile("nonexistent", "control") is None

    with pytest.raises(ValueError, match="Unsupported MCP profile"):
        auth_tokens.issue_token("bad", mcp_profile="superuser")

    # rotate_labeled_token replaces prior token with same label while keeping unrelated tokens
    disc_plain1, disc_rec1 = auth_tokens.rotate_labeled_token("ha-mcp-discovery", mcp_profile="control")
    disc_plain2, disc_rec2 = auth_tokens.rotate_labeled_token("ha-mcp-discovery", mcp_profile="troubleshoot")
    assert disc_rec2.id != disc_rec1.id
    assert disc_rec2.mcp_profile == "troubleshoot"
    assert auth_tokens.find_matching_token(disc_plain1) is None
    assert auth_tokens.find_matching_token(disc_plain2) is not None
    assert auth_tokens.find_matching_token(plain1) is not None

    removed = auth_tokens.revoke_tokens_by_label("ha-mcp-discovery")
    assert removed == 1
    assert auth_tokens.find_matching_token(disc_plain2) is None
    assert len(auth_tokens.list_tokens()) == 1
