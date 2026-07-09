"""MVP migrator: ontology v1 (beat-as-scene) → v2 (Scene → Beat → Frame).

Policy (locked Q-C): keep string ids — no mass rewrite of ``beat_001`` → ``scene_*``.
Type/kind distinguishes scene vs true beat.

MVP topology (preserves generation count):
  each legacy beat-as-scene → SceneNode (same id)
  each legacy Frame under it → one true Beat + same Frame as camera

Idempotent when already ``graph_schema_version >= 2``.

See docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md §13.3.
"""

from __future__ import annotations

from typing import Any, Mapping, MutableMapping, Union

from pipeline.graph.ontology import get_graph_schema_version
from pipeline.graph.schema import (
    GRAPH_ONTOLOGY_VERSION_V2,
    NarrativeGraph,
)

GraphInput = Union[NarrativeGraph, Mapping[str, Any], MutableMapping[str, Any]]


def true_beat_id_for_frame(frame_id: str) -> str:
    """Stable true-beat id derived from a legacy frame id (non-colliding with scene ids)."""
    fid = str(frame_id or "").strip()
    if not fid:
        return "b_unknown"
    if fid.startswith("b_"):
        return fid
    return f"b_{fid}"


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    try:
        return dict(value)
    except Exception:
        return {}


def _graph_to_payload(graph: GraphInput) -> dict[str, Any]:
    if isinstance(graph, NarrativeGraph):
        return graph.model_dump(mode="json")
    if isinstance(graph, Mapping):
        return dict(graph)
    raise TypeError(f"Expected NarrativeGraph or mapping, got {type(graph)!r}")


def _dialogue_gist(frame: Mapping[str, Any]) -> str:
    turns = frame.get("dialogue") or []
    lines: list[str] = []
    if isinstance(turns, list):
        for turn in turns:
            t = _as_dict(turn)
            text = str(t.get("text") or t.get("raw_line") or "").strip()
            if text:
                speaker = str(t.get("speaker_tag") or t.get("speaker") or "").strip()
                lines.append(f"{speaker}: {text}" if speaker else text)
    return " | ".join(lines[:3])


def _story_fields_from_frame(frame: Mapping[str, Any]) -> dict[str, Any]:
    """Copy story-ish fields onto the true Beat (leave camera/gen on Frame)."""
    cast_ids = list(frame.get("cast_ids") or [])
    if not cast_ids:
        for item in frame.get("cast_visible") or []:
            cid = _as_dict(item).get("cast_id")
            if cid:
                cast_ids.append(str(cid))
    prop_ids = list(frame.get("prop_ids") or [])
    if not prop_ids:
        for item in frame.get("prop_visible") or []:
            pid = _as_dict(item).get("prop_id")
            if pid:
                prop_ids.append(str(pid))

    what = str(
        frame.get("narrative_beat")
        or frame.get("action_summary")
        or frame.get("transition_action")
        or frame.get("frame_state")
        or ""
    ).strip()
    dialogue_gist = _dialogue_gist(frame)
    has_dialogue = bool(frame.get("is_dialogue") or dialogue_gist or frame.get("dialogue"))

    beat_type = ""
    if has_dialogue:
        beat_type = "dialogue"
    elif what:
        beat_type = "action"

    return {
        "what_happens": what,
        "line": what,
        "prose_span": str(frame.get("source_text") or "").strip(),
        "visual_flow_element": frame.get("visual_flow_element") or None,
        "has_dialogue": has_dialogue,
        "dialogue_gist": dialogue_gist,
        "cast_in_frame": cast_ids,
        "prop_in_frame": prop_ids,
        "beat_type": beat_type,
        "cast_present": list(cast_ids),
        "props_present": list(prop_ids),
    }


def migrate_v1_to_v2(
    graph: GraphInput,
    *,
    as_model: bool = True,
) -> Union[NarrativeGraph, dict[str, Any]]:
    """Migrate a v1 graph payload/model to ontology v2.

    Idempotent if already version ≥ 2. Preserves frame count and legacy scene ids.
    """
    payload = _graph_to_payload(graph)
    version = get_graph_schema_version(payload)
    if version >= GRAPH_ONTOLOGY_VERSION_V2:
        if as_model:
            if isinstance(graph, NarrativeGraph) and graph.graph_schema_version >= 2:
                return graph
            return NarrativeGraph.model_validate(payload)
        return payload

    beats_in = payload.get("beats") or {}
    if not isinstance(beats_in, dict):
        beats_in = {}
    frames_in = payload.get("frames") or {}
    if not isinstance(frames_in, dict):
        frames_in = {}

    beat_order = list(payload.get("beat_order") or [])
    if not beat_order:
        beat_order = list(beats_in.keys())

    frame_order = list(payload.get("frame_order") or [])
    if not frame_order:
        # Fall back to sequence_index / key order
        def _seq(item: tuple[str, Any]) -> int:
            data = _as_dict(item[1])
            try:
                return int(data.get("sequence_index") or 0)
            except (TypeError, ValueError):
                return 0

        frame_order = [fid for fid, _ in sorted(frames_in.items(), key=_seq)]

    # Index frames by legacy parent (scene) id
    frames_by_scene: dict[str, list[str]] = {}
    for frame_id in frame_order:
        raw = frames_in.get(frame_id)
        if raw is None:
            continue
        fdata = _as_dict(raw)
        parent = str(
            fdata.get("parent_beat_id")
            or fdata.get("beat_id")
            or fdata.get("scene_id")
            or ""
        ).strip()
        if not parent:
            # Orphan — attach later under a synthetic scene if needed
            parent = "__orphan__"
        frames_by_scene.setdefault(parent, []).append(frame_id)

    # Also include frames not in frame_order
    for frame_id, raw in frames_in.items():
        if frame_id in {fid for ids in frames_by_scene.values() for fid in ids}:
            continue
        fdata = _as_dict(raw)
        parent = str(
            fdata.get("parent_beat_id")
            or fdata.get("beat_id")
            or fdata.get("scene_id")
            or "__orphan__"
        ).strip() or "__orphan__"
        frames_by_scene.setdefault(parent, []).append(frame_id)

    scene_nodes: dict[str, dict[str, Any]] = {}
    true_beats: dict[str, dict[str, Any]] = {}
    new_frames: dict[str, dict[str, Any]] = {}
    scene_order_ids: list[str] = []
    true_beat_order: list[str] = []

    # Walk legacy beat-as-scene in order
    for scene_id in beat_order:
        legacy = _as_dict(beats_in.get(scene_id))
        if not legacy and scene_id not in frames_by_scene:
            continue
        if not legacy:
            legacy = {"beat_id": scene_id, "frame_ids": frames_by_scene.get(scene_id, [])}

        # Prefer frame list from legacy.frame_ids, else index
        legacy_frame_ids = list(legacy.get("frame_ids") or [])
        if not legacy_frame_ids:
            legacy_frame_ids = list(frames_by_scene.get(scene_id, []))
        else:
            # Stable union with any extras indexed under this scene
            extras = [fid for fid in frames_by_scene.get(scene_id, []) if fid not in legacy_frame_ids]
            legacy_frame_ids = legacy_frame_ids + extras

        beat_ids_for_scene: list[str] = []
        for ordinal, frame_id in enumerate(legacy_frame_ids):
            raw_frame = frames_in.get(frame_id)
            if raw_frame is None:
                continue
            fdata = _as_dict(raw_frame)
            tbeat_id = true_beat_id_for_frame(frame_id)
            # Avoid collision with a scene that happens to use the same id
            if tbeat_id == scene_id or tbeat_id in scene_nodes:
                tbeat_id = f"b_evt_{frame_id}"
            if tbeat_id in true_beats:
                # Collision: disambiguate
                tbeat_id = f"b_evt_{frame_id}_{ordinal}"

            story = _story_fields_from_frame(fdata)
            provenance = _as_dict(fdata.get("provenance")) or _as_dict(legacy.get("provenance"))
            if not provenance.get("source_prose_chunk"):
                provenance = {
                    "source_prose_chunk": f"(migrated beat for {frame_id})",
                    "generated_by": "migrate_v1_to_v2",
                }

            true_beat = {
                "beat_id": tbeat_id,
                "node_kind": "beat",
                "parent_scene_id": scene_id,
                "ordinal": ordinal,
                "time_of_day": str(
                    fdata.get("time_of_day") or legacy.get("time_of_day") or ""
                ),
                "primary_location": str(
                    fdata.get("location_id") or legacy.get("primary_location") or ""
                ),
                "frame_ids": [frame_id],
                "staging_plan": legacy.get("staging_plan") or {},
                "provenance": provenance,
                "field_provenance": _as_dict(fdata.get("field_provenance")),
                **story,
            }
            true_beats[tbeat_id] = true_beat
            true_beat_order.append(tbeat_id)
            beat_ids_for_scene.append(tbeat_id)

            # Frame: parent_beat_id → true beat; scene_id → legacy scene id
            fdata["parent_beat_id"] = tbeat_id
            fdata["scene_id"] = scene_id
            if not _as_dict(fdata.get("provenance")).get("source_prose_chunk"):
                fdata["provenance"] = {
                    "source_prose_chunk": f"(migrated frame {frame_id})",
                    "generated_by": "migrate_v1_to_v2",
                }
            new_frames[frame_id] = fdata

        scene_prov = _as_dict(legacy.get("provenance"))
        if not scene_prov.get("source_prose_chunk"):
            scene_prov = {
                "source_prose_chunk": f"(migrated scene {scene_id})",
                "generated_by": "migrate_v1_to_v2",
            }
        scene_nodes[scene_id] = {
            "scene_id": scene_id,
            "title": str(legacy.get("title") or ""),
            "time_of_day": str(legacy.get("time_of_day") or ""),
            "primary_location": str(legacy.get("primary_location") or legacy.get("location_id") or ""),
            "cast_present": list(legacy.get("cast_present") or []),
            "props_present": list(legacy.get("props_present") or []),
            "beat_ids": beat_ids_for_scene,
            # Q1 narrative fields from legacy beat-as-scene
            "scene_intent": str(
                legacy.get("scene_intent") or legacy.get("beat_intent") or ""
            ),
            "entry_state": str(
                legacy.get("entry_state") or legacy.get("entry_conditions") or ""
            ),
            "exit_state": str(
                legacy.get("exit_state") or legacy.get("exit_conditions") or ""
            ),
            "arc_position": str(legacy.get("arc_position") or ""),
            "provenance": scene_prov,
            "field_provenance": _as_dict(legacy.get("field_provenance")),
        }
        scene_order_ids.append(scene_id)

    # Orphan frames (no legacy beat parent)
    orphan_ids = frames_by_scene.get("__orphan__") or []
    if orphan_ids:
        orphan_scene_id = "beat_orphan"
        # Don't collide with an existing scene id
        if orphan_scene_id in scene_nodes:
            orphan_scene_id = "__orphan_scene__"
        beat_ids_for_scene = []
        for ordinal, frame_id in enumerate(orphan_ids):
            raw_frame = frames_in.get(frame_id)
            if raw_frame is None:
                continue
            fdata = _as_dict(raw_frame)
            tbeat_id = true_beat_id_for_frame(frame_id)
            if tbeat_id in true_beats or tbeat_id in scene_nodes:
                tbeat_id = f"b_evt_{frame_id}_{ordinal}"
            story = _story_fields_from_frame(fdata)
            provenance = _as_dict(fdata.get("provenance"))
            if not provenance.get("source_prose_chunk"):
                provenance = {
                    "source_prose_chunk": f"(migrated orphan beat for {frame_id})",
                    "generated_by": "migrate_v1_to_v2",
                }
            true_beats[tbeat_id] = {
                "beat_id": tbeat_id,
                "node_kind": "beat",
                "parent_scene_id": orphan_scene_id,
                "ordinal": ordinal,
                "frame_ids": [frame_id],
                "provenance": provenance,
                **story,
            }
            true_beat_order.append(tbeat_id)
            beat_ids_for_scene.append(tbeat_id)
            fdata["parent_beat_id"] = tbeat_id
            fdata["scene_id"] = orphan_scene_id
            new_frames[frame_id] = fdata

        scene_nodes[orphan_scene_id] = {
            "scene_id": orphan_scene_id,
            "beat_ids": beat_ids_for_scene,
            "provenance": {
                "source_prose_chunk": "(migrated orphan scene)",
                "generated_by": "migrate_v1_to_v2",
            },
        }
        scene_order_ids.append(orphan_scene_id)

    # Preserve any frames that somehow were not rewritten
    for frame_id, raw in frames_in.items():
        if frame_id not in new_frames:
            new_frames[frame_id] = _as_dict(raw)

    out = dict(payload)
    out["graph_schema_version"] = GRAPH_ONTOLOGY_VERSION_V2
    out["scene_nodes"] = scene_nodes
    out["beats"] = true_beats
    out["frames"] = new_frames
    out["beat_order"] = true_beat_order
    out["scene_order_ids"] = scene_order_ids
    out["frame_order"] = [fid for fid in frame_order if fid in new_frames] or list(new_frames.keys())

    # Drop legacy dual-key if present so load path does not fold scenes→beats
    out.pop("scenes", None)
    out.pop("scene_order", None)

    seeded = out.get("seeded_domains")
    if isinstance(seeded, dict):
        seeded = dict(seeded)
        seeded["scenes"] = True
        seeded["beats"] = True
        out["seeded_domains"] = seeded

    if as_model:
        return NarrativeGraph.model_validate(out)
    return out


__all__ = [
    "migrate_v1_to_v2",
    "true_beat_id_for_frame",
]
