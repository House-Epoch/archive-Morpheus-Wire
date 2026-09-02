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
    should_route_frames_through_references,
    submitted_outline_source_ready,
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


def test_video_approval_gate_returns_convertible_problem_states() -> None:
    missing_gate = video_approval_readiness_error(
        _manifest_with_complete_phases(6),
        {},
        phase_complete=_phase_complete({6}),
    )
    assert missing_gate == {
        "code": "gate_prerequisite_missing",
        "message": "Approve the timeline before approving the final video.",
        "state": "awaiting_user_gate",
        "readiness": "awaiting_user_gate",
        "action": "review_gate",
        "retryable": False,
        "gate": "timeline",
    }

    incomplete = video_approval_readiness_error(
        _manifest_with_complete_phases(6),
        {"timelineApprovedAt": "now"},
        phase_complete=_phase_complete(set()),
    )
    assert incomplete is not None
    assert incomplete["code"] == "video_clips_incomplete"
    assert incomplete["state"] == "blocked"
    assert incomplete["action"] == "retry"

    assert (
        video_approval_readiness_error(
            _manifest_with_complete_phases(6),
            {"timelineApprovedAt": "now"},
            phase_complete=_phase_complete({6}),
        )
        is None
    )


def test_next_pipeline_target_respects_blocked_phase(tmp_path: Path) -> None:
    manifest = {"phases": {"phase_2": {"status": "blocked"}}}

    assert next_pipeline_target(
        tmp_path,
        manifest,
        {"skeletonApprovedAt": "now"},
        phase_complete=_phase_complete({1}),
    ) is None


# Everything below used to drive routing from manifest phase rows plus an
# outline_skeleton.md on disk. That contract was deliberately removed:
#
#   "Progression derives from the graph-v5 gate ladder + native artifact
#    fields, never from manifest phase rows."
#       -- web/sidecar_pipeline_gates.next_pipeline_target
#
# next_pipeline_target now loads the project's graph-v5 and delegates to
# ensemble_next_operation, so a synthetic manifest with no graph correctly
# routes nowhere. The ladder is covered against real graphs in
# tests/test_workspace_progress_v5.py and tests/test_video_gate.py; these pin
# the delegation and the one rule that still lives in this function.


def test_manifest_phase_rows_no_longer_route_anything(tmp_path: Path) -> None:
    """A fully-complete manifest with no graph on disk routes nowhere."""
    for approvals in (
        {},
        {"skeletonApprovedAt": "now"},
        {"preAssetsApprovedAt": "now"},
        {"referencesApprovedAt": "now"},
        {"timelineApprovedAt": "now"},
    ):
        assert next_pipeline_target(
            tmp_path,
            _manifest_with_complete_phases(0, 1, 2, 3, 4, 5, 6),
            approvals,
            phase_complete=_phase_complete({0, 1, 2, 3, 4, 5, 6}),
        ) is None


def test_next_pipeline_target_delegates_to_the_graph_ladder(tmp_path: Path, monkeypatch) -> None:
    import web.sidecar_pipeline_gates as gates

    monkeypatch.setattr(gates, "load_graph_v5", lambda _dir: {"schema_version": 5})
    monkeypatch.setattr(
        "web.workspace_progress_v5.ensemble_next_operation",
        lambda _graph, _approvals, renders_video=True, renders_comic=False,
        project_dir=None: ("frame_generation", 5),
    )

    assert next_pipeline_target(
        tmp_path,
        _manifest_with_complete_phases(),
        {"referencesApprovedAt": "now"},
        phase_complete=_phase_complete(set()),
    ) == ("frame_generation", 5)


def test_next_pipeline_target_fail_closed_for_story_atom_owned_project(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        '{"storyEngine":"storyatom","projectScopes":["film"]}',
        encoding="utf-8",
    )
    sandbox = tmp_path / "story_atom" / "sa_probe" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        '{"schema":"storyatom.graph/v1.5","nodes":[{"cid":"cast_nova"}]}',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "pipeline.storyatom.progression.next_pipeline_job",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("progression exploded")),
    )
    monkeypatch.setattr(
        "web.sidecar_pipeline_gates.load_graph_v5",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("v5 fallthrough forbidden")
        ),
    )
    assert next_pipeline_target(
        tmp_path,
        {"phases": {}},
        {},
        phase_complete=_phase_complete(set()),
    ) is None


def test_morpheus_self_schedules_outline_for_submitted_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source_files"
    source.mkdir(parents=True)
    (source / "pitch.md").write_text("A long walk home.\n", encoding="utf-8")
    (source / "onboarding_config.json").write_text(
        '{"storyEngine":"storyatom","projectScope":"short_story",'
        '"conceptSubmittedAt":"2026-09-02T00:00:00Z",'
        '"sourceFiles":["source_files/pitch.md"]}',
        encoding="utf-8",
    )

    assert submitted_outline_source_ready(tmp_path) is True
    assert next_pipeline_target(
        tmp_path,
        {"phases": {}},
        {},
        phase_complete=_phase_complete(set()),
    ) == ("atom_outline", 1)


def test_morpheus_does_not_start_blank_or_unsubmitted_project(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source_files"
    source.mkdir(parents=True)
    onboarding = source / "onboarding_config.json"
    onboarding.write_text(
        '{"storyEngine":"storyatom","projectScope":"short_story"}',
        encoding="utf-8",
    )
    assert submitted_outline_source_ready(tmp_path) is False

    (source / "pitch.md").write_text("Source without submit intent.\n", encoding="utf-8")
    assert submitted_outline_source_ready(tmp_path) is False

    onboarding.write_text(
        '{"storyEngine":"storyatom","projectScope":"short_story",'
        '"conceptSubmittedAt":"2026-09-02T00:00:00Z"}',
        encoding="utf-8",
    )
    (source / "pitch.md").write_text("", encoding="utf-8")
    assert submitted_outline_source_ready(tmp_path) is False
    assert next_pipeline_target(
        tmp_path,
        {"phases": {}},
        {},
        phase_complete=_phase_complete(set()),
    ) is None


def test_script_approved_stills_do_not_remap_to_references() -> None:
    assert should_route_frames_through_references(
        requested_job_name="frame_generation",
        references_downstream_ready=False,
        script_approved=True,
    ) is False
    assert should_route_frames_through_references(
        requested_job_name="frame_generation",
        references_downstream_ready=False,
        references_approved=True,
    ) is False
    assert should_route_frames_through_references(
        requested_job_name="frame_generation",
        references_downstream_ready=False,
    ) is True
    assert should_route_frames_through_references(
        requested_job_name="frame_generation",
        references_downstream_ready=True,
    ) is False
    assert should_route_frames_through_references(
        requested_job_name="frame_generation",
        references_downstream_ready=False,
        retry_targets=("pkg_cast_florist",),
        script_approved=True,
    ) is False
