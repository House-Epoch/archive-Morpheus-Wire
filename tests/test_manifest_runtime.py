from __future__ import annotations

import json

from pipeline import manifest_runtime


def _context(tmp_path, *, warnings: list[str] | None = None, oks: list[str] | None = None):
    return manifest_runtime.ManifestRuntimeContext(
        manifest_path=tmp_path / "project_manifest.json",
        project_dir=tmp_path,
        log_warn=(warnings if warnings is not None else []).append,
        log_ok=(oks if oks is not None else []).append,
    )


def test_advance_phase_clears_stale_block_state(monkeypatch, tmp_path):
    sync_reasons: list[str] = []
    monkeypatch.setattr(
        manifest_runtime,
        "_schedule_manifest_sync",
        lambda context, *, reason, debug_message: sync_reasons.append(reason),
    )
    context = _context(tmp_path, oks=[])
    context.manifest_path.write_text(json.dumps({
        "version": 3,
        "phases": {
            "phase_2": {
                "status": "blocked",
                "blockedReason": "old",
                "blockedAt": "yesterday",
                "blockedDetails": {"issue": "old"},
            }
        },
    }))

    manifest = manifest_runtime.advance_phase(2, 3, False, context=context)

    assert manifest["version"] == 4
    assert manifest["status"] == "phase_2_complete"
    assert manifest["phases"]["phase_2"]["status"] == "complete"
    assert "blockedReason" not in manifest["phases"]["phase_2"]
    assert manifest["phases"]["phase_3"]["status"] == "ready"
    assert sync_reasons == ["phase_2_complete"]


def test_block_phase_records_terminal_block(monkeypatch, tmp_path):
    sync_reasons: list[str] = []
    warnings: list[str] = []
    monkeypatch.setattr(
        manifest_runtime,
        "_schedule_manifest_sync",
        lambda context, *, reason, debug_message: sync_reasons.append(reason),
    )
    context = _context(tmp_path, warnings=warnings)
    context.manifest_path.write_text(json.dumps({
        "version": 1,
        "phases": {"phase_4": {"status": "ready", "completedAt": "stale"}},
    }))

    manifest = manifest_runtime.block_phase(
        4,
        "reference_assets_incomplete",
        {"missing": ["cast_a"]},
        False,
        context=context,
    )

    phase = manifest["phases"]["phase_4"]
    assert manifest["version"] == 2
    assert manifest["status"] == "phase_4_blocked"
    assert phase["status"] == "blocked"
    assert phase["blockedReason"] == "reference_assets_incomplete"
    assert phase["blockedDetails"] == {"missing": ["cast_a"]}
    assert "completedAt" not in phase
    assert sync_reasons == ["phase_4_blocked"]
    assert warnings == ["Phase 4 blocked: reference_assets_incomplete"]


def test_mark_project_complete_updates_legacy_and_nested_export_fields(monkeypatch, tmp_path):
    sync_reasons: list[str] = []
    monkeypatch.setattr(
        manifest_runtime,
        "_schedule_manifest_sync",
        lambda context, *, reason, debug_message: sync_reasons.append(reason),
    )
    monkeypatch.setattr("persistence.get_assets_persistence", lambda: None)
    context = _context(tmp_path)
    context.manifest_path.write_text(json.dumps({"version": 9, "phases": {}}))

    manifest_runtime.mark_project_complete(
        export_path="exports/final.mp4",
        export_duration=12.345,
        export_size_bytes=7 * 1024 * 1024,
        export_codec="h264",
        export_resolution="1920x1080",
        context=context,
    )

    manifest = json.loads(context.manifest_path.read_text())
    assert manifest["version"] == 10
    assert manifest["status"] == "complete"
    assert manifest["exportPath"] == "exports/final.mp4"
    assert manifest["project"]["exportDuration"] == 12.35
    assert manifest["project"]["exportFileSize"] == "7MB"
    assert manifest["phases"]["phase_7"]["status"] == "complete"
    assert sync_reasons == ["project_complete"]
