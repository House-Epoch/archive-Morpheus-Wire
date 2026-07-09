"""G-C4: golden v1/v2 fixtures load; dual-read helpers work on both."""

from __future__ import annotations

import pytest

from pipeline.graph.migrations.v1_to_v2 import migrate_v1_to_v2, true_beat_id_for_frame
from pipeline.graph.ontology import (
    iter_beats,
    iter_frames,
    iter_scenes,
    resolve_parent_beat_id,
    resolve_scene_id,
)
from tests.helpers.ontology_fixtures import (
    V1_MINIMAL,
    V2_MINIMAL,
    assert_dual_read_invariants,
    dual_read_summary,
    load_v1_minimal,
    load_v2_minimal,
    make_minimal_v1_graph,
    make_minimal_v2_graph,
)


def test_v1_golden_fixture_exists_and_loads():
    assert V1_MINIMAL.is_file()
    graph = load_v1_minimal()
    assert graph.graph_schema_version == 1
    assert_dual_read_invariants(graph)
    summary = dual_read_summary(graph)
    assert summary["scene_ids"] == ["beat_001"]
    # v1: no true-beat layer
    assert summary["beat_ids"] == []
    assert summary["frame_ids"] == ["f_001", "f_002"]
    assert summary["frame_scene_ids"]["f_001"] == "beat_001"
    assert summary["frame_scene_ids"]["f_002"] == "beat_001"
    # v1: parent_beat_id means scene
    assert summary["frame_parent_beat_ids"]["f_001"] == "beat_001"


def test_v2_golden_fixture_exists_and_loads():
    assert V2_MINIMAL.is_file()
    graph = load_v2_minimal()
    assert graph.graph_schema_version == 2
    assert_dual_read_invariants(graph)
    summary = dual_read_summary(graph)
    assert summary["scene_ids"] == ["beat_001"]  # Q-C: id preserved
    assert len(summary["beat_ids"]) == 2
    assert summary["frame_ids"] == ["f_001", "f_002"]
    assert all(sid == "beat_001" for sid in summary["frame_scene_ids"].values())
    # True beats are not the legacy scene id
    assert "beat_001" not in summary["beat_ids"]
    assert summary["frame_parent_beat_ids"]["f_001"] == true_beat_id_for_frame("f_001")
    assert summary["frame_parent_beat_ids"]["f_001"] != "beat_001"


def test_dual_read_scene_ids_stable_across_versions():
    v1 = dual_read_summary(load_v1_minimal())
    v2 = dual_read_summary(load_v2_minimal())
    assert v1["scene_ids"] == v2["scene_ids"]
    assert v1["frame_ids"] == v2["frame_ids"]
    assert len(v2["beat_ids"]) == len(v1["frame_ids"])


def test_pytest_fixtures_inject_golden_graphs(graph_v1_minimal, graph_v2_minimal):
    assert graph_v1_minimal.graph_schema_version == 1
    assert graph_v2_minimal.graph_schema_version == 2
    assert_dual_read_invariants(graph_v1_minimal)
    assert_dual_read_invariants(graph_v2_minimal)


def test_inline_builders_match_dual_read_invariants():
    v1 = make_minimal_v1_graph()
    v2 = make_minimal_v2_graph()
    assert_dual_read_invariants(v1)
    assert_dual_read_invariants(v2)
    assert dual_read_summary(v1)["scene_ids"] == dual_read_summary(v2)["scene_ids"]


def test_migrate_inline_v1_preserves_frame_count():
    v1 = make_minimal_v1_graph(frame_ids=["f_a", "f_b", "f_c"])
    v2 = migrate_v1_to_v2(v1)
    assert v2.graph_schema_version == 2
    assert len(list(iter_frames(v2))) == 3
    assert len(list(iter_beats(v2))) == 3
    assert list(iter_scenes(v2))[0][0] == "beat_001"


def test_resolve_scene_id_accepts_legacy_and_v2_ids(graph_v1_minimal, graph_v2_minimal):
    # scene id itself
    assert resolve_scene_id(graph_v1_minimal, "beat_001") == "beat_001"
    assert resolve_scene_id(graph_v2_minimal, "beat_001") == "beat_001"
    # frame id
    assert resolve_scene_id(graph_v1_minimal, "f_001") == "beat_001"
    assert resolve_scene_id(graph_v2_minimal, "f_001") == "beat_001"
    # v2 true beat id → scene
    true_beat = true_beat_id_for_frame("f_001")
    assert resolve_scene_id(graph_v2_minimal, true_beat) == "beat_001"
    # frame node object
    assert resolve_scene_id(graph_v2_minimal, graph_v2_minimal.frames["f_002"]) == "beat_001"


def test_resolve_parent_beat_id_semantics(graph_v1_minimal, graph_v2_minimal):
    assert resolve_parent_beat_id(graph_v1_minimal, "f_001") == "beat_001"
    assert resolve_parent_beat_id(graph_v2_minimal, "f_001") == true_beat_id_for_frame("f_001")


def test_iter_order_stable(graph_v1_minimal, graph_v2_minimal):
    assert [fid for fid, _ in iter_frames(graph_v1_minimal)] == ["f_001", "f_002"]
    assert [fid for fid, _ in iter_frames(graph_v2_minimal)] == ["f_001", "f_002"]
    assert [sid for sid, _ in iter_scenes(graph_v1_minimal)] == ["beat_001"]
    assert [sid for sid, _ in iter_scenes(graph_v2_minimal)] == ["beat_001"]


@pytest.mark.ontology_v1
def test_v1_raw_beats_registry_is_scene_shaped():
    """Document v1 assumption: graph.beats[id].frame_ids lists cameras of the scene."""
    graph = load_v1_minimal()
    beat = graph.beats["beat_001"]
    assert beat.frame_ids == ["f_001", "f_002"]
    assert beat.node_kind == "scene"


@pytest.mark.ontology_v2
def test_v2_scenes_property_returns_scene_nodes():
    graph = load_v2_minimal()
    assert "beat_001" in graph.scene_nodes
    assert graph.scenes is graph.scene_nodes or "beat_001" in graph.scenes
    scene = graph.scene_nodes["beat_001"]
    assert len(scene.beat_ids) == 2
