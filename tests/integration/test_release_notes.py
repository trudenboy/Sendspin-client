from __future__ import annotations

import textwrap

import pytest

from scripts.release_notes import (
    build_release_notes,
    extract_changelog_range,
    extract_changelog_section,
    resolve_previous_tag,
)


def test_extract_changelog_section_returns_requested_version_only():
    changelog = """
## [Unreleased]

## [2.40.6] - 2026-03-18

### Fixed
- Filled GitHub release notes from CHANGELOG.md

## [2.40.5] - 2026-03-18

### Added
- Previous release
""".strip()

    section = extract_changelog_section(changelog, "2.40.6")

    assert "### Fixed" in section
    assert "Filled GitHub release notes from CHANGELOG.md" in section
    assert "Previous release" not in section


def test_build_release_notes_includes_full_change_range_before_curated_highlights():
    body = build_release_notes(
        "2.40.6",
        textwrap.dedent(
            """
            ## [2.40.6-rc.1] - 2026-03-18

            ### Added
            - RC user-facing summary

            ## [2.40.6] - 2026-03-18

            ### Changed
            - Stable wrap-up

            ## [2.40.5] - 2026-03-17

            ### Added
            - Previous stable release
             """
        ).strip(),
        previous_tag="v2.40.5",
        compare_url="https://github.com/example/repo/compare/v2.40.5...v2.40.6",
    )

    assert "## Cumulative changes since `v2.40.5`" in body
    assert "### Added" in body
    assert "RC user-facing summary" in body
    assert "### Changed" in body
    assert "Stable wrap-up" in body
    assert "Previous stable release" not in body
    assert "### 2.40.6-rc.1" not in body
    assert "Commits in range" not in body
    assert "**Full Changelog**: https://github.com/example/repo/compare/v2.40.5...v2.40.6" in body


def test_build_release_notes_falls_back_to_generated_notes_when_changelog_missing():
    body = build_release_notes("2.40.6", "## [Unreleased]", "## What's Changed\n* Add fallback body")

    assert body.startswith("## What's Changed")
    assert "## What's Changed" in body


def test_build_release_notes_deduplicates_near_duplicate_cumulative_bullets():
    body = build_release_notes(
        "2.40.6",
        textwrap.dedent(
            """
            ## [2.40.6] - 2026-03-18

            ### Added
            - Diagnostics recovery tooling now includes a deeper retained recovery timeline with advanced severity, scope, source, and window filters for power-user trace review.

            ## [2.40.6-rc.1] - 2026-03-18

            ### Added
            - Diagnostics recovery timeline now retains a deeper event window and exposes advanced severity, scope, source, and window filters for power-user trace review.
            """
        ).strip(),
        previous_tag="v2.40.5",
    )

    assert body.count("power-user trace review") == 1


def test_extract_changelog_range_aggregates_entries_since_previous_stable():
    section = extract_changelog_range(
        textwrap.dedent(
            """
            ## [Unreleased]

            ## [2.40.6] - 2026-03-18

            ### Changed
            - Stable wrap-up

            ## [2.40.6-rc.1] - 2026-03-18

            ### Added
            - RC user-facing summary

            ## [2.40.5] - 2026-03-17

            ### Added
            - Previous stable release
            """
        ).strip(),
        "2.40.6",
        "v2.40.5",
    )

    assert "### Changed" in section
    assert "### Added" in section
    assert "### 2.40.6" not in section
    assert "### 2.40.6-rc.1" not in section
    assert "Previous stable release" not in section


def test_build_release_notes_rejects_empty_result():
    with pytest.raises(ValueError, match="Could not build release notes"):
        build_release_notes("2.40.6", "## [Unreleased]", "")


def test_resolve_previous_tag_handles_rc_beta_and_cross_channel_tags():
    tags = [
        "vue-dist-v3.5.0-beta.1",
        "v3.3.1-beta.7",
        "v3.4.0-rc.1",
        "v3.4.0-rc.2",
        "v3.5.0-beta.1",
        "v3.5.0-beta.2",
        "v2.77.1",
    ]
    assert resolve_previous_tag("3.4.0-rc.2", tags) == "v3.4.0-rc.1"
    assert resolve_previous_tag("3.4.0-rc.1", tags) == "v3.3.1-beta.7"
    assert resolve_previous_tag("3.5.0-beta.1", tags) == "v3.4.0-rc.2"
    assert resolve_previous_tag("3.5.0-beta.2", tags) == "v3.5.0-beta.1"
    assert resolve_previous_tag("3.4.0-rc.2", tags, stable_only=True) == "v2.77.1"
    assert resolve_previous_tag("2.0.0", tags) == ""


def test_build_release_notes_composes_rc_and_beta_changelog_entries():
    changelog = textwrap.dedent(
        """
        ## [3.5.0-beta.1] - 2026-12-17

        ### Changed
        - Opened the beta channel for Music Assistant 2.12 features.

        ## [3.4.0-rc.2] - 2026-12-17

        ### Fixed
        - Recovery checklist recognizes active Sendspin transports.

        ## [3.4.0-rc.1] - 2026-12-17

        ### Added
        - Added 11-language support.
        """
    ).strip()

    rc_body = build_release_notes(
        "3.4.0-rc.2",
        changelog,
        previous_tag="v3.4.0-rc.1",
        compare_url="https://github.com/example/repo/compare/v3.4.0-rc.1...v3.4.0-rc.2",
    )
    assert "## Cumulative changes since `v3.4.0-rc.1`" in rc_body
    assert "Recovery checklist recognizes active Sendspin transports." in rc_body
    assert "Added 11-language support." not in rc_body
    assert "**Full Changelog**: https://github.com/example/repo/compare/v3.4.0-rc.1...v3.4.0-rc.2" in rc_body

    beta_body = build_release_notes(
        "3.5.0-beta.1",
        changelog,
        previous_tag="v3.4.0-rc.1",
        compare_url="https://github.com/example/repo/compare/v3.4.0-rc.1...v3.5.0-beta.1",
    )
    assert "## Cumulative changes since `v3.4.0-rc.1`" in beta_body
    assert "Opened the beta channel for Music Assistant 2.12 features." in beta_body
    assert "Added 11-language support." not in beta_body
