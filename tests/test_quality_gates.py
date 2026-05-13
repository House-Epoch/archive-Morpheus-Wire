from __future__ import annotations

import json
from pathlib import Path

from pipeline import legacy_runner
from pipeline.quality_gates import quality_gate_phase_4, quality_gate_phase_6


def test_phase4_quality_gate_reports_missing_reference_artifacts(tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"cast": [{"id": "cast_a", "role": "protagonist"}]}),
        encoding="utf-8",
    )

    issues = quality_gate_phase_4(tmp_path)

    assert "0 composites but 1 non-voice cast members" in issues
    assert "No location images generated" in issues
    assert "Project cover image not generated" in issues


def test_phase6_quality_gate_accepts_manifest_declared_clip_paths(tmp_path: Path) -> None:
    clip_path = tmp_path / "clips" / "custom.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"0" * 12000)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text("{}", encoding="utf-8")
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"frames": [{"frameId": "f_001", "videoPath": str(clip_path)}]}),
        encoding="utf-8",
    )

    assert quality_gate_phase_6(tmp_path) == []
    assert legacy_runner.quality_gate_phase_6(tmp_path) == []
