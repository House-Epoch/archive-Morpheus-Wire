"""Ontology dual-read helpers for Scene → Beat → Frame.

Live graphs are ontology v1 (beat-as-scene). Target is v2 (SceneNode → true
BeatNode → FrameNode=camera). Callers should prefer these helpers over raw
``graph.beats`` when they mean "scene" or "true beat".

See docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md §13 and
docs/stage1_graph_first_redesign.md §4.6.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterator, Mapping, Union

from pipeline.graph.schema import (
    GRAPH_ONTOLOGY_VERSION_V1,
    GRAPH_ONTOLOGY_VERSION_V2,
)

# Highest ontology version this worker build understands. Graphs above this
# must fail closed with GRAPH_VERSION_UNSUPPORTED (no silent half-run).
WORKER_MAX_GRAPH_SCHEMA_VERSION = max(
    1,
    int(os.getenv("MORPHEUSWIRE_WORKER_MAX_GRAPH_SCHEMA_VERSION") or str(GRAPH_ONTOLOGY_VERSION_V2)),
)

GRAPH_VERSION_UNSUPPORTED = "GRAPH_VERSION_UNSUPPORTED"

GraphLike = Any  # NarrativeGraph | Mapping


class GraphVersionUnsupportedError(RuntimeError):
    """Raised when graph_schema_version exceeds WORKER_MAX_GRAPH_SCHEMA_VERSION."""

    code = GRAPH_VERSION_UNSUPPORTED

    def __init__(self, version: int, *, max_version: int | None = None) -> None:
        self.version = int(version)
        self.max_version = int(
            max_version if max_version is not None else WORKER_MAX_GRAPH_SCHEMA_VERSION
        )
        super().__init__(
            f"{GRAPH_VERSION_UNSUPPORTED}: graph_schema_version={self.version} "
            f"exceeds worker max {self.max_version}"
        )


def get_graph_schema_version(graph: GraphLike) -> int:
    """Return ontology version; missing ⇒ 1."""
    if graph is None:
        return GRAPH_ONTOLOGY_VERSION_V1
    if isinstance(graph, Mapping):
        raw = graph.get("graph_schema_version", None)
    else:
        raw = getattr(graph, "graph_schema_version", None)
    if raw is None or raw == "":
        return GRAPH_ONTOLOGY_VERSION_V1
    try:
        return int(raw)
    except (TypeError, ValueError):
        return GRAPH_ONTOLOGY_VERSION_V1


def peek_graph_schema_version(source: Union[str, Path, Mapping[str, Any], None]) -> int:
    """Read ontology version from a path or raw payload without full validation."""
    if source is None:
        return GRAPH_ONTOLOGY_VERSION_V1
    if isinstance(source, Mapping):
        return get_graph_schema_version(source)
    path = Path(source)
    if not path.is_file():
        return GRAPH_ONTOLOGY_VERSION_V1
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return GRAPH_ONTOLOGY_VERSION_V1
    if not isinstance(raw, dict):
        return GRAPH_ONTOLOGY_VERSION_V1
    return get_graph_schema_version(raw)


def assert_graph_schema_supported(
    version: int,
    *,
    max_version: int | None = None,
) -> None:
    """Fail closed if version is newer than this worker understands."""
    ceiling = int(max_version if max_version is not None else WORKER_MAX_GRAPH_SCHEMA_VERSION)
    if int(version) > ceiling:
        raise GraphVersionUnsupportedError(version, max_version=ceiling)


def _registry(graph: GraphLike, name: str) -> Mapping[str, Any]:
    if isinstance(graph, Mapping):
        value = graph.get(name) or {}
    else:
        value = getattr(graph, name, None) or {}
    return value if isinstance(value, Mapping) else {}


def _node_id(node: Any, *keys: str) -> str:
    if isinstance(node, Mapping):
        for key in keys:
            val = node.get(key)
            if val:
                return str(val)
        return ""
    for key in keys:
        val = getattr(node, key, None)
        if val:
            return str(val)
    return ""


def _node_kind(node: Any) -> str:
    if isinstance(node, Mapping):
        kind = str(node.get("node_kind") or "").strip().lower()
        parent = str(node.get("parent_scene_id") or "").strip()
        beat_id = str(node.get("beat_id") or "").strip()
    else:
        kind = str(getattr(node, "node_kind", "") or "").strip().lower()
        parent = str(getattr(node, "parent_scene_id", "") or "").strip()
        beat_id = str(getattr(node, "beat_id", "") or "").strip()
        if hasattr(node, "is_true_beat"):
            try:
                if node.is_true_beat:
                    return "beat"
                if getattr(node, "is_scene_shaped", False):
                    return "scene"
            except Exception:
                pass
    if kind in {"beat", "true_beat", "event"}:
        return "beat"
    if kind == "scene":
        return "scene"
    if parent and parent != beat_id:
        return "beat"
    return "scene"


def iter_scenes(graph: GraphLike) -> Iterator[tuple[str, Any]]:
    """Yield (scene_id, node) for ontology scenes.

    v2: ``scene_nodes`` (or dual-read ``scenes`` when SceneNode registry filled).
    v1: scene-shaped entries in ``beats`` (legacy beat-as-scene).
    """
    version = get_graph_schema_version(graph)
    scene_nodes = _registry(graph, "scene_nodes")
    if version >= GRAPH_ONTOLOGY_VERSION_V2 and scene_nodes:
        for scene_id, node in scene_nodes.items():
            sid = _node_id(node, "scene_id", "beat_id") or str(scene_id)
            yield sid, node
        return

    # Dual-read: prefer property-style scenes when it is not just beats alias
    if not isinstance(graph, Mapping):
        scenes_prop = getattr(graph, "scenes", None)
        if (
            version >= GRAPH_ONTOLOGY_VERSION_V2
            and isinstance(scenes_prop, Mapping)
            and scenes_prop is not getattr(graph, "beats", None)
        ):
            for scene_id, node in scenes_prop.items():
                sid = _node_id(node, "scene_id", "beat_id") or str(scene_id)
                yield sid, node
            return

    beats = _registry(graph, "beats")
    order: list[str] = []
    if isinstance(graph, Mapping):
        order = list(graph.get("beat_order") or graph.get("scene_order") or [])
    else:
        order = list(getattr(graph, "beat_order", None) or getattr(graph, "scene_order", None) or [])

    seen: set[str] = set()
    for beat_id in order:
        node = beats.get(beat_id)
        if node is None:
            continue
        if _node_kind(node) == "beat":
            continue
        sid = _node_id(node, "beat_id", "scene_id") or str(beat_id)
        seen.add(str(beat_id))
        yield sid, node

    for beat_id, node in beats.items():
        if str(beat_id) in seen:
            continue
        if _node_kind(node) == "beat":
            continue
        sid = _node_id(node, "beat_id", "scene_id") or str(beat_id)
        yield sid, node


def iter_beats(graph: GraphLike) -> Iterator[tuple[str, Any]]:
    """Yield (beat_id, node) for **true** beats.

    v2: beat registry entries with ``node_kind=beat`` (or parent_scene_id set).
    v1: empty — live graphs have no true-beat layer (frames hang under scenes).
    """
    version = get_graph_schema_version(graph)
    beats = _registry(graph, "beats")
    if version < GRAPH_ONTOLOGY_VERSION_V2:
        # v1: all beats are scene-shaped; no true-beat layer.
        # Still surface explicitly marked true beats if a partial migrate ran.
        for beat_id, node in beats.items():
            if _node_kind(node) == "beat":
                yield _node_id(node, "beat_id") or str(beat_id), node
        return

    order: list[str] = []
    if isinstance(graph, Mapping):
        order = list(graph.get("beat_order") or [])
    else:
        order = list(getattr(graph, "beat_order", None) or [])

    seen: set[str] = set()
    for beat_id in order:
        node = beats.get(beat_id)
        if node is None:
            continue
        if _node_kind(node) != "beat":
            continue
        bid = _node_id(node, "beat_id") or str(beat_id)
        seen.add(str(beat_id))
        yield bid, node

    for beat_id, node in beats.items():
        if str(beat_id) in seen:
            continue
        if _node_kind(node) != "beat":
            continue
        yield _node_id(node, "beat_id") or str(beat_id), node


def iter_frames(graph: GraphLike) -> Iterator[tuple[str, Any]]:
    """Yield (frame_id, node) in frame_order when available."""
    frames = _registry(graph, "frames")
    if isinstance(graph, Mapping):
        order = list(graph.get("frame_order") or [])
    else:
        order = list(getattr(graph, "frame_order", None) or [])

    seen: set[str] = set()
    for frame_id in order:
        node = frames.get(frame_id)
        if node is None:
            continue
        fid = _node_id(node, "frame_id") or str(frame_id)
        seen.add(str(frame_id))
        yield fid, node

    for frame_id, node in frames.items():
        if str(frame_id) in seen:
            continue
        yield _node_id(node, "frame_id") or str(frame_id), node


def resolve_scene_id(graph: GraphLike, node_or_id: Any) -> str:
    """Resolve a scene id from a scene/beat/frame id or node.

    v1: beat-as-scene ids are scene ids; frame.parent_beat_id means scene.
    v2: prefer frame.scene_id / beat.parent_scene_id / scene registry.
    """
    version = get_graph_schema_version(graph)

    if node_or_id is None:
        return ""

    # Already a node object / mapping
    if not isinstance(node_or_id, str):
        node = node_or_id
        # Frame-like
        scene_id = _node_id(node, "scene_id")
        parent_beat = _node_id(node, "parent_beat_id", "beat_id")
        frame_id = _node_id(node, "frame_id")
        if frame_id or (scene_id and parent_beat):
            if version >= GRAPH_ONTOLOGY_VERSION_V2 and scene_id:
                return scene_id
            # v1: parent_beat_id / scene_id both mean scene
            return scene_id or parent_beat
        # Beat-like
        if _node_kind(node) == "beat":
            parent = ""
            if isinstance(node, Mapping):
                parent = str(node.get("parent_scene_id") or "").strip()
            else:
                parent = str(getattr(node, "parent_scene_id", "") or "").strip()
            if parent:
                return parent
            return _node_id(node, "scene_id", "beat_id")
        # Scene-like
        return _node_id(node, "scene_id", "beat_id")

    node_id = str(node_or_id).strip()
    if not node_id:
        return ""

    scene_nodes = _registry(graph, "scene_nodes")
    if node_id in scene_nodes:
        return node_id

    beats = _registry(graph, "beats")
    if node_id in beats:
        node = beats[node_id]
        if _node_kind(node) == "beat":
            if isinstance(node, Mapping):
                parent = str(node.get("parent_scene_id") or "").strip()
            else:
                parent = str(getattr(node, "parent_scene_id", "") or "").strip()
            if parent:
                return parent
            # True beat without parent — fall through
            return ""
        # Scene-shaped beat: id is the scene id
        return node_id

    frames = _registry(graph, "frames")
    if node_id in frames:
        frame = frames[node_id]
        scene_id = _node_id(frame, "scene_id")
        parent_beat = _node_id(frame, "parent_beat_id", "beat_id")
        if version >= GRAPH_ONTOLOGY_VERSION_V2 and scene_id:
            # Prefer scene_id when it points at a known scene or differs from parent beat
            if scene_id in scene_nodes or scene_id in beats or scene_id != parent_beat:
                return scene_id
            return scene_id
        # v1: parent_beat_id means scene
        return scene_id or parent_beat

    return node_id


def resolve_parent_beat_id(graph: GraphLike, frame: Any) -> str:
    """Parent linkage for a frame.

    v1: parent_beat_id means the scene (beat-as-scene).
    v2: parent_beat_id means the true beat; scene is frame.scene_id.
    """
    if frame is None:
        return ""
    if isinstance(frame, str):
        frames = _registry(graph, "frames")
        frame = frames.get(frame)
        if frame is None:
            return ""
    return _node_id(frame, "parent_beat_id", "beat_id")


def frame_scene_id(graph: GraphLike, frame: Any) -> str:
    """Scene for a frame under dual-read rules."""
    return resolve_scene_id(graph, frame)


def is_ontology_v2(graph: GraphLike) -> bool:
    return get_graph_schema_version(graph) >= GRAPH_ONTOLOGY_VERSION_V2


__all__ = [
    "GRAPH_ONTOLOGY_VERSION_V1",
    "GRAPH_ONTOLOGY_VERSION_V2",
    "GRAPH_VERSION_UNSUPPORTED",
    "WORKER_MAX_GRAPH_SCHEMA_VERSION",
    "GraphVersionUnsupportedError",
    "assert_graph_schema_supported",
    "frame_scene_id",
    "get_graph_schema_version",
    "is_ontology_v2",
    "iter_beats",
    "iter_frames",
    "iter_scenes",
    "peek_graph_schema_version",
    "resolve_parent_beat_id",
    "resolve_scene_id",
]
