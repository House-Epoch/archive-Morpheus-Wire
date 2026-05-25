from __future__ import annotations

from pathlib import Path

from pipeline.graph.runtime_state import propagate_cast_state_continuity
from pipeline.graph.schema import NarrativeGraph, FrameNode
from pipeline.graph.schema_support import (
    CastStateVariant,
    FrameCastVisible,
    resolve_cast_state_tag,
)
from pipeline.graph.store import GraphStore
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def test_resolve_cast_state_tag_prefers_non_base() -> None:
    # The authored value can live in either field; whichever is non-"base" wins.
    assert resolve_cast_state_tag("bloodied", "base") == "bloodied"
    assert resolve_cast_state_tag("base", "soaked") == "soaked"
    # active_state_tag is canonical when both are meaningful.
    assert resolve_cast_state_tag("bloodied", "soaked") == "bloodied"
    # Neither set -> base.
    assert resolve_cast_state_tag("", "") == "base"
    assert resolve_cast_state_tag("base", "base") == "base"


def test_frame_cast_visible_mirrors_state_fields_on_construction() -> None:
    # Filling only one field must not leave the other stranded at "base".
    only_active = FrameCastVisible(cast_id="c1", active_state_tag="bloodied")
    assert only_active.state == only_active.active_state_tag == "bloodied"

    only_state = FrameCastVisible(cast_id="c1", state="soaked")
    assert only_state.state == only_state.active_state_tag == "soaked"


def _make_frame(frame_id: str, scene_id: str, index: int, *visible: FrameCastVisible) -> FrameNode:
    return FrameNode(
        frame_id=frame_id,
        scene_id=scene_id,
        sequence_index=index,
        cast_visible=list(visible),
    )


def _state_of(frame: FrameNode, cast_id: str) -> tuple[str, str]:
    for cv in frame.cast_visible:
        if cv.cast_id == cast_id:
            return cv.active_state_tag, cv.state
    raise AssertionError(f"{cast_id} not visible in {frame.frame_id}")


def test_propagate_cast_state_continuity_forward_fills_within_scene() -> None:
    graph = NarrativeGraph.model_construct()
    graph.frames = {
        "f1": _make_frame("f1", "s1", 1, FrameCastVisible(cast_id="alice")),
        "f2": _make_frame("f2", "s1", 2, FrameCastVisible(cast_id="alice", active_state_tag="bloodied")),
        "f3": _make_frame("f3", "s1", 3, FrameCastVisible(cast_id="alice")),
        "f4": _make_frame("f4", "s2", 4, FrameCastVisible(cast_id="alice")),
    }
    graph.frame_order = ["f1", "f2", "f3", "f4"]

    changed = propagate_cast_state_continuity(graph)

    assert changed == 1
    assert _state_of(graph.frames["f1"], "alice") == ("base", "base")
    assert _state_of(graph.frames["f2"], "alice") == ("bloodied", "bloodied")
    # f3 omits the tag but the state persists within the scene.
    assert _state_of(graph.frames["f3"], "alice") == ("bloodied", "bloodied")
    # New scene resets to base.
    assert _state_of(graph.frames["f4"], "alice") == ("base", "base")


def test_save_graph_projection_recovers_diverged_active_state_tag(tmp_path: Path) -> None:
    # Reproduce the contract-apply divergence: active_state_tag is set but
    # `state` is stranded at "base" (attribute assignment skips the validator).
    # The frame-owned reference must still resolve to the authored state variant.
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].state_variants["bloodied"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="bloodied",
        media_path="cast/variants/cast_nova_bloodied.png",
    )
    frame = graph.frames["f_001"]
    frame.cast_visible[0].active_state_tag = "bloodied"
    frame.cast_visible[0].state = "base"
    frame.cast_visible[0].media_path = ""

    from pipeline.graph.runtime_state import save_graph_projection

    save_graph_projection(graph, tmp_path)

    saved = GraphStore(tmp_path).load()
    cv = saved.frames["f_001"].cast_visible[0]
    assert cv.media_path == "cast/variants/cast_nova_bloodied.png"
    # The two carriers are reconciled on the persisted graph.
    assert cv.active_state_tag == cv.state == "bloodied"
