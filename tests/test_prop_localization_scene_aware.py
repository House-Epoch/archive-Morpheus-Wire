"""Scene-aware prop over-binding gate (node_declaration_checks).

A non-carried prop in >30% of ALL frames used to hard-fail Phase 3 even when the
prop was correctly CONCENTRATED in a single scene (e.g. a Go board over a 9-frame
Go match in a 24-frame film). The gate targets the cross-scene "same object in
every shot" bleed, so a prop localized to one scene must be EXEMPT; a prop SPREAD
across scenes must still be flagged.
"""

from __future__ import annotations

from pipeline.graph.schema import (
    BeatNode,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    PropNode,
    Provenance,
)
from pipeline.graph.schema_support import FramePropVisible
from pipeline.node_declaration_checks import graph_node_declaration_gaps

_PROV = Provenance(source_prose_chunk="x", generated_by="t")


def _graph_with_go_board(go_frame_indices: set[int]) -> NarrativeGraph:
    """24 frames across 3 scenes (9/8/7); go_board is in the given frame indices."""
    scenes = ["scene_a"] * 9 + ["scene_b"] * 8 + ["scene_c"] * 7
    frames, order = {}, []
    for i in range(24):
        fid = f"f_{i:03d}"
        order.append(fid)
        pv = (
            [FramePropVisible(prop_id="prop_go_board", state="base", active_state_tag="base")]
            if i in go_frame_indices
            else []
        )
        frames[fid] = FrameNode(
            frame_id=fid, scene_id=scenes[i], parent_beat_id=scenes[i], sequence_index=i,
            location_id="loc1", shot_description=fid, prop_visible=pv, provenance=_PROV,
        )
    return NarrativeGraph(
        project=ProjectNode(project_id="p", title="P"),
        beats={s: BeatNode(beat_id=s, provenance=_PROV) for s in set(scenes)},
        locations={"loc1": LocationNode(location_id="loc1", name="L", provenance=_PROV)},
        props={"prop_go_board": PropNode(prop_id="prop_go_board", name="Go Board", provenance=_PROV)},
        frames=frames, frame_order=order,
    )


def _prop_gaps(graph: NarrativeGraph) -> list[str]:
    return [g for g in graph_node_declaration_gaps(graph) if "prop" in g.lower()]


def test_prop_concentrated_in_one_scene_is_exempt() -> None:
    # 9/24 frames (37.5% > 30%) but ALL in scene_a -> localized, not bleed.
    graph = _graph_with_go_board(set(range(9)))
    assert _prop_gaps(graph) == []


def test_prop_spread_across_scenes_is_flagged() -> None:
    # 9/24 frames spread 3+3+3 across all three scenes -> the bleed the gate targets.
    graph = _graph_with_go_board({0, 1, 2, 9, 10, 11, 17, 18, 19})
    gaps = _prop_gaps(graph)
    assert gaps and "prop_go_board" in gaps[0]
