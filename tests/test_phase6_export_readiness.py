from __future__ import annotations

import json
from pathlib import Path

from pipeline.quality_gates import quality_gate_phase_6
from web.workspace_api import phase_completion_state


def _write_bytes(path: Path, size: int = 12_000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"0" * size)


def test_phase6_quality_gate_accepts_declared_bundle_clip(tmp_path):
    bundle_rel = "video/clips/bundles/vpb_001.mp4"
    manifest = {
        "frames": [
            {"frameId": "f_001", "videoPath": bundle_rel},
            {"frameId": "f_002", "videoPath": bundle_rel},
            {"frameId": "f_003", "videoPath": "video/clips/f_003.mp4"},
        ],
    }
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    (tmp_path / "video" / "prompts").mkdir(parents=True, exist_ok=True)
    for frame_id in ("f_001", "f_002", "f_003"):
        (tmp_path / "video" / "prompts" / f"{frame_id}_video.json").write_text(
            "{}",
            encoding="utf-8",
        )
    _write_bytes(tmp_path / bundle_rel)
    _write_bytes(tmp_path / "video/clips/f_003.mp4")
    (tmp_path / "video/transitions").mkdir(parents=True, exist_ok=True)
    (tmp_path / "video/transitions/manifest.json").write_text(
        json.dumps(
            {
                "transitions": [
                    {"pairId": "f_001__f_002", "status": "skipped_failed", "attemptCount": 3},
                    {"pairId": "f_002__f_003", "status": "skipped_failed", "attemptCount": 3},
                ]
            }
        ),
        encoding="utf-8",
    )

    assert quality_gate_phase_6(tmp_path) == []


def test_phase6_quality_gate_rejects_tiny_declared_clip(tmp_path):
    manifest = {
        "frames": [
            {"frameId": "f_001", "videoPath": "video/clips/f_001.mp4"},
        ],
    }
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    (tmp_path / "video" / "prompts").mkdir(parents=True, exist_ok=True)
    (tmp_path / "video" / "prompts" / "f_001_video.json").write_text("{}", encoding="utf-8")
    _write_bytes(tmp_path / "video/clips/f_001.mp4", size=399)

    issues = quality_gate_phase_6(tmp_path)

    assert issues == ["Clip f_001.mp4 is only 399 bytes — may be corrupt"]


def test_phase_completion_state_reads_nested_project_export_path(tmp_path):
    export_rel = "video/export/project_demo_final.mp4"
    manifest = {
        "project": {"exportPath": export_rel},
        "phases": {"phase_7": {"status": "ready"}},
        "frames": [],
    }
    _write_bytes(tmp_path / export_rel)

    assert phase_completion_state(tmp_path, manifest)[7] is True
