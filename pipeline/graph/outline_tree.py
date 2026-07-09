"""G-H1 — Studio outline tree: Scenes → Beats → Cameras (frames).

Builds a dual-read 3-level tree for the outline gate using ontology helpers.
Live v1 graphs (beat-as-scene) emit a **virtual primary beat** under each
scene so the tree always has three levels; v2 uses true beats.

Gate A/B status is merged from ``spatial/gates.json`` when ``project_dir``
is provided (see ``pipeline.spatial.gates``).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping, Optional

from pipeline.graph.ontology import (
    get_graph_schema_version,
    iter_beats,
    iter_frames,
    iter_scenes,
    resolve_parent_beat_id,
    resolve_scene_id,
)

# Marker for v1 dual-read: one synthetic beat under each scene-shaped node.
VIRTUAL_BEAT_SUFFIX = "__primary"


def virtual_primary_beat_id(scene_id: str) -> str:
    return f"{scene_id}{VIRTUAL_BEAT_SUFFIX}"


def is_virtual_beat_id(beat_id: str) -> bool:
    return str(beat_id or "").endswith(VIRTUAL_BEAT_SUFFIX)


def _attr(node: Any, *keys: str, default: Any = "") -> Any:
    if node is None:
        return default
    if isinstance(node, Mapping):
        for key in keys:
            if key in node and node[key] is not None and node[key] != "":
                return node[key]
        return default
    for key in keys:
        val = getattr(node, key, None)
        if val is not None and val != "":
            return val
    return default


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _act_frame_preview(frame: Any, project_dir: Optional[Path] = None) -> dict[str, Any]:
    """POV / plan paths for camera leaf when act_frame is present."""
    raw = _attr(frame, "act_frame", default=None)
    if isinstance(raw, Mapping):
        act = dict(raw)
    elif raw is not None and hasattr(raw, "model_dump"):
        try:
            act = raw.model_dump(mode="json")
        except Exception:  # noqa: BLE001
            act = {}
    else:
        act = {}

    pov = str(act.get("pov_path") or act.get("povPath") or "").strip()
    plan = str(act.get("plan_path") or act.get("planPath") or "").strip()
    status = str(act.get("status") or "").strip()
    path = str(act.get("act_frame_path") or act.get("actFramePath") or "").strip()
    storage_key = str(act.get("storage_key") or act.get("storageKey") or "").strip()

    if project_dir is not None and (not pov or not plan or not path):
        try:
            from pipeline.spatial.act_frame import (
                act_frame_path as _afp,
                load_act_frame,
            )

            scene_id = str(_attr(frame, "scene_id", default="") or "")
            beat_id = str(
                _attr(frame, "parent_beat_id", "beat_id", default="") or scene_id
            )
            frame_id = str(_attr(frame, "frame_id", default="") or "")
            if frame_id:
                payload = load_act_frame(
                    project_dir,
                    scene_id=scene_id or "scene",
                    beat_id=beat_id or scene_id or "beat",
                    frame_id=frame_id,
                )
                if payload is not None:
                    if not pov:
                        pov = str(getattr(payload, "pov_path", "") or "")
                    if not plan:
                        plan = str(getattr(payload, "plan_path", "") or "")
                    if not path:
                        p = _afp(
                            project_dir,
                            scene_id=scene_id or "scene",
                            beat_id=beat_id or scene_id or "beat",
                            frame_id=frame_id,
                        )
                        try:
                            path = str(p.relative_to(project_dir)).replace("\\", "/")
                        except ValueError:
                            path = str(p)
                    if not status:
                        status = "stamped" if pov or plan else "draft"
        except Exception:  # noqa: BLE001 — preview is advisory
            pass

    return {
        "status": status or ("ready" if (pov or plan or path or storage_key) else "none"),
        "povPath": pov,
        "planPath": plan,
        "actFramePath": path,
        "storageKey": storage_key,
        "hasPovPreview": bool(pov),
    }


def _camera_node(
    graph: Any,
    frame_id: str,
    frame: Any,
    *,
    local_index: int,
    project_dir: Optional[Path] = None,
) -> dict[str, Any]:
    description = str(
        _attr(
            frame,
            "shot_description",
            "action_summary",
            "narrative_beat",
            "background_visual_description",
            default="",
        )
        or ""
    ).strip()
    rank = int(_attr(frame, "rank", "camera_rank", "local_frame", default=local_index) or local_index)
    if rank < 1:
        rank = local_index
    is_hero = _attr(frame, "is_hero_camera", "isHeroCamera", default=None)
    if is_hero is None:
        is_hero = rank == 1
    include_video = _attr(frame, "include_in_video", "includeInVideo", default=None)
    if include_video is None:
        include_video = bool(is_hero)
    return {
        "id": frame_id,
        "kind": "camera",
        "frameId": frame_id,
        "localFrame": local_index,
        "rank": rank,
        "isHeroCamera": bool(is_hero),
        "includeInVideo": bool(include_video),
        "title": description[:80] if description else f"Camera {local_index}",
        "description": description,
        "shotType": str(_attr(frame, "shot_type", "shotType", default="") or ""),
        "cameraFacing": str(_attr(frame, "camera_facing", "cameraFacing", default="") or ""),
        "sceneId": resolve_scene_id(graph, frame) or resolve_scene_id(graph, frame_id),
        "parentBeatId": resolve_parent_beat_id(graph, frame)
        or str(_attr(frame, "parent_beat_id", "beat_id", default="") or ""),
        "actFrame": _act_frame_preview(frame, project_dir),
    }


def _narrative_descriptor(node: Any, *, title: str = "") -> str:
    """Prefer a readable story line for Script/Outline cards (beats, not frames).

    ``what_happens`` is often just a chapter heading after extract packing;
    fall back to ``prose_span`` / ``line`` when the primary field is thin.
    """
    title_s = (title or str(_attr(node, "title", default="") or "")).strip()
    what = str(
        _attr(node, "what_happens", "whatHappens", "line", "summary", default="") or ""
    ).strip()
    prose = str(_attr(node, "prose_span", "proseSpan", "source_span", default="") or "").strip()
    line = str(_attr(node, "line", "shorthand_line", "shorthandLine", default="") or "").strip()

    def _clean(text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()

    what_c = _clean(what)
    prose_c = _clean(prose)
    line_c = _clean(line)
    title_l = title_s.lower()

    def _too_thin(text: str) -> bool:
        if not text:
            return True
        t = text.lower()
        if title_l and (t == title_l or t.startswith(title_l) and len(text) < len(title_s) + 24):
            return True
        if re.match(r"^chapter\s+\d+", t) and len(text) < 80:
            return True
        if len(text) < 36:
            return True
        return False

    def _strip_heading_prefix(text: str) -> str:
        t = (text or "").strip()
        if not t:
            return t
        # Prefer split after short chapter heading (double-space, newline, or
        # title-case heading followed by a new sentence).
        m = re.match(
            r"^(Chapter\s+\d+(?:\s*[:.—-]\s*[A-Za-z0-9][\w'’& -]{0,48})?)"
            r"(?:\s{2,}|\s*[\n\r]+\s*)(.+)$",
            t,
            flags=re.I | re.S,
        )
        if m and len(m.group(1)) <= 64 and len(m.group(2).strip()) >= 36:
            return m.group(2).strip()
        m2 = re.match(
            r"^(Chapter\s+\d+\s*[:.—-]\s*"
            r"[A-Z][\w'’&-]*(?:\s+[A-Z][\w'’&-]*){0,3})\s+"
            r"((?:The|A|An|Day|It|She|He|They|We|I|But|Then|[“\"‘']).+)$",
            t,
        )
        if m2 and len(m2.group(1)) <= 64 and len(m2.group(2).strip()) >= 36:
            return m2.group(2).strip()
        # Exact title / "Title · beat N" prefix only (never eat into the sentence).
        core = re.sub(r"\s*[·•]\s*beat\s+\d+\s*$", "", title_s, flags=re.I).strip()
        for prefix in (title_s, core):
            if prefix and len(prefix) >= 4 and t.lower().startswith(prefix.lower()):
                rest = t[len(prefix) :].lstrip(" :.—-\t")
                if len(rest) >= 36:
                    return rest
        return t

    if not _too_thin(what_c):
        return what_c[:600]
    if not _too_thin(line_c) and line_c != what_c:
        return line_c[:600]
    if prose_c:
        return _strip_heading_prefix(prose_c)[:600]
    return what_c or line_c or title_s


def _beat_payload(
    beat_id: str,
    node: Any,
    *,
    number: int,
    cameras: list[dict[str, Any]],
    virtual: bool = False,
    parent_scene_id: str = "",
) -> dict[str, Any]:
    title = str(_attr(node, "title", default="") or "").strip()
    if not title:
        title = "Primary beat" if virtual else beat_id
    intent = str(
        _attr(node, "beat_intent", "scene_intent", "beatIntent", "sceneIntent", default="")
        or ""
    ).strip()
    entry = str(_attr(node, "entry_state", "entry_conditions", default="") or "").strip()
    exit_s = str(_attr(node, "exit_state", "exit_conditions", default="") or "").strip()
    what_happens = _narrative_descriptor(node, title=title)
    line = str(_attr(node, "line", "shorthand_line", "shorthandLine", default="") or "").strip()
    prose_span = str(_attr(node, "prose_span", "proseSpan", default="") or "").strip()
    # Dialogue gists for script UI (not camera leaves)
    dialogue_raw = _attr(node, "dialogue_gist", "dialogue_lines", "dialogueGist", default=[])
    dialogue_gist: list[Any] = list(dialogue_raw) if isinstance(dialogue_raw, list) else []
    return {
        "id": beat_id,
        "kind": "beat",
        "beatId": beat_id,
        "number": number,
        "title": title,
        "virtual": virtual,
        "parentSceneId": parent_scene_id
        or str(_attr(node, "parent_scene_id", "scene_id", default="") or ""),
        "beatIntent": intent,
        "entryState": entry,
        "exitState": exit_s,
        "whatHappens": what_happens,
        "line": line,
        "proseSpan": prose_span[:800] if prose_span else "",
        "dialogueGist": dialogue_gist,
        "timeOfDay": str(_attr(node, "time_of_day", "timeOfDay", default="") or "") or None,
        "locationId": str(
            _attr(node, "primary_location", "location_id", "locationId", default="") or ""
        ),
        "castPresent": _str_list(_attr(node, "cast_present", "castPresent", default=[])),
        "propsPresent": _str_list(_attr(node, "props_present", "propsPresent", default=[])),
        "cameraCount": len(cameras),
        "cameras": cameras,
    }


def _scene_payload(
    scene_id: str,
    node: Any,
    *,
    number: int,
    beats: list[dict[str, Any]],
    gate_a: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    title = str(_attr(node, "title", default="") or "").strip() or scene_id
    intent = str(
        _attr(node, "scene_intent", "beat_intent", "sceneIntent", "beatIntent", default="")
        or ""
    ).strip()
    entry = str(_attr(node, "entry_state", "entry_conditions", default="") or "").strip()
    exit_s = str(_attr(node, "exit_state", "exit_conditions", default="") or "").strip()
    camera_count = sum(int(b.get("cameraCount") or 0) for b in beats)
    scene_blurb = intent or _narrative_descriptor(node, title=title)
    return {
        "id": scene_id,
        "kind": "scene",
        "sceneId": scene_id,
        "number": number,
        "title": title,
        "sceneIntent": intent or scene_blurb[:240],
        "entryState": entry,
        "exitState": exit_s,
        "whatHappens": scene_blurb,
        "timeOfDay": str(_attr(node, "time_of_day", "timeOfDay", default="") or "") or None,
        "locationId": str(
            _attr(node, "primary_location", "location_id", "locationId", default="") or ""
        ),
        "castPresent": _str_list(_attr(node, "cast_present", "castPresent", default=[])),
        "propsPresent": _str_list(_attr(node, "props_present", "propsPresent", default=[])),
        "beatCount": len(beats),
        "cameraCount": camera_count,
        "gateA": gate_a
        or {
            "status": "pending",
            "approvedAt": None,
            "mapcogScopeStatus": "none",
            "mapcogScopeRef": "",
            "warnings": [],
        },
        "beats": beats,
    }


def _frames_by_scene_and_beat(
    graph: Any,
) -> tuple[dict[str, list[tuple[str, Any]]], dict[str, list[tuple[str, Any]]]]:
    """Index frames by scene id and by parent beat id."""
    by_scene: dict[str, list[tuple[str, Any]]] = {}
    by_beat: dict[str, list[tuple[str, Any]]] = {}
    for frame_id, frame in iter_frames(graph):
        scene_id = resolve_scene_id(graph, frame) or resolve_scene_id(graph, frame_id)
        parent = resolve_parent_beat_id(graph, frame) or scene_id
        if scene_id:
            by_scene.setdefault(scene_id, []).append((frame_id, frame))
        if parent:
            by_beat.setdefault(parent, []).append((frame_id, frame))
    return by_scene, by_beat


def build_outline_tree(
    graph: Any,
    *,
    project_dir: Optional[Path | str] = None,
    gate_state: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Build Scenes → Beats → Cameras tree for Studio / workspace API.

    Parameters
    ----------
    graph:
        NarrativeGraph model or dict payload.
    project_dir:
        Optional project root for act_frame POV path resolution + gate load.
    gate_state:
        Optional preloaded ``spatial/gates.json`` (skips disk read).
    """
    root = Path(project_dir) if project_dir else None
    version = get_graph_schema_version(graph)

    if gate_state is None and root is not None:
        try:
            from pipeline.spatial.gates import load_gate_state

            gate_state = load_gate_state(root)
        except Exception:  # noqa: BLE001
            gate_state = {}
    gate_state = gate_state if isinstance(gate_state, Mapping) else {}

    scenes_gate = gate_state.get("scenes") if isinstance(gate_state.get("scenes"), Mapping) else {}
    gate_b = gate_state.get("gateB") if isinstance(gate_state.get("gateB"), Mapping) else {}

    frames_by_scene, frames_by_beat = _frames_by_scene_and_beat(graph)

    # True beats grouped by parent scene
    beats_by_scene: dict[str, list[tuple[str, Any]]] = {}
    for beat_id, beat in iter_beats(graph):
        parent = str(_attr(beat, "parent_scene_id", "scene_id", default="") or "").strip()
        if not parent:
            parent = resolve_scene_id(graph, beat) or resolve_scene_id(graph, beat_id)
        if not parent:
            continue
        beats_by_scene.setdefault(parent, []).append((beat_id, beat))

    scene_nodes = list(iter_scenes(graph))
    tree_scenes: list[dict[str, Any]] = []

    for index, (scene_id, scene_node) in enumerate(scene_nodes, start=1):
        true_beats = beats_by_scene.get(scene_id) or []
        beat_payloads: list[dict[str, Any]] = []

        if true_beats:
            for b_index, (beat_id, beat_node) in enumerate(true_beats, start=1):
                raw_frames = frames_by_beat.get(beat_id) or []
                cameras = [
                    _camera_node(
                        graph,
                        fid,
                        fnode,
                        local_index=i,
                        project_dir=root,
                    )
                    for i, (fid, fnode) in enumerate(raw_frames, start=1)
                ]
                beat_payloads.append(
                    _beat_payload(
                        beat_id,
                        beat_node,
                        number=b_index,
                        cameras=cameras,
                        virtual=False,
                        parent_scene_id=scene_id,
                    )
                )
        else:
            # v1 dual-read: no true-beat layer — virtual primary beat holds cameras
            raw_frames = frames_by_scene.get(scene_id) or frames_by_beat.get(scene_id) or []
            cameras = [
                _camera_node(
                    graph,
                    fid,
                    fnode,
                    local_index=i,
                    project_dir=root,
                )
                for i, (fid, fnode) in enumerate(raw_frames, start=1)
            ]
            v_id = virtual_primary_beat_id(scene_id)
            beat_payloads.append(
                _beat_payload(
                    v_id,
                    scene_node,
                    number=1,
                    cameras=cameras,
                    virtual=True,
                    parent_scene_id=scene_id,
                )
            )

        scene_gate = scenes_gate.get(scene_id) if isinstance(scenes_gate.get(scene_id), Mapping) else {}
        gate_a = {
            "status": str(scene_gate.get("status") or "pending"),
            "approvedAt": scene_gate.get("approvedAt"),
            "mapcogScopeStatus": str(
                scene_gate.get("mapcogScopeStatus") or scene_gate.get("mapcog_scope_status") or "none"
            ),
            "mapcogScopeRef": str(
                scene_gate.get("mapcogScopeRef") or scene_gate.get("mapcog_scope_ref") or ""
            ),
            "warnings": list(scene_gate.get("warnings") or []),
            "autoS0": bool(scene_gate.get("autoS0", scene_gate.get("status") == "approved")),
        }

        tree_scenes.append(
            _scene_payload(
                scene_id,
                scene_node,
                number=index,
                beats=beat_payloads,
                gate_a=gate_a,
            )
        )

    # Counts for Studio chips
    total_beats = sum(int(s.get("beatCount") or 0) for s in tree_scenes)
    total_cameras = sum(int(s.get("cameraCount") or 0) for s in tree_scenes)

    world_version = str(
        gate_b.get("worldVersion") or gate_b.get("world_version") or ""
    ).strip()
    gate_b_status = str(gate_b.get("status") or "pending")
    if not gate_b_status:
        gate_b_status = "pending"

    return {
        "graphSchemaVersion": version,
        "levels": ["scene", "beat", "camera"],
        "sceneCount": len(tree_scenes),
        "beatCount": total_beats,
        "cameraCount": total_cameras,
        "scenes": tree_scenes,
        "gateB": {
            "status": gate_b_status,
            "approvedAt": gate_b.get("approvedAt"),
            "worldVersion": world_version or None,
            "spatialMode": str(gate_b.get("spatialMode") or gate_b.get("spatial_mode") or "none"),
            "warnings": list(gate_b.get("warnings") or []),
            "label": "Gate B — full graph",
        },
        # Helpful flat index for consumers
        "hasThreeLevels": True,
    }


def outline_tree_public(tree: Mapping[str, Any]) -> dict[str, Any]:
    """Return a plain dict copy suitable for JSON snapshot (identity for now)."""
    return dict(tree)


__all__ = [
    "VIRTUAL_BEAT_SUFFIX",
    "build_outline_tree",
    "is_virtual_beat_id",
    "outline_tree_public",
    "virtual_primary_beat_id",
]
