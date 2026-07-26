"""Tranche 6 convergence: graph-v5 DirtyRecords as the single dirty authority.

Hash stability lands first: serialized graphs carrying DirtyRecords must
reproduce their stored content_hash after load -> stamp_content_hash (the
testbed's restamp check). Everything else in the choke point builds on that.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.dirty import plan_dirty
from pipeline.graph.v5.invalidation import (
    REBUILT_KINDS_BY_PHASE,
    WORKSPACE_PROJECTION,
    carry_over_dirty,
    clear_legacy_rows,
    clear_resolved,
    clear_resolved_records,
    dirty_targets,
    legacy_rows_present,
    mark_dirty,
    merge_dirty,
    record_graph_dirty,
)
from pipeline.graph.v5.models import (
    BeatNode,
    CameraIntent,
    CastNode,
    DialogueLine,
    DirtyRecord,
    FrameNode,
    LocationNode,
    NarrativeGraphV5,
    PageNode,
    ProjectNode,
    PropNode,
    SceneNode,
    VideoClipNode,
    stamp_content_hash,
)
from web.workspace_graph_v5 import (
    direct_script_status,
    load_graph_v5,
    patch_direct_graph_node,
)
from web.workspace_state import (
    load_pipeline_invalidations,
    load_workspace_state,
    mark_pipeline_invalidation,
)


_CAMERA_ROLES = (
    "establishing",
    "wide_action",
    "medium_primary",
    "medium_secondary",
    "close_emotion",
    "detail_insert",
)


def build_direct_graph(*, dirty: list[DirtyRecord] | None = None) -> NarrativeGraphV5:
    frames = [
        FrameNode(
            frame_id=f"frame_{index}",
            beat_id="beat_1",
            scene_id="scene_1",
            camera_ordinal=index,
            camera=CameraIntent(role=_CAMERA_ROLES[index - 1]),
            location_id="loc_atrium",
            visible_entity_ids=["cast_nova"] if index <= 2 else ["prop_lantern"],
        )
        for index in range(1, 7)
    ]
    return stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(
                project_id="project_1",
                title="Signal",
                pipeline_engine=PIPELINE_ENGINE,
                pipeline_spec_version="0.2.1",
            ),
            cast=[CastNode(cast_id="cast_nova", name="Nova")],
            props=[PropNode(prop_id="prop_lantern", name="Lantern")],
            locations=[LocationNode(location_id="loc_atrium", name="Atrium")],
            dialogue=[
                DialogueLine(dialogue_id="dlg_1", speaker_id="cast_nova", text="Here.")
            ],
            scenes=[
                SceneNode(
                    scene_id="scene_1",
                    ordinal=1,
                    title="Arrival",
                    cast_ids=["cast_nova"],
                    location_ids=["loc_atrium"],
                    prop_ids=["prop_lantern"],
                    dialogue_ids=["dlg_1"],
                )
            ],
            beats=[
                BeatNode(
                    beat_id="beat_1",
                    scene_id="scene_1",
                    ordinal=1,
                    location_id="loc_atrium",
                    initial_action="Nova enters.",
                    resolving_action="She finds the source.",
                    act={"status": "compiled", "lines": ["W: wait 1"]},
                )
            ],
            frames=frames,
            video_clips=[
                VideoClipNode(
                    clip_id="clip_beat_1", beat_id="beat_1", hero_frame_id="frame_1"
                )
            ],
            pages=[
                PageNode(page_id="page_1", beat_ids=["beat_1"], frame_ids=["frame_1"])
            ],
            dirty=list(dirty or []),
        )
    )


def make_direct_project(
    tmp_path: Path, *, dirty: list[DirtyRecord] | None = None
) -> NarrativeGraphV5:
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": PIPELINE_ENGINE}), encoding="utf-8"
    )
    graph = build_direct_graph(dirty=dirty)
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    return graph


# ── step 1: hash-stability proof (no other step lands until this holds) ────


def test_serialized_dirty_records_keep_content_hash_verifying(tmp_path: Path) -> None:
    records = [
        DirtyRecord(kind="entity", target_id="cast_nova", reason="edit"),
        DirtyRecord(kind="frame", target_id="frame_1", reason="edit", source_id="cast_nova"),
    ]
    graph = build_direct_graph(dirty=records)
    path = tmp_path / "narrative_graph.v5.json"
    path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")

    loaded = NarrativeGraphV5.model_validate_json(path.read_text(encoding="utf-8"))
    restamped = stamp_content_hash(loaded)

    assert graph.content_hash
    assert restamped.content_hash == graph.content_hash
    assert [item.model_dump() for item in restamped.dirty] == [
        item.model_dump() for item in records
    ]


def test_plan_dirty_entity_edit_reaches_frames_clips_and_pages() -> None:
    graph = build_direct_graph()

    records = plan_dirty(graph, kind="entity", target_id="cast_nova", reason="edit")
    keyed = {(item.kind, item.target_id) for item in records}

    assert ("entity", "cast_nova") in keyed
    assert ("frame", "frame_1") in keyed and ("frame", "frame_2") in keyed
    assert ("clip", "clip_beat_1") in keyed
    assert ("page", "page_1") in keyed
    # Provenance: downstream records carry the edited entity as source.
    frame_record = next(i for i in records if i.kind == "frame" and i.target_id == "frame_1")
    assert frame_record.source_id == "cast_nova"


# ── choke point unit behavior ─────────────────────────────────────────────


def test_merge_clear_and_dirty_targets_are_keyed_and_exact() -> None:
    graph = build_direct_graph()
    first = plan_dirty(graph, kind="entity", target_id="cast_nova", reason="one")
    merged = merge_dirty(graph, first)
    merged = merge_dirty(merged, plan_dirty(merged, kind="entity", target_id="cast_nova", reason="two"))

    keys = [(item.kind, item.target_id) for item in merged.dirty]
    assert len(keys) == len(set(keys)), "re-marking must merge, not duplicate"

    targets = dirty_targets(merged, "frame")
    assert set(targets) >= {"frame_1", "frame_2"}

    cleared = clear_resolved(merged, [("frame", "frame_1")])
    remaining = {(item.kind, item.target_id) for item in cleared.dirty}
    assert ("frame", "frame_1") not in remaining
    assert ("frame", "frame_2") in remaining
    assert ("entity", "cast_nova") in remaining


def test_mark_dirty_writes_graph_and_emits_workspace_projection(tmp_path: Path) -> None:
    make_direct_project(tmp_path)

    records = mark_dirty(
        tmp_path,
        kind="entity",
        target_id="cast_nova",
        reason="entity_graph_updated",
        source="ui",
        subject_type="cast",
        subject_id="cast_nova",
    )

    assert records
    saved = load_graph_v5(tmp_path)
    saved_keys = {(item["kind"], item["target_id"]) for item in saved["dirty"]}
    assert ("entity", "cast_nova") in saved_keys
    assert ("clip", "clip_beat_1") in saved_keys
    # Restamp check: the atomic writer keeps the stored hash verifying.
    restamped = stamp_content_hash(NarrativeGraphV5.model_validate(saved))
    assert restamped.content_hash == saved["content_hash"]

    invalidations = load_pipeline_invalidations(tmp_path)
    phase, approvals = WORKSPACE_PROJECTION["entity"]
    assert f"phase_{phase}" in invalidations
    assert invalidations[f"phase_{phase}"]["subjectId"] == "cast_nova"
    state = load_workspace_state(tmp_path)
    assert all(key not in state["approvals"] for key in approvals)


def test_mark_dirty_noops_on_legacy_projects(tmp_path: Path) -> None:
    assert mark_dirty(tmp_path, kind="frame", target_id="f_1", reason="x") == []
    assert load_pipeline_invalidations(tmp_path) == {}


def test_committed_head_convergence_clears_frame_record_keeps_downstream(
    tmp_path: Path,
) -> None:
    # The reframe crop/outpaint commit branch (web.routes.media_tools
    # bridge_reframe_media) runs exactly this sequence: mark_dirty for the
    # clip/page downstream + approval projection, then resolve the frame's
    # OWN record — the committed head IS the frame's new truth, so a
    # dirty-scoped frames render must not re-render the beat grid over it.
    make_direct_project(tmp_path)

    mark_dirty(
        tmp_path,
        kind="frame",
        target_id="frame_1",
        reason="reframe_crop",
        source="media_tools",
        subject_type="frame",
        subject_id="frame_1",
    )
    assert clear_resolved_records(tmp_path, [("frame", "frame_1")]) is True

    graph = NarrativeGraphV5.model_validate(load_graph_v5(tmp_path))
    assert "frame_1" not in dirty_targets(graph, "frame")
    assert "clip_beat_1" in dirty_targets(graph, "clip")
    assert "page_1" in dirty_targets(graph, "page")
    # The workspace projection (phase row + approval clearing) still landed.
    phase, _ = WORKSPACE_PROJECTION["frame"]
    assert f"phase_{phase}" in load_pipeline_invalidations(tmp_path)


def test_clear_resolved_records_round_trips_through_atomic_writer(tmp_path: Path) -> None:
    make_direct_project(
        tmp_path,
        dirty=[
            DirtyRecord(kind="frame", target_id="frame_1", reason="edit"),
            DirtyRecord(kind="frame", target_id="frame_2", reason="edit"),
        ],
    )

    assert clear_resolved_records(tmp_path, [("frame", "frame_1")]) is True
    saved = load_graph_v5(tmp_path)
    keys = {(item["kind"], item["target_id"]) for item in saved["dirty"]}
    assert keys == {("frame", "frame_2")}
    restamped = stamp_content_hash(NarrativeGraphV5.model_validate(saved))
    assert restamped.content_hash == saved["content_hash"]
    assert clear_resolved_records(tmp_path, [("frame", "frame_1")]) is False


# ── producer reroute: patch_direct_graph_node is the single writer ────────


def test_patch_direct_graph_node_plans_records_and_projects_once(tmp_path: Path) -> None:
    make_direct_project(tmp_path)

    updated = patch_direct_graph_node(
        tmp_path,
        "cast",
        "cast_nova",
        {"display_name": "Nova Prime"},
        reason="ui_graph_patch",
        source="ui",
        emit_projection=True,
    )

    assert updated is not None and updated["name"] == "Nova Prime"
    saved = load_graph_v5(tmp_path)
    keys = {(item["kind"], item["target_id"]) for item in saved["dirty"]}
    assert ("entity", "cast_nova") in keys
    assert ("frame", "frame_1") in keys
    invalidations = load_pipeline_invalidations(tmp_path)
    assert invalidations["phase_4"]["reason"] == "entity_graph_updated"
    assert invalidations["phase_4"]["subjectId"] == "cast_nova"


def test_patch_without_projection_keeps_workspace_rows_untouched(tmp_path: Path) -> None:
    make_direct_project(tmp_path)

    patch_direct_graph_node(
        tmp_path,
        "cast",
        "cast_nova",
        {"display_name": "Nova Prime"},
        reason="ui_graph_patch",
    )

    assert load_pipeline_invalidations(tmp_path) == {}


# ── runner carry-over supersession ────────────────────────────────────────


def test_carry_over_keeps_entity_records_and_clears_script_kinds() -> None:
    graph = build_direct_graph(
        dirty=[
            DirtyRecord(kind="entity", target_id="cast_nova", reason="edit"),
            DirtyRecord(kind="scene", target_id="scene_1", reason="edit"),
            DirtyRecord(kind="beat", target_id="beat_1", reason="edit"),
            DirtyRecord(kind="act", target_id="beat_1", reason="edit"),
            DirtyRecord(kind="frame", target_id="frame_1", reason="edit"),
        ]
    )

    survivors = carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[3])

    assert [(item.kind, item.target_id) for item in survivors] == [
        ("entity", "cast_nova")
    ]
    assert carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[1]) == []


def test_script_status_transitions_after_phase3_style_carry_over() -> None:
    graph = build_direct_graph(
        dirty=[
            DirtyRecord(kind="scene", target_id="scene_1", reason="edit"),
            DirtyRecord(kind="entity", target_id="cast_nova", reason="edit"),
        ]
    )
    payload = graph.model_dump(mode="json")
    assert direct_script_status(payload, {"referencesApprovedAt": "now"}) == "generating_script"

    rerun = graph.model_copy(
        update={"dirty": carry_over_dirty(graph, REBUILT_KINDS_BY_PHASE[3])}
    )
    payload = rerun.model_dump(mode="json")

    # Surviving entity records must not wedge the script gate: with acts
    # compiled and scene/beat/act cleared the ladder reaches script_review.
    assert direct_script_status(payload, {"referencesApprovedAt": "now"}) == "script_review"


# ── legacy degrade rule ───────────────────────────────────────────────────


def test_legacy_row_degrade_detection_and_precise_clearing(tmp_path: Path) -> None:
    assert legacy_rows_present(tmp_path, "references") is False
    mark_pipeline_invalidation(tmp_path, 4, "entity_graph_updated", source="test")

    assert legacy_rows_present(tmp_path, "references") is True
    assert legacy_rows_present(tmp_path, "frames") is True  # rows are monotonic to 7
    clear_legacy_rows(tmp_path, "references")

    invalidations = load_pipeline_invalidations(tmp_path)
    assert "phase_4" not in invalidations
    assert "phase_5" in invalidations  # only the consumed phase row clears


def test_record_graph_dirty_skips_projections(tmp_path: Path) -> None:
    make_direct_project(tmp_path)

    records = record_graph_dirty(
        tmp_path, kind="frame", target_id="frame_3", reason="sidecar_edit"
    )

    assert any(item.kind == "frame" and item.target_id == "frame_3" for item in records)
    assert load_pipeline_invalidations(tmp_path) == {}


def test_unknown_dirty_kind_is_rejected_not_recorded(tmp_path: Path) -> None:
    make_direct_project(tmp_path)
    with pytest.raises(Exception):
        DirtyRecord(kind="wardrobe", target_id="x", reason="y")  # type: ignore[arg-type]
    assert record_graph_dirty(tmp_path, kind="wardrobe", target_id="x", reason="y") == []
