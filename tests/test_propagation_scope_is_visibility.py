"""Change how she looks and she changes in every frame she is in.

The propagation scope required a frame to be dirty AND to carry this entity's
provenance AND to show them. Provenance is the unsound term: `merge_dirty` keys
records by `(kind, target_id)`, so there is one record per frame and the last
edit to touch it wins the `source_id`.

Live on Phycho Cheer after editing three characters:

    cast_julie   visible in 50 frames, owned provenance of 25
    cast_dalin   visible in  9 frames, owned provenance of 10
    cast_marcus  visible in  8 frames, owned provenance of 15

So half of Julie's frames would have kept the old hair, silently — and the
entity-sweep fallback never runs, because it only triggers when the ledger holds
nothing at all for the target.

Provenance says who dirtied a frame. Visibility says whether this edit changes
it. Only the second is sound for an appearance change.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor


def _project(tmp_path: Path) -> Path:
    """Two casts, three frames, and provenance that lies.

    frame_1/frame_2 show Julie; frame_3 shows both. Every frame is dirty, but
    the records name Dalin — exactly what a later edit to Dalin leaves behind.
    """
    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
    frames = [
        {"frame_id": "frame_1", "beat_id": "beat_1", "scene_id": "scene_1",
         "visible_entity_ids": ["cast_julie"]},
        {"frame_id": "frame_2", "beat_id": "beat_1", "scene_id": "scene_1",
         "visible_entity_ids": ["cast_julie"]},
        {"frame_id": "frame_3", "beat_id": "beat_1", "scene_id": "scene_1",
         "visible_entity_ids": ["cast_julie", "cast_dalin"]},
    ]
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "p",
                    "pipeline_engine": PIPELINE_ENGINE,
                    "gates": [
                        {"name": n, "status": "approved", "revision": 1}
                        for n in ("outline", "entity", "references", "script", "timeline", "video")
                    ],
                },
                "cast": [
                    {"cast_id": "cast_julie", "name": "Julie Rivera"},
                    {"cast_id": "cast_dalin", "name": "Dalin Mars"},
                ],
                "locations": [{"location_id": "loc_1", "name": "Rooftop"}],
                "props": [],
                "scenes": [{"scene_id": "scene_1", "title": "S", "ordinal": 1,
                            "cast_ids": ["cast_julie", "cast_dalin"],
                            "prop_ids": [], "location_ids": ["loc_1"],
                            "sublocation_ids": []}],
                "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1,
                           "location_id": "loc_1"}],
                "frames": frames,
                "dialogue": [],
                "dirty": [
                    {"kind": "frame", "target_id": f["frame_id"],
                     "reason": "morpheus_inject", "source_id": "cast_dalin"}
                    for f in frames
                ],
                "injects": [],
            }
        ),
        encoding="utf-8",
    )
    return project


def _scope(project: Path, entity_id: str) -> list[str]:
    execute = make_project_tool_executor(
        project_root=project, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    out = json.loads(
        execute("update_entity_reference_and_propagate", json.dumps({
            "entity_kind": "cast", "entity_id": entity_id,
            "reference_edit_prompt": "x", "dry_run": True,
        }))
    )
    return sorted(out.get("frames_matched") or [])


def test_every_frame_she_appears_in_is_in_scope(tmp_path: Path) -> None:
    """Provenance names Dalin on all three; Julie is in all three."""
    assert _scope(_project(tmp_path), "cast_julie") == ["frame_1", "frame_2", "frame_3"]


def test_a_frame_he_is_not_in_stays_out_of_scope(tmp_path: Path) -> None:
    """Provenance over-selecting is the older bug and must stay fixed.

    All three records say cast_dalin, but he is only in frame_3 — the other two
    must not be re-rendered on his behalf.
    """
    assert _scope(_project(tmp_path), "cast_dalin") == ["frame_3"]


def test_a_clean_frame_is_not_dragged_in(tmp_path: Path) -> None:
    """Scope is stale AND visible — not every frame she has ever been in."""
    project = _project(tmp_path)
    graph_path = project / "graph" / "narrative_graph.v5.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    payload["dirty"] = [d for d in payload["dirty"] if d["target_id"] != "frame_2"]
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    assert _scope(project, "cast_julie") == ["frame_1", "frame_3"]
