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


def test_worker_phase6_contract_ignores_non_graph_v5_projects(tmp_path: Path) -> None:
    from workers.supabase_pipeline_worker import _gate_fact_success_contract_issues

    root = _workspace(tmp_path, scopes=["trailer", "comic"])
    assert _gate_fact_success_contract_issues(root, 6) == []


