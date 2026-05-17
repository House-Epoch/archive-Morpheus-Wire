from __future__ import annotations

from pipeline.phase6_video_planning import load_rep_manifest_context


def test_load_rep_manifest_context_truncates_to_configured_limit(tmp_path) -> None:
    manifest = tmp_path / "project_manifest.json"
    manifest.write_text("abcdef", encoding="utf-8")

    assert load_rep_manifest_context(manifest, max_context_chars=3, log_warn=lambda message: None) == (
        "abc\n...[truncated 3 chars for phase-6 REP video prompt context]"
    )


def test_load_rep_manifest_context_returns_empty_for_missing_file(tmp_path) -> None:
    result = load_rep_manifest_context(
        tmp_path / "nonexistent.json",
        max_context_chars=100,
        log_warn=lambda message: None,
    )
    assert result == ""


def test_load_rep_manifest_context_returns_full_content_within_limit(tmp_path) -> None:
    manifest = tmp_path / "project_manifest.json"
    manifest.write_text("short", encoding="utf-8")

    result = load_rep_manifest_context(manifest, max_context_chars=100, log_warn=lambda message: None)
    assert result == "short"
