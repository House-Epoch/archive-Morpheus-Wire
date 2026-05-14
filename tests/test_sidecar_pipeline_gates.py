from __future__ import annotations

from pathlib import Path
from typing import Any

from web.sidecar_pipeline_gates import (
    dirty_phases_from_invalidations,
    manifest_phase_complete,
    next_pipeline_target,
    phase_blocked,
    phase_ready_for_downstream,
    phases_complete_through,
)


def _phase_complete(completed: set[int]):
    def _inner(_manifest: dict[str, Any], phase_number: int) -> bool:
        return phase_number in completed

    return _inner


def _manifest_with_complete_phases(*phases: int) -> dict[str, Any]:
    return {
        "phases": {
            f"phase_{phase_number}": {"status": "complete"}
            for phase_number in phases
        }
    }


def test_manifest_phase_helpers() -> None:
    manifest = {
        "phases": {
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "blocked"},
        }
    }

    assert manifest_phase_complete(manifest, 1)
    assert not manifest_phase_complete(manifest, 2)
    assert phase_blocked(manifest, 2)
    assert dirty_phases_from_invalidations({"phase_4": {}, "other": {}, "phase_x": {}}) == {4}
    assert phase_ready_for_downstream(manifest, 1, phase_complete=_phase_complete({1}))
    assert not phase_ready_for_downstream(manifest, 1, phase_complete=_phase_complete(set()))
    assert phases_complete_through(manifest, 2, phase_complete=_phase_complete({0, 1, 2}))


def test_next_pipeline_target_respects_blocked_phase(tmp_path: Path) -> None:
    manifest = {"phases": {"phase_2": {"status": "blocked"}}}

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"skeletonApprovedAt": "now"},
        phase_complete=_phase_complete({1}),
    ) is None


def test_next_pipeline_target_starts_skeleton_when_no_skeleton_exists(tmp_path: Path) -> None:
    assert next_pipeline_target(
        tmp_path,
        _manifest_with_complete_phases(),
        {},
        phase_complete=_phase_complete(set()),
    ) == ("skeleton_generation", 1)


def test_next_pipeline_target_waits_for_skeleton_approval(tmp_path: Path) -> None:
    skeleton = tmp_path / "creative_output" / "outline_skeleton.md"
    skeleton.parent.mkdir(parents=True)
    skeleton.write_text("outline", encoding="utf-8")

    assert next_pipeline_target(
        tmp_path,
        _manifest_with_complete_phases(),
        {},
        phase_complete=_phase_complete(set()),
    ) is None
    assert next_pipeline_target(
        tmp_path,
        _manifest_with_complete_phases(),
        {"skeletonApprovedAt": "now"},
        phase_complete=_phase_complete(set()),
    ) == ("preproduction_build", 3)


def test_next_pipeline_target_routes_pre_asset_gate_to_references(tmp_path: Path) -> None:
    manifest = _manifest_with_complete_phases(1, 2, 3)

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"preAssetsApprovedAt": "now"},
        phase_complete=_phase_complete({1, 2, 3}),
    ) == ("reference_build", 4)


def test_next_pipeline_target_routes_missing_frames_and_clips(tmp_path: Path) -> None:
    manifest = _manifest_with_complete_phases(1, 2, 3, 4)

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"referencesApprovedAt": "now"},
        {"expectedFrameCount": 3, "composedFrameCount": 1, "clipCount": 0},
        phase_complete=_phase_complete({1, 2, 3, 4}),
    ) == ("frame_generation", 5)
    video_ready_manifest = _manifest_with_complete_phases(0, 1, 2, 3, 4, 5)
    assert next_pipeline_target(
        tmp_path,
        video_ready_manifest,
        {"timelineApprovedAt": "now"},
        {"expectedFrameCount": 3, "composedFrameCount": 3, "clipCount": 2},
        phase_complete=_phase_complete({0, 1, 2, 3, 4, 5}),
    ) == ("video_generation", 6)
