"""The stage-5 deliverable gate must match the scoped render plan.

Live wedge this covers (2026-07-26): trailer project ``verify_trailer_v2`` sat
at ``generating_video`` with no job, no error and no retry. Its graph had 40
authored beats, 40 rendered frames, and complete clips on exactly the 3 beats
its trailer cut selected -- the other 37 kept ``BeatNode.clip.status`` at the
``"pending"`` default because nothing ever renders an unselected beat.
``clips_done`` required all 40, so the gate could not open.

The rule under test: gate each deliverable lane on what
``pipeline.ensemble.media_plan.scoped_render_plan`` actually renders, and gate
every lane the active scopes ship (a comic+trailer mix owes both).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from web.workspace_progress_v5 import (
    STATUS_PROGRESS,
    ensemble_next_operation,
    ensemble_phase_status,
    ensemble_renders_comic,
    ensemble_renders_video,
)

BEAT_IDS = ("beat_hook", "beat_turn", "beat_button", "beat_tail")
TRAILER_CUT = ("beat_hook", "beat_turn", "beat_button")
RENDERED_PAGE = {
    "page_id": "page_scene_1_01",
    "number": 1,
    "beat_ids": list(BEAT_IDS),
    "render_status": "complete",
    "media_artifact_id": "comic/pages/page_scene_1_01.png",
}

# The same page before phase 6 draws it. A comic-only graph cannot reach the
# timeline gate without one: `pages` authors PageNodes at stage 3 and phase 5
# wires their panels on, and that is the fact the phase-5 gate now asserts (a
# comic renders no frame images, so the old frame-stamp question had no answer
# it could give). A comic fixture with no pages at all describes a state the
# scope cannot be in.
AUTHORED_PAGE = {
    **RENDERED_PAGE,
    "render_status": "pending",
    "media_artifact_id": "",
}


def _rendered_graph(scope: str, *, complete_clips: tuple[str, ...]) -> dict[str, Any]:
    """A graph past the timeline gate: everything rendered except most clips."""
    gate_names = ("outline", "entity", "references", "script", "timeline", "video")
    approved = {"outline", "entity", "references", "script", "timeline"}
    return {
        "project": {
            "pipeline_engine": "ensemble_v0_2_1",
            "scope": scope,
            "gates": [
                {"name": name, "status": "approved" if name in approved else "pending"}
                for name in gate_names
            ],
        },
        "scenes": [{"scene_id": "scene_1", "ordinal": 1}],
        "spatial_world": {"status": "built"},
        "cast": [
            {
                "cast_id": "cast_a",
                "states": [
                    {
                        "state_id": "base",
                        "reference_artifact_ids": ["cast/composites/cast_a_ref.png"],
                    }
                ],
            }
        ],
        "locations": [
            {
                "location_id": "loc_a",
                "camera_views": [
                    {
                        "view_id": "view_loc_a_01",
                        "asset_path": "locations/variants/loc_a_north.png",
                    }
                ],
            }
        ],
        "beats": [
            {
                "beat_id": beat_id,
                "scene_id": "scene_1",
                "ordinal": index,
                "act": {"status": "compiled"},
                "timeline_slot": {"frames": [{"frame_id": f"frame_{beat_id}_01"}]},
                "clip": {"status": "complete" if beat_id in complete_clips else "pending"},
            }
            for index, beat_id in enumerate(BEAT_IDS, start=1)
        ],
        "frames": [
            {
                "frame_id": f"frame_{beat_id}_01",
                "image_artifact_id": f"frames/composed/frame_{beat_id}_01_gen.png",
            }
            for beat_id in BEAT_IDS
        ],
    }


def _workspace(
    root: Path,
    *,
    scopes: list[str],
    cut: tuple[str, ...] | None = TRAILER_CUT,
) -> Path:
    """Write the two on-disk files the scope-aware gate reads."""
    (root / "source_files").mkdir(parents=True, exist_ok=True)
    (root / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScopes": scopes}), encoding="utf-8"
    )
    if cut is not None:
        (root / "reports").mkdir(parents=True, exist_ok=True)
        (root / "reports" / "scope_authoring.json").write_text(
            json.dumps(
                {
                    "trailer": {
                        "slots": [
                            {"order": index, "role": "hook", "beat": beat_id}
                            for index, beat_id in enumerate(cut, start=1)
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )
    return root


def _status(root: Path, graph: dict[str, Any]) -> tuple[str, int] | None:
    """Call the ladder exactly the way ensemble_runtime_progress does."""
    config = json.loads(
        (root / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )
    return ensemble_phase_status(
        graph,
        {},
        renders_video=ensemble_renders_video(graph, config),
        renders_comic=ensemble_renders_comic(graph, config),
        project_dir=root,
    )


def _next_op(root: Path, graph: dict[str, Any]) -> tuple[str, int] | None:
    config = json.loads(
        (root / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )
    return ensemble_next_operation(
        graph,
        {},
        renders_video=ensemble_renders_video(graph, config),
        renders_comic=ensemble_renders_comic(graph, config),
        project_dir=root,
    )


def test_trailer_gate_closes_on_the_authored_cut_not_every_beat(tmp_path: Path) -> None:
    root = _workspace(tmp_path, scopes=["trailer"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)

    # Every beat the trailer renders is rendered, so the lane is closed and the
    # project parks at GATE video for approval.
    assert _status(root, graph) == ("video_review", STATUS_PROGRESS["video_review"])
    assert _next_op(root, graph) is None

    # The wedge itself: with no project_dir there is no selection to read, so
    # the gate falls back to every authored beat and the trailer can never
    # finish. This is the production behaviour before the fix.
    assert ensemble_phase_status(graph, {}, renders_video=True)[0] == "generating_video"


def test_trailer_gate_stays_open_while_a_selected_beat_is_unrendered(
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path, scopes=["trailer"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT[:2])

    # Narrowing must not become "close the lane early": a selected beat with a
    # pending clip still owes a render.
    assert _status(root, graph)[0] == "generating_video"
    assert _next_op(root, graph) == ("video_generation", 6)


def test_film_and_trailer_mix_still_gates_on_every_beat(tmp_path: Path) -> None:
    # scoped_render_plan only *replaces* clips with the cut when film is absent
    # (media_plan.py: `if "film" not in active`). A film+trailer project renders
    # the full film superset plus the cut, so narrowing here would report a
    # half-rendered film as finished.
    root = _workspace(tmp_path, scopes=["film", "trailer"])
    graph = _rendered_graph("film", complete_clips=TRAILER_CUT)

    assert _status(root, graph)[0] == "generating_video"
    assert _next_op(root, graph) == ("video_generation", 6)

    graph = _rendered_graph("film", complete_clips=BEAT_IDS)
    assert _status(root, graph) == ("video_review", STATUS_PROGRESS["video_review"])


def test_comic_and_trailer_mix_owes_both_lanes(tmp_path: Path) -> None:
    # trailer is in VIDEO_RENDER_SCOPES, so renders_video is true for this mix
    # and the old either/or ternary read clips_done alone -- an unrendered page
    # set reported the project complete.
    root = _workspace(tmp_path, scopes=["trailer", "comic"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)

    assert _status(root, graph)[0] == "generating_video"
    assert _next_op(root, graph) == ("video_generation", 6)

    graph["pages"] = [dict(RENDERED_PAGE)]
    assert _status(root, graph) == ("video_review", STATUS_PROGRESS["video_review"])

    # Symmetric: rendered pages do not excuse an unrendered trailer cut.
    stalled = _rendered_graph("trailer", complete_clips=TRAILER_CUT[:1])
    stalled["pages"] = [dict(RENDERED_PAGE)]
    assert _status(root, stalled)[0] == "generating_video"


def test_comic_only_mix_is_unchanged_by_the_trailer_narrowing(tmp_path: Path) -> None:
    # No trailer scope -> no narrowing, and the pages lane is the only one
    # gated even though clips stay pending forever.
    root = _workspace(tmp_path, scopes=["comic"], cut=None)
    graph = _rendered_graph("comic", complete_clips=())
    # Authored but undrawn: phase 5 is closed (the panels are wired), phase 6
    # is not (no page carries a media artifact).
    graph["pages"] = [dict(AUTHORED_PAGE)]

    assert _status(root, graph)[0] == "generating_video"
    graph["pages"] = [dict(RENDERED_PAGE)]
    assert _status(root, graph) == ("video_review", STATUS_PROGRESS["video_review"])


def test_absent_or_unreadable_selection_gates_on_every_beat(tmp_path: Path) -> None:
    # Gating on nothing would report a project with zero rendered clips as
    # finished, so every "no usable selection" path falls back to all beats.
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)

    missing = _workspace(tmp_path / "missing", scopes=["trailer"], cut=None)
    assert _status(missing, graph)[0] == "generating_video"

    empty = _workspace(tmp_path / "empty", scopes=["trailer"], cut=())
    assert _status(empty, graph)[0] == "generating_video"

    malformed = _workspace(tmp_path / "malformed", scopes=["trailer"], cut=None)
    (malformed / "reports").mkdir(parents=True, exist_ok=True)
    (malformed / "reports" / "scope_authoring.json").write_text(
        "{not json", encoding="utf-8"
    )
    assert _status(malformed, graph)[0] == "generating_video"

    listed = _workspace(tmp_path / "listed", scopes=["trailer"], cut=None)
    (listed / "reports").mkdir(parents=True, exist_ok=True)
    (listed / "reports" / "scope_authoring.json").write_text("[]", encoding="utf-8")
    assert _status(listed, graph)[0] == "generating_video"


def test_selection_naming_beats_absent_from_the_graph_gates_on_nothing_found(
    tmp_path: Path,
) -> None:
    # A stale selection (beats renamed by a re-run) must not close the lane by
    # selecting zero beats -- clips_done requires a non-empty clip set.
    root = _workspace(tmp_path, scopes=["trailer"], cut=("beat_gone",))
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)

    assert _status(root, graph)[0] == "generating_video"


def test_lane_counts_report_the_scoped_clip_set(tmp_path: Path) -> None:
    # _lane_counts promises the bar and the gate never tell different stories.
    # Before the fix a trailer's bar read "1 of 40" and crawled to ~7% of the
    # lane while its whole cut rendered -- which is why the wedge looked like
    # slow progress rather than a stall.
    from web.workspace_progress_v5 import ensemble_stage_progress

    root = _workspace(tmp_path, scopes=["trailer"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT[:2])

    scoped, sub = ensemble_stage_progress(
        graph, "generating_video", project_dir=root, renders_video=True
    )
    assert sub == {"kind": "clips", "done": 2, "expected": len(TRAILER_CUT)}

    unscoped, sub_unscoped = ensemble_stage_progress(graph, "generating_video")
    assert sub_unscoped == {"kind": "clips", "done": 2, "expected": len(BEAT_IDS)}
    assert scoped > unscoped, "the narrowed denominator must move the bar further"


def test_lane_counts_follow_the_lane_that_still_owes_work(tmp_path: Path) -> None:
    root = _workspace(tmp_path, scopes=["trailer", "comic"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)
    graph["pages"] = [
        {"page_id": "page_scene_1_01", "number": 1, "beat_ids": list(BEAT_IDS)}
    ]
    from web.workspace_progress_v5 import ensemble_stage_progress

    # Clips are finished but the comic lane is not, so the bar reports pages.
    _, sub = ensemble_stage_progress(
        graph,
        "generating_video",
        project_dir=root,
        renders_video=True,
        renders_comic=True,
    )
    assert sub == {"kind": "pages", "done": 0, "expected": 1}


def test_comic_only_lane_counts_pages_not_clips_that_never_render(
    tmp_path: Path,
) -> None:
    # A comic-only project has beats (they carry the panels), so the old count
    # reported "0 of 4 clips" for the whole page render.
    from web.workspace_progress_v5 import ensemble_stage_progress

    root = _workspace(tmp_path, scopes=["comic"], cut=None)
    graph = _rendered_graph("comic", complete_clips=())
    graph["pages"] = [
        {"page_id": "page_scene_1_01", "number": 1, "beat_ids": list(BEAT_IDS)},
        dict(RENDERED_PAGE, page_id="page_scene_1_02", number=2),
    ]

    _, sub = ensemble_stage_progress(
        graph,
        "generating_video",
        project_dir=root,
        renders_video=False,
        renders_comic=True,
    )
    assert sub == {"kind": "pages", "done": 1, "expected": 2}


def _on_disk(root: Path, graph: dict[str, Any]) -> Path:
    """Persist the graph where load_graph_v5 reads it."""
    graph = {**graph, "schema_version": 5}
    (root / "graph").mkdir(parents=True, exist_ok=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(graph), encoding="utf-8"
    )
    return root


def test_worker_phase6_contract_requires_every_lane_the_project_ships(
    tmp_path: Path,
) -> None:
    """The worker postcondition must match the Studio's gate, not approximate it.

    It read `clips_done or pages_done`. The worker bridge renders clips and
    pages as separate children, so a comic+trailer job whose clips succeeded and
    whose page stamp failed satisfied the OR, went `complete`, and left the
    ladder at generating_video forever -- the exact successful-job/closed-gate
    wedge this contract exists to catch.
    """
    from workers.supabase_pipeline_worker import _gate_fact_success_contract_issues

    root = _workspace(tmp_path, scopes=["trailer", "comic"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)
    # Clips closed, pages authored but never stamped.
    graph["pages"] = [
        {"page_id": "page_scene_1_01", "number": 1, "beat_ids": list(BEAT_IDS)}
    ]
    _on_disk(root, graph)

    issues = _gate_fact_success_contract_issues(root, 6)
    assert issues, "a comic+trailer job owing pages must not be allowed to complete"
    assert "pages_done" in issues[0]
    # The Studio agrees the lane is still open -- that is the point.
    assert _status(root, graph)[0] == "generating_video"

    # Both lanes closed: the contract passes and the ladder opens the gate.
    graph["pages"] = [dict(RENDERED_PAGE)]
    _on_disk(root, graph)
    assert _gate_fact_success_contract_issues(root, 6) == []
    assert _status(root, graph)[0] == "video_review"


def test_worker_phase6_contract_does_not_demand_pages_from_a_trailer(
    tmp_path: Path,
) -> None:
    # Guard the other direction: tightening the contract must not start failing
    # single-lane projects, which never author pages at all.
    from workers.supabase_pipeline_worker import _gate_fact_success_contract_issues

    root = _workspace(tmp_path, scopes=["trailer"])
    graph = _rendered_graph("trailer", complete_clips=TRAILER_CUT)
    _on_disk(root, graph)

    assert _gate_fact_success_contract_issues(root, 6) == []

    # And an unrendered beat inside the cut is still caught.
    short = _workspace(tmp_path / "short", scopes=["trailer"])
    _on_disk(short, _rendered_graph("trailer", complete_clips=TRAILER_CUT[:2]))
    issues = _gate_fact_success_contract_issues(short, 6)
    assert issues and "clips_done" in issues[0]


def test_worker_phase6_contract_ignores_non_graph_v5_projects(tmp_path: Path) -> None:
    from workers.supabase_pipeline_worker import _gate_fact_success_contract_issues

    root = _workspace(tmp_path, scopes=["trailer", "comic"])
    assert _gate_fact_success_contract_issues(root, 6) == []


def test_ensemble_renders_comic_derives_from_graph_scope_and_config() -> None:
    assert ensemble_renders_comic({"project": {"scope": "comic"}}, {}) is True
    assert ensemble_renders_comic({"project": {"scope": "film"}}, {}) is False
    assert (
        ensemble_renders_comic(
            {"project": {"scope": "trailer"}}, {"projectScopes": ["trailer", "comic"]}
        )
        is True
    )
    # Missing scope defaults to film, matching ensemble_renders_video.
    assert ensemble_renders_comic({}, {}) is False
