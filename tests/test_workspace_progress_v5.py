"""Progress + progression for v0.2.1 ensemble projects derive from graph-v5."""
from __future__ import annotations

from typing import Any

from web.workspace_progress_v5 import (
    STATUS_PROGRESS,
    ensemble_next_operation,
    ensemble_phase_status,
)


def _graph(
    *,
    gates: dict[str, str] | None = None,
    scenes: bool = True,
    # An unstarted project: no cast, no locations, nothing declared. This used
    # to be expressible as `scenes=False`, back when the outline cut scenes and
    # a graph without them could only be one that had not run. The outline now
    # stops before the cut, so "no scenes" is a *finished* outline and the
    # unstarted case needs its own switch.
    world: bool = True,
    spatial_built: bool = False,
    beats_compiled: bool = False,
    references_rendered: bool = False,
    frames_rendered: bool = False,
    clips_done: bool = False,
) -> dict[str, Any]:
    gate_names = ("outline", "entity", "references", "script", "timeline", "video")
    gates = gates or {}
    frame_id = "frame_beat_1_01"
    return {
        "project": {
            "pipeline_engine": "ensemble_v0_2_1",
            "gates": [
                {"name": name, "status": gates.get(name, "pending")} for name in gate_names
            ],
        },
        "scenes": [{"scene_id": "scene_1", "ordinal": 1}] if scenes else [],
        "spatial_world": {"status": "built" if spatial_built else "pending"},
        "cast": [
            {
                "cast_id": "cast_a",
                "states": [
                    {
                        "state_id": "base",
                        "reference_artifact_ids": (
                            ["cast/composites/cast_a_ref.png"] if references_rendered else []
                        ),
                    }
                ],
            }
        ]
        if world
        else [],
        "locations": [
            {
                "location_id": "loc_a",
                "camera_views": [
                    {
                        "view_id": "view_loc_a_01",
                        "asset_path": "locations/variants/loc_a_north.png"
                        if references_rendered
                        else "",
                    }
                ],
            }
        ]
        if world
        else [],
        "beats": [
            {
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "ordinal": 1,
                "act": {"status": "compiled" if beats_compiled else "pending"},
                "timeline_slot": {"frames": [{"frame_id": frame_id}]},
                "clip": {"status": "complete" if clips_done else "pending"},
            }
        ],
        "frames": [
            {
                "frame_id": frame_id,
                "image_artifact_id": (
                    f"frames/composed/{frame_id}_gen.png" if frames_rendered else ""
                ),
            }
        ],
    }


def test_non_ensemble_graph_returns_none() -> None:
    assert ensemble_phase_status({}, {}) is None
    assert ensemble_phase_status({"project": {"pipeline_engine": "legacy_v2"}}, {}) is None
    assert ensemble_next_operation({}, {}) is None


def test_references_rendered_readiness_signal() -> None:
    from web.workspace_progress_v5 import ensemble_references_rendered

    assert ensemble_references_rendered({}) is False
    assert ensemble_references_rendered(_graph(references_rendered=False)) is False
    assert ensemble_references_rendered(_graph(references_rendered=True)) is True


def _v15_graph(*, age_stamped: bool, with_crowd: bool = True) -> dict[str, Any]:
    """A Story Atom v1.5 project: cast.states empty, identity on graph.ages.

    v1.5 age nodes carry build/face/hair directly and declare no state list, so
    ``pipeline.storyatom.v15_graph.project_world`` projects ``states: []`` onto
    every CastNode. The rendered identity plate is stamped on the age node.
    """
    graph = _graph(references_rendered=True)
    graph["cast"] = [{"cast_id": "cast_a", "tier": "key", "states": []}]
    graph["ages"] = [
        {
            "age_id": "age_a_adult",
            "cast_id": "cast_a",
            "states": [],
            "reference_artifact_ids": (
                ["cast/composites/cast_a_age_a_adult_ref.png"] if age_stamped else []
            ),
        }
    ]
    if with_crowd:
        # Crowds are group plates: no ages, no states, by CastNode contract.
        graph["cast"].append({"cast_id": "crd_market", "tier": "crowd", "states": []})
    return graph


def test_references_rendered_reads_v15_age_stamps() -> None:
    """Phase 4 must not demand the optional cast.states mirror.

    Regression for the #366 Story Atom v1.5 pin: reference_build rendered every
    plate, stamped them onto graph.ages, and still failed its own gate contract
    ("references_rendered is still false after reference_build"), wedging every
    new project at phase 4 with no image generation downstream.
    """
    from web.workspace_progress_v5 import ensemble_references_rendered

    assert ensemble_references_rendered(_v15_graph(age_stamped=True)) is True
    # A genuinely unrendered v1.5 project must still be false.
    assert ensemble_references_rendered(_v15_graph(age_stamped=False)) is False
    # A crowd alongside stamped cast must not hold the gate shut.
    assert ensemble_references_rendered(_v15_graph(age_stamped=True, with_crowd=False)) is True
    # A crowd must not mask an unrendered character either.
    assert ensemble_references_rendered(_v15_graph(age_stamped=False)) is False
    # Documented gap: an all-crowd cast carries no stamp anywhere in the graph,
    # so it opens the gate vacuously -- exactly as a stateless prop already
    # does. Pinned so that closing it (by stamping the plate on CastNode) is a
    # deliberate change to this expectation, not a silent one.
    crowd_only = _v15_graph(age_stamped=False)
    crowd_only["cast"] = [{"cast_id": "crd_market", "tier": "crowd", "states": []}]
    assert ensemble_references_rendered(crowd_only) is True


def test_references_rendered_still_reads_the_states_mirror() -> None:
    """Legacy graphs that do fill cast.states keep working unchanged."""
    from web.workspace_progress_v5 import ensemble_references_rendered

    legacy = _graph(references_rendered=True)
    assert not legacy.get("ages")
    assert ensemble_references_rendered(legacy) is True
    legacy["cast"][0]["states"][0]["reference_artifact_ids"] = []
    assert ensemble_references_rendered(legacy) is False


def test_video_gate_readiness_matches_the_status_ladder() -> None:
    """The video gate must open on the same facts that park the run at video_review.

    Direct v0.2.1 projects never write legacy manifest phase rows, so the
    approval route's `manifest_phase_complete(manifest, 6)` check was false
    forever: the ladder parked finished runs at `video_review` while approval
    was structurally impossible, and export was unreachable. Live on
    2026-07-28: pipeline_stability_e2e_0726_c and verify_comic_v2, both with
    rendered frames and clips.
    """
    from web.workspace_progress_v5 import ensemble_deliverable_rendered

    config: dict[str, Any] = {}

    # Legacy / non-direct graphs keep the manifest path.
    assert ensemble_deliverable_rendered({}, config) is False

    approved = {"outline": "approved", "entity": "approved", "references": "approved",
                "script": "approved", "timeline": "approved"}
    not_done = _graph(
        gates=approved, beats_compiled=True, references_rendered=True,
        frames_rendered=True, clips_done=False,
    )
    assert ensemble_deliverable_rendered(not_done, config) is False
    assert ensemble_phase_status(not_done, {})[0] == "generating_video"

    done = _graph(
        gates=approved, beats_compiled=True, references_rendered=True,
        frames_rendered=True, clips_done=True,
    )
    # The gate opens exactly when the ladder stops saying "generating_video".
    assert ensemble_deliverable_rendered(done, config) is True
    assert ensemble_phase_status(done, {})[0] == "video_review"


def test_references_gate_requires_prop_references() -> None:
    from web.workspace_progress_v5 import ensemble_references_rendered

    graph = _graph(references_rendered=True)
    graph["props"] = [
        {"prop_id": "prop_a", "states": [{"state_id": "base", "reference_artifact_ids": []}]}
    ]
    assert ensemble_references_rendered(graph) is False

    graph["props"][0]["states"][0]["reference_artifact_ids"] = [
        "props/generated/prop_a.png"
    ]
    assert ensemble_references_rendered(graph) is True

    # Props without states can never carry references (MediaRuntime skips the
    # back-fill), so they must not hold the gate closed.
    graph["props"].append({"prop_id": "prop_b", "states": []})
    assert ensemble_references_rendered(graph) is True


def test_references_ready_when_location_grid_artifact_recorded() -> None:
    """Grid artifact ids alone open the gate after a stamp-loss heal path."""
    from web.workspace_progress_v5 import ensemble_references_rendered

    graph = _graph(references_rendered=True)
    graph["locations"][0]["camera_views"][0]["asset_path"] = ""
    graph["locations"][0]["spatial"] = {
        "grid_artifact_ids": ["locations/primary/loc_a.png"]
    }
    assert ensemble_references_rendered(graph) is True


def test_references_gate_requires_sublocation_stamps_when_present() -> None:
    from web.workspace_progress_v5 import ensemble_references_rendered

    graph = _graph(references_rendered=True)
    graph["sublocations"] = [
        {
            "location_id": "subloc_a",
            "parent_location_id": "loc_a",
            "camera_views": [{"view_id": "v1", "asset_path": ""}],
        }
    ]
    assert ensemble_references_rendered(graph) is False
    graph["sublocations"][0]["camera_views"][0]["asset_path"] = (
        "locations/variants/subloc_a_north.png"
    )
    assert ensemble_references_rendered(graph) is True


import pytest

import web.workspace_progress_v5 as progress_v5


@pytest.fixture
def spatial_enabled(monkeypatch):
    """Pin the SpatialLang path ON.

    The ladder below has a "generating_assets while the spatial world builds"
    rung that only exists when spatial is enabled. Spatial is optional and
    bypassed by default (MORPHEUSWIRE_PREFERRED_SPATIAL=1 opts in), and a
    bypassed subsystem is not a readiness gate -- see
    test_bypassed_spatial_skips_the_world_build_rung.
    """
    monkeypatch.setattr(progress_v5, "spatial_bypassed", lambda: False)


def test_bypassed_spatial_skips_the_world_build_rung(monkeypatch) -> None:
    """With spatial off, an approved outline goes straight to the entity gate.

    Requiring spatial_world.status in {built, failed} regardless of whether
    spatial ever runs pinned every project on a bypassed deployment at
    generating_assets/30% forever -- no job, no gate, no error. Observed live
    on two projects whose graphs already read current_gate="references".
    """
    monkeypatch.setattr(progress_v5, "spatial_bypassed", lambda: True)

    graph = _graph(gates={"outline": "approved"})
    assert ensemble_phase_status(graph, {})[0] == "entity_review"

    # And a stamped world still works when spatial IS on.
    monkeypatch.setattr(progress_v5, "spatial_bypassed", lambda: False)
    assert ensemble_phase_status(graph, {})[0] == "generating_assets"


def test_status_ladder_walks_the_six_gates(spatial_enabled) -> None:
    expectations = [
        (_graph(world=False, scenes=False), "onboarding"),
        # A finished outline, before anything is cut. The outline declares the
        # world and stops; the cut runs in stage 3, once the references are
        # approved. So this is the rung the operator actually approves at, and
        # reading it as "onboarding" would send a finished outline back to the
        # start.
        (_graph(scenes=False), "skeleton_review"),
        (_graph(), "skeleton_review"),
        (_graph(gates={"outline": "approved"}), "generating_assets"),
        # Spatial ready → park at the reference-upload window (entity gate)
        # so the operator can drop their own references first.
        (_graph(gates={"outline": "approved"}, spatial_built=True), "entity_review"),
        (
            _graph(
                gates={"outline": "approved", "entity": "approved"},
                spatial_built=True,
            ),
            "generating_references",
        ),
        (
            _graph(
                gates={"outline": "approved"},
                spatial_built=True,
                references_rendered=True,
            ),
            # references_rendered can flip true from base-only uploads while
            # cast ages/state variants still need generating, so the park
            # holds until the entity gate is approved — jumping ahead to
            # reference_review would let that approval imply the entity gate
            # and start scripting without ever running reference_build.
            "entity_review",
        ),
        (
            _graph(
                gates={"outline": "approved", "entity": "approved"},
                spatial_built=True,
                references_rendered=True,
            ),
            "reference_review",
        ),
        (
            _graph(
                gates={"outline": "approved", "references": "approved"},
                spatial_built=True,
                references_rendered=True,
            ),
            "generating_script",
        ),
        (
            _graph(
                gates={"outline": "approved", "references": "approved"},
                spatial_built=True,
                references_rendered=True,
                beats_compiled=True,
            ),
            "script_review",
        ),
        (
            _graph(
                gates={
                    "outline": "approved",
                    "references": "approved",
                    "script": "approved",
                },
                spatial_built=True,
                references_rendered=True,
                beats_compiled=True,
            ),
            "generating_frames",
        ),
        (
            _graph(
                gates={
                    "outline": "approved",
                    "references": "approved",
                    "script": "approved",
                },
                spatial_built=True,
                references_rendered=True,
                beats_compiled=True,
                frames_rendered=True,
            ),
            "timeline_review",
        ),
        (
            _graph(
                gates={
                    "outline": "approved",
                    "references": "approved",
                    "script": "approved",
                    "timeline": "approved",
                },
                spatial_built=True,
                references_rendered=True,
                beats_compiled=True,
                frames_rendered=True,
            ),
            "generating_video",
        ),
        (
            _graph(
                gates={name: "approved" for name in (
                    "outline", "references", "script", "timeline", "video",
                )},
                spatial_built=True,
                references_rendered=True,
                beats_compiled=True,
                frames_rendered=True,
                clips_done=True,
            ),
            # Video approved, export queued -- not complete until it lands.
            "generating_export",
        ),
    ]
    for graph, expected in expectations:
        status, progress = ensemble_phase_status(graph, {})
        assert status == expected, f"expected {expected}, got {status}"
        assert progress == STATUS_PROGRESS[expected]


def test_studio_approval_timestamps_satisfy_gates_before_graph_sync(spatial_enabled) -> None:
    graph = _graph()  # outline gate still pending in the graph ledger
    status, progress = ensemble_phase_status(graph, {"skeletonApprovedAt": "2026-07-16T00:00:00Z"})
    assert status == "generating_assets"
    assert progress == STATUS_PROGRESS["generating_assets"]
    # Higher approvals imply lower gates (monotone cascade).
    status, _ = ensemble_phase_status(graph, {"referencesApprovedAt": "2026-07-16T00:00:00Z"})
    assert status == "generating_assets"


def test_comic_only_ladder_completes_on_rendered_pages() -> None:
    graph = _graph(
        gates={
            name: "approved"
            for name in ("outline", "references", "script", "timeline")
        },
        spatial_built=True,
        references_rendered=True,
        beats_compiled=True,
        frames_rendered=True,
    )
    # Timeline approved, Page Assembly not yet run: the pages deliverable is
    # still owed, so the video stage stays open and progression schedules it.
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "generating_video",
        STATUS_PROGRESS["generating_video"],
    )
    assert ensemble_next_operation(graph, {}, renders_video=False) == (
        "video_generation",
        6,
    )
    # Authored-but-unrendered pages are NOT the deliverable: the lane must
    # stay open until every panel-bearing page carries a rendered artifact.
    graph["pages"] = [
        {
            "page_id": "page_scene_1_01",
            "number": 1,
            "beat_ids": ["beat_1"],
            "frame_ids": ["frame_beat_1_01"],
        }
    ]
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "generating_video",
        STATUS_PROGRESS["generating_video"],
    )
    assert ensemble_next_operation(graph, {}, renders_video=False) == (
        "video_generation",
        6,
    )
    # Rendered pages are the comic terminal signal; clips stay pending forever
    # (no video-render scope) yet the project must resolve complete.
    graph["pages"][0].update(
        {
            "render_status": "complete",
            "media_artifact_id": "comic/pages/page_scene_1_01.png",
        }
    )
    # Northstar stage 5 ends at GATE video (video_review / videoApprovedAt);
    # export is its continuation. Rendered pages therefore park for approval
    # rather than resolving complete on their own.
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "video_review",
        STATUS_PROGRESS["video_review"],
    )
    assert ensemble_next_operation(graph, {}, renders_video=False) is None
    graph["project"]["gates"].append({"name": "video", "status": "approved"})
    # Approval hands off to export; the comic is complete when the export
    # artifact exists, not when the gate is signed.
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "generating_export",
        STATUS_PROGRESS["generating_export"],
    )
    assert ensemble_next_operation(graph, {}, renders_video=False) == ("export", 7)
    graph["exports"] = [
        {
            "export_id": "export_comic",
            "scope": "comic",
            "artifact_id": "exports/comic/book.pdf",
            "status": "complete",
        }
    ]
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "complete",
        STATUS_PROGRESS["complete"],
    )
    # Film scope unchanged: pending clips keep the video stage open even when
    # rendered pages exist.
    assert ensemble_phase_status(graph, {}) == (
        "generating_video",
        STATUS_PROGRESS["generating_video"],
    )
    assert ensemble_next_operation(graph, {}) == ("video_generation", 6)


def test_comic_ladder_ignores_zero_panel_pages() -> None:
    # comic_page_render_set never renders zero-panel pages, so a lone
    # panel-less PageNode must not close (or hold open) the comic lane once
    # the content pages are rendered.
    graph = _graph(
        gates={
            name: "approved"
            for name in ("outline", "entity", "references", "script", "timeline")
        },
        spatial_built=True,
        references_rendered=True,
        beats_compiled=True,
        frames_rendered=True,
    )
    graph["pages"] = [{"page_id": "page_scene_1_02", "number": 2}]
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "generating_video",
        STATUS_PROGRESS["generating_video"],
    )
    graph["pages"].append(
        {
            "page_id": "page_scene_1_01",
            "number": 1,
            "beat_ids": ["beat_1"],
            "render_status": "complete",
            "media_artifact_id": "comic/pages/page_scene_1_01.png",
        }
    )
    # The panel-bearing page closes the render lane; the project then parks at
    # GATE video for approval before export.
    assert ensemble_phase_status(graph, {}, renders_video=False) == (
        "video_review",
        STATUS_PROGRESS["video_review"],
    )


def test_ensemble_renders_video_derives_from_graph_scope_and_config() -> None:
    from web.workspace_progress_v5 import ensemble_renders_video

    assert ensemble_renders_video({"project": {"scope": "comic"}}, {}) is False
    assert ensemble_renders_video({"project": {"scope": "film"}}, {}) is True
    assert (
        ensemble_renders_video(
            {"project": {"scope": "comic"}}, {"projectScopes": ["comic", "trailer"]}
        )
        is True
    )
    # Missing scope defaults to film so legacy-shaped graphs keep rendering.
    assert ensemble_renders_video({}, {}) is True


def test_next_operation_follows_gate_ladder(spatial_enabled) -> None:
    assert ensemble_next_operation(_graph(world=False, scenes=False), {}) == ("atom_outline", 1)
    # No scenes is not a reason to re-run the outline: the outline never cuts
    # them. Re-issuing `atom_outline` here is what pinned projects in a loop,
    # re-authoring a world that was already sitting at its own approval gate.
    assert ensemble_next_operation(_graph(scenes=False), {}) is None
    assert ensemble_next_operation(_graph(), {}) is None  # parked at outline review
    assert ensemble_next_operation(_graph(gates={"outline": "approved"}), {}) == (
        "preproduction_build",
        3,
    )
    # Spatial ready parks at the reference-upload window: nothing schedules
    # until the entity gate is approved.
    assert ensemble_next_operation(
        _graph(gates={"outline": "approved"}, spatial_built=True), {}
    ) is None
    assert ensemble_next_operation(
        _graph(gates={"outline": "approved", "entity": "approved"}, spatial_built=True), {}
    ) == ("reference_build", 4)
    assert ensemble_next_operation(
        _graph(
            gates={"outline": "approved", "references": "approved"},
            spatial_built=True,
            references_rendered=True,
        ),
        {},
    ) == ("script_generation", 5)
    assert ensemble_next_operation(
        _graph(
            gates={
                "outline": "approved",
                "references": "approved",
                "script": "approved",
            },
            spatial_built=True,
            references_rendered=True,
            beats_compiled=True,
        ),
        {},
    ) == ("frame_generation", 5)
    assert ensemble_next_operation(
        _graph(
            gates={
                "outline": "approved",
                "references": "approved",
                "script": "approved",
                "timeline": "approved",
            },
            spatial_built=True,
            references_rendered=True,
            beats_compiled=True,
            frames_rendered=True,
        ),
        {},
    ) == ("video_generation", 6)
    complete = _graph(
        gates={name: "approved" for name in (
            "outline", "references", "script", "timeline", "video",
        )},
        spatial_built=True,
        references_rendered=True,
        beats_compiled=True,
        frames_rendered=True,
        clips_done=True,
    )
    # video approved -> stage 6 export is the continuation of GATE video.
    assert ensemble_next_operation(complete, {}) == ("export", 7)


def test_approved_references_do_not_reopen_generation_when_location_is_degraded() -> None:
    graph = _graph(
        gates={"outline": "approved", "references": "approved"},
        spatial_built=True,
        references_rendered=False,
        beats_compiled=True,
    )

    assert ensemble_phase_status(graph, {}) == (
        "script_review",
        STATUS_PROGRESS["script_review"],
    )
    assert ensemble_next_operation(graph, {}) is None
