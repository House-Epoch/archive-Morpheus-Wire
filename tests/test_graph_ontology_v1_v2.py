"""O1 / G-C1: graph_schema_version, dual-read, v1→v2 migrator, worker guard."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.graph.migrations.v1_to_v2 import migrate_v1_to_v2, true_beat_id_for_frame
from pipeline.graph.ontology import (
    GRAPH_VERSION_UNSUPPORTED,
    WORKER_MAX_GRAPH_SCHEMA_VERSION,
    GraphVersionUnsupportedError,
    assert_graph_schema_supported,
    get_graph_schema_version,
    iter_beats,
    iter_frames,
    iter_scenes,
    peek_graph_schema_version,
    resolve_parent_beat_id,
    resolve_scene_id,
)
from pipeline.graph.schema import NarrativeGraph, SceneNode
from pipeline.graph.store import GraphStore, migrate_graph_payload

FIXTURE_V1 = Path(__file__).parent / "fixtures" / "graph_v1" / "minimal_snapshot.json"


def _load_v1_payload() -> dict:
    return json.loads(FIXTURE_V1.read_text(encoding="utf-8"))


def test_missing_graph_schema_version_treated_as_v1():
    payload = _load_v1_payload()
    assert "graph_schema_version" not in payload
    graph = NarrativeGraph.model_validate(payload)
    assert graph.graph_schema_version == 1
    assert get_graph_schema_version(graph) == 1
    assert get_graph_schema_version(payload) == 1


def test_v1_graph_loads_without_migration_error():
    payload = _load_v1_payload()
    graph = NarrativeGraph.model_validate(payload)
    assert "beat_001" in graph.beats
    assert graph.beats["beat_001"].node_kind == "scene"
    assert graph.beats["beat_001"].frame_ids == ["f_001", "f_002"]
    assert len(graph.frames) == 2
    assert graph.scene_nodes == {}
    # Dual-read property still aliases beats on v1
    assert set(graph.scenes.keys()) == {"beat_001"}


def test_v1_graph_store_roundtrip(tmp_path: Path):
    payload = _load_v1_payload()
    graph = NarrativeGraph.model_validate(payload)
    store = GraphStore(tmp_path)
    store.save(graph)
    loaded = store.load()
    assert loaded.graph_schema_version == 1
    assert set(loaded.frames.keys()) == {"f_001", "f_002"}
    assert "beat_001" in loaded.beats


def test_dual_read_helpers_on_v1():
    graph = NarrativeGraph.model_validate(_load_v1_payload())

    scenes = list(iter_scenes(graph))
    assert [sid for sid, _ in scenes] == ["beat_001"]

    # No true-beat layer on pure v1
    assert list(iter_beats(graph)) == []

    frames = list(iter_frames(graph))
    assert [fid for fid, _ in frames] == ["f_001", "f_002"]

    assert resolve_scene_id(graph, "beat_001") == "beat_001"
    assert resolve_scene_id(graph, "f_001") == "beat_001"
    assert resolve_scene_id(graph, graph.frames["f_002"]) == "beat_001"
    # v1: parent_beat_id means scene
    assert resolve_parent_beat_id(graph, "f_001") == "beat_001"


def test_migrate_v1_to_v2_preserves_frame_count_and_ids():
    graph_v1 = NarrativeGraph.model_validate(_load_v1_payload())
    frame_count_v1 = len(graph_v1.frames)

    graph_v2 = migrate_v1_to_v2(graph_v1)
    assert isinstance(graph_v2, NarrativeGraph)
    assert graph_v2.graph_schema_version == 2
    assert len(graph_v2.frames) == frame_count_v1

    # Scene keeps legacy beat_001 id (Q-C: no mass rename)
    assert "beat_001" in graph_v2.scene_nodes
    assert isinstance(graph_v2.scene_nodes["beat_001"], SceneNode)
    assert graph_v2.scene_nodes["beat_001"].scene_id == "beat_001"

    # One true beat per legacy frame
    assert len(graph_v2.beats) == frame_count_v1
    for beat in graph_v2.beats.values():
        assert beat.node_kind == "beat"
        assert beat.parent_scene_id == "beat_001"
        assert len(beat.frame_ids) == 1

    # Frame ids unchanged; parent_beat_id points at true beat; scene_id is scene
    assert set(graph_v2.frames.keys()) == {"f_001", "f_002"}
    for frame_id, frame in graph_v2.frames.items():
        assert frame.frame_id == frame_id
        assert frame.scene_id == "beat_001"
        assert frame.parent_beat_id == true_beat_id_for_frame(frame_id)
        assert frame.parent_beat_id in graph_v2.beats
        # Camera/gen fields remain on frame
        assert frame.shot_description
        assert frame.lighting


def test_migrate_v1_to_v2_idempotent():
    graph_v2 = migrate_v1_to_v2(_load_v1_payload())
    again = migrate_v1_to_v2(graph_v2)
    assert again.graph_schema_version == 2
    assert set(again.scene_nodes.keys()) == set(graph_v2.scene_nodes.keys())
    assert set(again.beats.keys()) == set(graph_v2.beats.keys())
    assert set(again.frames.keys()) == set(graph_v2.frames.keys())
    for fid in again.frames:
        assert again.frames[fid].parent_beat_id == graph_v2.frames[fid].parent_beat_id
        assert again.frames[fid].scene_id == graph_v2.frames[fid].scene_id


def test_migrate_v1_to_v2_roundtrip_store(tmp_path: Path):
    graph_v2 = migrate_v1_to_v2(_load_v1_payload())
    store = GraphStore(tmp_path)
    store.save(graph_v2)
    loaded = store.load()
    assert loaded.graph_schema_version == 2
    assert "beat_001" in loaded.scene_nodes
    assert len(loaded.frames) == 2
    assert len(list(iter_beats(loaded))) == 2
    assert resolve_scene_id(loaded, "f_001") == "beat_001"
    assert resolve_parent_beat_id(loaded, "f_001") == true_beat_id_for_frame("f_001")


def test_dual_read_helpers_on_v2():
    graph = migrate_v1_to_v2(_load_v1_payload())

    scenes = list(iter_scenes(graph))
    assert [sid for sid, _ in scenes] == ["beat_001"]

    beats = list(iter_beats(graph))
    assert len(beats) == 2
    for beat_id, beat in beats:
        assert beat_id.startswith("b_")
        assert beat.parent_scene_id == "beat_001"

    frames = list(iter_frames(graph))
    assert [fid for fid, _ in frames] == ["f_001", "f_002"]

    assert resolve_scene_id(graph, "beat_001") == "beat_001"
    assert resolve_scene_id(graph, beats[0][0]) == "beat_001"
    assert resolve_scene_id(graph, "f_002") == "beat_001"
    assert graph.scenes["beat_001"].scene_id == "beat_001"


def test_story_fields_copied_onto_true_beats():
    graph = migrate_v1_to_v2(_load_v1_payload())
    beat_f1 = graph.beats[true_beat_id_for_frame("f_001")]
    assert "alley" in beat_f1.what_happens.lower() or "alley" in beat_f1.line.lower()
    assert "cast_nova" in beat_f1.cast_in_frame

    beat_f2 = graph.beats[true_beat_id_for_frame("f_002")]
    assert beat_f2.has_dialogue is True
    assert "early" in beat_f2.dialogue_gist.lower()


def test_worker_guard_rejects_unsupported_version():
    assert_graph_schema_supported(1)
    assert_graph_schema_supported(WORKER_MAX_GRAPH_SCHEMA_VERSION)
    with pytest.raises(GraphVersionUnsupportedError) as exc_info:
        assert_graph_schema_supported(99)
    assert exc_info.value.code == GRAPH_VERSION_UNSUPPORTED
    assert "99" in str(exc_info.value)


def test_peek_graph_schema_version_from_file(tmp_path: Path):
    path = tmp_path / "narrative_graph.json"
    path.write_text(json.dumps({"graph_schema_version": 2, "project": {}}), encoding="utf-8")
    assert peek_graph_schema_version(path) == 2

    path_missing = tmp_path / "missing.json"
    assert peek_graph_schema_version(path_missing) == 1

    path_legacy = tmp_path / "legacy.json"
    path_legacy.write_text(json.dumps({"project": {"project_id": "x"}}), encoding="utf-8")
    assert peek_graph_schema_version(path_legacy) == 1


def test_migrate_graph_payload_does_not_clobber_ontology_version():
    raw = _load_v1_payload()
    raw["graph_schema_version"] = 1
    migrated = migrate_graph_payload(raw)
    assert migrated["graph_schema_version"] == 1


def test_v2_payload_with_scenes_key_loads():
    """JSON may use top-level 'scenes' for SceneNode registry on v2."""
    graph_v2 = migrate_v1_to_v2(_load_v1_payload(), as_model=False)
    # Simulate writers that emit "scenes" instead of "scene_nodes"
    graph_v2["scenes"] = graph_v2.pop("scene_nodes")
    loaded = NarrativeGraph.model_validate(graph_v2)
    assert loaded.graph_schema_version == 2
    assert "beat_001" in loaded.scene_nodes
    assert len(list(iter_scenes(loaded))) == 1
