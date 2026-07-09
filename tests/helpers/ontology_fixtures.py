"""Golden graph fixtures + dual-read helpers for G-C4.

Prefer these over hand-built beat-as-scene graphs when testing ontology-aware
code. Fixtures live under ``tests/fixtures/graph_v1/`` and ``graph_v2/``.

Dual-read period (locked Q-C): keep string ids; use ``resolve_scene_id`` /
``iter_scenes`` / ``iter_beats`` / ``iter_frames`` instead of assuming
``graph.beats[id]`` is a scene.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Optional

from pipeline.graph.migrations.v1_to_v2 import migrate_v1_to_v2, true_beat_id_for_frame
from pipeline.graph.ontology import (
    get_graph_schema_version,
    iter_beats,
    iter_frames,
    iter_scenes,
    resolve_parent_beat_id,
    resolve_scene_id,
)
from pipeline.graph.schema import (
    BeatNode,
    FrameNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
    SceneNode,
)

FIXTURES_ROOT = Path(__file__).resolve().parents[1] / "fixtures"
GRAPH_V1_DIR = FIXTURES_ROOT / "graph_v1"
GRAPH_V2_DIR = FIXTURES_ROOT / "graph_v2"
V1_MINIMAL = GRAPH_V1_DIR / "minimal_snapshot.json"
V2_MINIMAL = GRAPH_V2_DIR / "minimal_snapshot.json"

_DEFAULT_PROV = Provenance(source_prose_chunk="test fixture", generated_by="test")


def load_graph_payload(path: Path | str) -> dict[str, Any]:
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8"))


def load_narrative_graph(path: Path | str) -> NarrativeGraph:
    return NarrativeGraph.model_validate(load_graph_payload(path))


def load_v1_minimal() -> NarrativeGraph:
    """Live beat-as-scene golden snapshot (graph_schema_version 1 / missing)."""
    return load_narrative_graph(V1_MINIMAL)


def load_v2_minimal() -> NarrativeGraph:
    """Scene→Beat→Frame golden snapshot (graph_schema_version 2)."""
    if not V2_MINIMAL.is_file():
        v1 = load_graph_payload(V1_MINIMAL)
        return migrate_v1_to_v2(v1, as_model=True)
    return load_narrative_graph(V2_MINIMAL)


def dual_read_summary(graph: NarrativeGraph | dict[str, Any]) -> dict[str, Any]:
    """Compact dual-read view used by G-C4 truth-pass tests."""
    scenes = list(iter_scenes(graph))
    beats = list(iter_beats(graph))
    frames = list(iter_frames(graph))
    return {
        "graph_schema_version": get_graph_schema_version(graph),
        "scene_ids": [sid for sid, _ in scenes],
        "beat_ids": [bid for bid, _ in beats],
        "frame_ids": [fid for fid, _ in frames],
        "frame_scene_ids": {fid: resolve_scene_id(graph, fid) for fid, _ in frames},
        "frame_parent_beat_ids": {
            fid: resolve_parent_beat_id(graph, fid) for fid, _ in frames
        },
    }


def assert_dual_read_invariants(graph: NarrativeGraph) -> None:
    """Shared truth-pass for both ontology versions."""
    summary = dual_read_summary(graph)
    version = summary["graph_schema_version"]
    assert version in (1, 2), f"unexpected graph_schema_version={version}"
    assert summary["scene_ids"], "dual-read must yield at least one scene"
    assert summary["frame_ids"], "dual-read must yield at least one frame"

    for fid in summary["frame_ids"]:
        scene_id = summary["frame_scene_ids"][fid]
        assert scene_id, f"frame {fid} has empty resolve_scene_id"
        assert scene_id in summary["scene_ids"] or scene_id in getattr(
            graph, "beats", {}
        ) or scene_id in getattr(graph, "scene_nodes", {}), (
            f"frame {fid} scene_id {scene_id!r} not in scene registry"
        )

    if version >= 2:
        assert summary["beat_ids"], "v2 must have true beats"
        assert getattr(graph, "scene_nodes", None), "v2 must populate scene_nodes"
        for fid in summary["frame_ids"]:
            parent = summary["frame_parent_beat_ids"][fid]
            scene = summary["frame_scene_ids"][fid]
            assert parent in summary["beat_ids"], (
                f"v2 frame {fid} parent_beat_id {parent!r} must be a true beat"
            )
            assert parent != scene, (
                f"v2 frame {fid}: parent_beat_id must differ from scene_id "
                f"(got both {parent!r})"
            )
    else:
        # v1: parent_beat_id means scene under pure beat-as-scene graphs
        for fid in summary["frame_ids"]:
            parent = summary["frame_parent_beat_ids"][fid]
            scene = summary["frame_scene_ids"][fid]
            assert parent == scene or parent in summary["scene_ids"], (
                f"v1 frame {fid}: parent_beat_id={parent!r} scene={scene!r}"
            )


def make_minimal_v1_graph(
    *,
    project_id: str = "fixture-v1-inline",
    scene_id: str = "beat_001",
    frame_ids: Optional[Iterable[str]] = None,
    cast_ids: Optional[list[str]] = None,
    location_id: str = "loc_alley",
) -> NarrativeGraph:
    """Build a tiny v1 (beat-as-scene) graph for unit tests without file I/O."""
    fids = list(frame_ids or ("f_001", "f_002"))
    cast_ids = list(cast_ids or ["cast_nova"])
    frames: dict[str, FrameNode] = {}
    for i, fid in enumerate(fids):
        frames[fid] = FrameNode(
            frame_id=fid,
            scene_id=scene_id,
            parent_beat_id=scene_id,
            sequence_index=i,
            cast_ids=cast_ids,
            location_id=location_id,
            provenance=_DEFAULT_PROV,
        )
    return NarrativeGraph(
        graph_schema_version=1,
        project=ProjectNode(
            project_id=project_id,
            title="V1 inline fixture",
            provenance=_DEFAULT_PROV,
        ),
        beats={
            scene_id: BeatNode(
                beat_id=scene_id,
                node_kind="scene",
                time_of_day="night",
                cast_present=cast_ids,
                primary_location=location_id,
                frame_ids=fids,
                provenance=_DEFAULT_PROV,
            )
        },
        frames=frames,
        frame_order=fids,
        beat_order=[scene_id],
    )


def make_minimal_v2_graph(
    *,
    project_id: str = "fixture-v2-inline",
    scene_id: str = "beat_001",
    frame_ids: Optional[Iterable[str]] = None,
    cast_ids: Optional[list[str]] = None,
    location_id: str = "loc_alley",
) -> NarrativeGraph:
    """Build a tiny v2 Scene→Beat→Frame graph (ids preserved for scene)."""
    fids = list(frame_ids or ("f_001", "f_002"))
    cast_ids = list(cast_ids or ["cast_nova"])
    true_beats: dict[str, BeatNode] = {}
    frames: dict[str, FrameNode] = {}
    beat_order: list[str] = []
    for i, fid in enumerate(fids):
        bid = true_beat_id_for_frame(fid)
        beat_order.append(bid)
        true_beats[bid] = BeatNode(
            beat_id=bid,
            node_kind="beat",
            parent_scene_id=scene_id,
            ordinal=i,
            frame_ids=[fid],
            cast_present=cast_ids,
            cast_in_frame=cast_ids,
            primary_location=location_id,
            what_happens=f"event for {fid}",
            line=f"event for {fid}",
            provenance=_DEFAULT_PROV,
        )
        frames[fid] = FrameNode(
            frame_id=fid,
            scene_id=scene_id,
            parent_beat_id=bid,
            sequence_index=i,
            cast_ids=cast_ids,
            location_id=location_id,
            provenance=_DEFAULT_PROV,
        )
    return NarrativeGraph(
        graph_schema_version=2,
        project=ProjectNode(
            project_id=project_id,
            title="V2 inline fixture",
            provenance=_DEFAULT_PROV,
        ),
        scene_nodes={
            scene_id: SceneNode(
                scene_id=scene_id,
                time_of_day="night",
                cast_present=cast_ids,
                primary_location=location_id,
                beat_ids=beat_order,
                provenance=_DEFAULT_PROV,
            )
        },
        beats=true_beats,
        frames=frames,
        frame_order=fids,
        beat_order=beat_order,
        scene_order_ids=[scene_id],
    )


__all__ = [
    "FIXTURES_ROOT",
    "GRAPH_V1_DIR",
    "GRAPH_V2_DIR",
    "V1_MINIMAL",
    "V2_MINIMAL",
    "assert_dual_read_invariants",
    "dual_read_summary",
    "load_graph_payload",
    "load_narrative_graph",
    "load_v1_minimal",
    "load_v2_minimal",
    "make_minimal_v1_graph",
    "make_minimal_v2_graph",
]
