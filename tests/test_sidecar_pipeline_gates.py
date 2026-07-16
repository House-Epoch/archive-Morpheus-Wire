from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import (
    BeatNode,
    CameraPose,
    CastNode,
    EntityState,
    LocationCameraView,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    SpatialWorldNode,
)

from web.sidecar_pipeline_gates import (
    dirty_phases_from_invalidations,
    manifest_phase_complete,
    next_pipeline_target,
    phase_blocked,
    phase_ready_for_downstream,
    phases_complete_through,
    video_approval_readiness_error,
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


def _write_direct_graph(tmp_path: Path, *, script_compiled: bool) -> None:
    """A gate-consistent direct graph parked after reference approval:
    scenes authored, spatial world built, references rendered — beats compiled
    only when ``script_compiled``."""
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        '{"pipelineEngine":"ensemble_v0_2_1"}',
        encoding="utf-8",
    )
    scenes = [SceneNode(scene_id="scene_1", ordinal=1, title="Arrival")]
    beats = []
    if script_compiled:
        beats = [
            BeatNode(
                beat_id="beat_1",
                scene_id="scene_1",
                ordinal=1,
                initial_action="Nova enters.",
                act={"status": "compiled", "lines": ["W: wait 1"]},
            )
        ]
    graph = NarrativeGraphV5(
        project=ProjectNode(
            project_id="project_1",
            pipeline_engine=PIPELINE_ENGINE,
            pipeline_spec_version="0.2.1",
        ),
        scenes=scenes,
        beats=beats,
        spatial_world=SpatialWorldNode(status="built"),
        cast=[
            CastNode(
                cast_id="cast_nova",
                name="Nova",
                states=[
                    EntityState(
                        state_id="base",
                        reference_artifact_ids=["cast/composites/cast_nova_ref.png"],
                    )
                ],
            )
        ],
        locations=[
            LocationNode(
                location_id="loc_rooftop",
                camera_views=[
                    LocationCameraView(
                        view_id="view_loc_rooftop_01",
                        location_id="loc_rooftop",
                        view_class="interior",
                        camera=CameraPose(eye=(0.0, 1.6, 4.0), target=(0.0, 1.2, 0.0)),
                        asset_path="locations/variants/loc_rooftop_north.png",
                    )
                ],
            )
        ],
    )
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")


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
    # phase_ready_for_downstream now trusts manifest only — artifact
    # evidence (phase_complete callback) is no longer required.
    assert phase_ready_for_downstream(manifest, 1, phase_complete=_phase_complete(set()))
    assert not phase_ready_for_downstream(manifest, 2, phase_complete=_phase_complete({2}))
    # phases_complete_through tolerates legacy manifests without phase_0.
    assert phases_complete_through(manifest, 1, phase_complete=_phase_complete({0, 1}))
    both_complete = _manifest_with_complete_phases(0, 1)
    assert phases_complete_through(both_complete, 1, phase_complete=_phase_complete(set()))
    missing_phase0 = _manifest_with_complete_phases(1, 2, 3, 4, 5)
    assert phases_complete_through(missing_phase0, 5, phase_complete=_phase_complete(set()))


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


def test_next_pipeline_target_routes_frame_and_video_by_manifest(tmp_path: Path) -> None:
    # With manifest phases 0-4 complete but NOT 5, frame generation is needed
    manifest = _manifest_with_complete_phases(0, 1, 2, 3, 4)

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"referencesApprovedAt": "now"},
        phase_complete=_phase_complete({0, 1, 2, 3, 4}),
    ) == ("frame_generation", 5)

    # With manifest phases 0-5 complete but NOT 6, video generation is needed
    video_ready_manifest = _manifest_with_complete_phases(0, 1, 2, 3, 4, 5)
    assert next_pipeline_target(
        tmp_path,
        video_ready_manifest,
        {"timelineApprovedAt": "now"},
        phase_complete=_phase_complete({0, 1, 2, 3, 4, 5}),
    ) == ("video_generation", 6)

    # With all manifest phases complete, no target needed
    all_complete = _manifest_with_complete_phases(0, 1, 2, 3, 4, 5, 6)
    assert next_pipeline_target(
        tmp_path,
        all_complete,
        {"timelineApprovedAt": "now"},
        phase_complete=_phase_complete({0, 1, 2, 3, 4, 5, 6}),
    ) is None


def test_direct_pipeline_routes_references_to_script_before_frames(tmp_path: Path) -> None:
    manifest = _manifest_with_complete_phases(0, 1, 2, 3, 4)
    _write_direct_graph(tmp_path, script_compiled=False)

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"referencesApprovedAt": "now"},
        phase_complete=_phase_complete({0, 1, 2, 3, 4}),
    ) == ("script_generation", 5)


def test_direct_pipeline_waits_for_script_review_then_routes_approval_to_frames(tmp_path: Path) -> None:
    manifest = _manifest_with_complete_phases(0, 1, 2, 3, 4)
    _write_direct_graph(tmp_path, script_compiled=True)

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"referencesApprovedAt": "now"},
        phase_complete=_phase_complete({0, 1, 2, 3, 4}),
    ) is None
    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"referencesApprovedAt": "now", "scriptApprovedAt": "now"},
        phase_complete=_phase_complete({0, 1, 2, 3, 4}),
    ) == ("frame_generation", 5)


def test_video_approval_requires_timeline_manifest_and_clip_evidence() -> None:
    complete_manifest = _manifest_with_complete_phases(6)

    assert video_approval_readiness_error(
        complete_manifest,
        {},
        phase_complete=_phase_complete({6}),
    ) == "Timeline approval is required before video approval"
    assert video_approval_readiness_error(
        _manifest_with_complete_phases(5),
        {"timelineApprovedAt": "now"},
        phase_complete=_phase_complete({6}),
    ) == "Video approval is not ready because Phase 6 is not complete"
    assert video_approval_readiness_error(
        complete_manifest,
        {"timelineApprovedAt": "now"},
        phase_complete=_phase_complete(set()),
    ) == "Video approval is not ready because rendered clip evidence is incomplete"
    assert video_approval_readiness_error(
        complete_manifest,
        {"timelineApprovedAt": "now"},
        phase_complete=_phase_complete({6}),
    ) is None
