"""Authoritative native spatial handoff: graph intent -> constructs -> act frames.

No heuristic room, service call, or screen-space reconstruction is used here.
Every frame is solved from its authored ``scene_intent`` against a persisted,
content-addressed location construct and receives a clean exact-shot previs.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Mapping, Optional

logger = logging.getLogger("morpheuswire.spatial.grounding_pipeline")


def _frames_view(graph: Any) -> Mapping[str, Any]:
    """Frames keyed by id: legacy store Mappings pass through untouched;
    direct graph-v5 FrameNode lists are viewed by ``frame_id``."""
    frames = getattr(graph, "frames", None) or {}
    if isinstance(frames, Mapping):
        return frames
    return {
        str(getattr(item, "frame_id", "") or ""): item
        for item in frames
        if str(getattr(item, "frame_id", "") or "")
    }


def _frame_ids(graph: Any, frames: Mapping[str, Any], requested: Optional[list[str]]) -> list[str]:
    order = [str(item) for item in (getattr(graph, "frame_order", None) or [])]
    ids = [frame_id for frame_id in order if frame_id in frames]
    ids.extend(str(frame_id) for frame_id in frames if str(frame_id) not in set(ids))
    if requested:
        wanted = {str(item) for item in requested}
        ids = [frame_id for frame_id in ids if frame_id in wanted]
    return ids


def _location_node(graph: Any, location_id: str) -> Any:
    for source in (
        getattr(graph, "sublocations", None) or {},
        getattr(graph, "locations", None) or {},
    ):
        if isinstance(source, Mapping):
            if location_id in source:
                return source[location_id]
        else:  # direct graph-v5 node lists
            for node in source:
                if str(getattr(node, "location_id", "") or "") == location_id:
                    return node
    return None


def _construct_ref(graph: Any, location_id: str, node: Any) -> Any:
    ref = getattr(node, "spatial_construct", None) if node is not None else None
    if ref is not None:
        return ref
    state = getattr(graph, "spatial_world", None)
    refs = getattr(state, "construct_ref_map", None) or {}
    return refs.get(location_id) if isinstance(refs, Mapping) else None


def _rel(project_dir: Path, value: str | Path | None) -> str:
    if not value:
        return ""
    path = Path(value)
    if not path.is_absolute():
        return str(path).replace("\\", "/")
    try:
        return str(path.relative_to(project_dir)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def _grounding_lines(
    *,
    frame_id: str,
    location_id: str,
    construct_hash: str,
    camera: Mapping[str, Any],
    placements: list[dict[str, Any]],
    clean_path: str,
) -> list[str]:
    eye = camera.get("eye") or {}
    look = camera.get("look_at") or {}
    lines = [
        "AUTHORITATIVE NATIVE 3D GROUNDING — preserve this exact shot.",
        f"frame_id={frame_id}",
        f"location_id={location_id}",
        f"location_construct_hash={construct_hash}",
        f"camera_facing={camera.get('facing') or ''}",
        (
            "camera_eye_m="
            f"({float(eye.get('x') or 0.0):.3f}, {float(eye.get('y') or 0.0):.3f}, "
            f"{float(eye.get('z') or 0.0):.3f})"
        ),
        (
            "camera_look_at_m="
            f"({float(look.get('x') or 0.0):.3f}, {float(look.get('y') or 0.0):.3f}, "
            f"{float(look.get('z') or 0.0):.3f})"
        ),
        f"previs_clean={clean_path}",
        "The clean POV is the generation reference. Match camera, architecture, figure silhouettes, and prop placement; apply identity/material references without redesigning the geometry.",
    ]
    for placement in placements:
        pos = placement.get("position") or {}
        projection = placement.get("screen_projection") or {}
        lines.append(
            f"placement {placement.get('entity_id')} "
            f"world_m=({float(pos.get('x') or 0.0):.3f},"
            f"{float(pos.get('y') or 0.0):.3f},"
            f"{float(pos.get('z') or 0.0):.3f}) "
            f"facing={placement.get('facing') or ''} "
            f"posture={placement.get('posture') or ''} "
            f"screen={projection.get('position') or ''} "
            f"depth={projection.get('depth') or ''}"
        )
    return lines


def run_native_grounding(
    project_dir: Path | str,
    *,
    graph: Any = None,
    frame_ids: Optional[list[str]] = None,
    save_graph: bool = True,
    max_frames: int = 0,
) -> dict[str, Any]:
    """Compile constructs and stamp exact native act frames for requested frames."""
    from pipeline.spatial.act_frame import (
        ActFramePayload,
        attach_act_frame_ref_to_frame_node,
        write_act_frame,
    )
    from pipeline.spatial.constructs import (
        build_project_location_constructs,
        load_location_construct,
    )
    from pipeline.spatial.native_provider import (
        native3d_health,
        render_native_frame_artifacts,
        resolve_authored_frame_scene,
    )

    project_dir = Path(project_dir)
    health = native3d_health()
    summary: dict[str, Any] = {
        "ok": False,
        "backend": "native3d",
        "health": health,
        "constructs": None,
        "frames": [],
        "requested": 0,
        "written": 0,
        "errors": [],
    }
    if not health.get("ok"):
        summary["errors"].append(f"native3d unavailable: {health.get('error') or 'unknown error'}")
        return summary

    if graph is None:
        try:
            from pipeline.graph.store import GraphStore

            store = GraphStore(project_dir)
            if not store.exists():
                summary["errors"].append("no narrative graph")
                return summary
            graph = store.load()
        except Exception as exc:  # noqa: BLE001
            summary["errors"].append(f"graph load: {type(exc).__name__}: {exc}")
            return summary

    frames = _frames_view(graph)
    if not frames:
        summary["errors"].append("graph has no frames")
        return summary

    construct_summary = build_project_location_constructs(
        project_dir,
        graph,
        save_graph=False,
    )
    summary["constructs"] = construct_summary
    if construct_summary.get("errors"):
        summary["errors"].extend(
            f"construct: {item}" for item in construct_summary.get("errors") or []
        )

    ids = _frame_ids(graph, frames, frame_ids)
    try:
        cap = int(max_frames)
    except (TypeError, ValueError):
        cap = 0
    if cap > 0:
        ids = ids[:cap]
    summary["requested"] = len(ids)
    grounding_dir = project_dir / "frames" / "grounding"
    grounding_dir.mkdir(parents=True, exist_ok=True)

    state = getattr(graph, "spatial_world", None)
    world_version = str(getattr(state, "world_version", "") or "native3d")
    for frame_id in ids:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        location_id = str(getattr(frame, "location_id", "") or "").strip()
        node = _location_node(graph, location_id)
        ref = _construct_ref(graph, location_id, node)
        try:
            if node is None:
                raise ValueError(f"unknown location_id {location_id!r}")
            if ref is None:
                raise ValueError(f"no location construct for {location_id}")
            construct = load_location_construct(project_dir, location_id=location_id, ref=ref)
            if construct is None:
                raise ValueError(f"location construct file missing for {location_id}")

            from pipeline.graph.directional_bridge import resolve_floorplan_location

            floorplan_owner = resolve_floorplan_location(graph, location_id) or node
            scene = resolve_authored_frame_scene(floorplan_owner, frame, construct)
            rendered = render_native_frame_artifacts(
                project_dir,
                frame_id=frame_id,
                scene=scene,
                width=1280,
                height=720,
            )
            camera = scene["canonical_camera"]
            placements = list(scene["placements"])
            facing = str(scene["solve"].get("camera_facing") or camera.get("facing") or "")
            scene_id = str(getattr(frame, "scene_id", "") or "scene")
            beat_id = str(
                getattr(frame, "parent_beat_id", None)
                or getattr(frame, "beat_id", None)
                or scene_id
            )
            clean_path = _rel(project_dir, rendered.get("clean_pov_path"))
            review_path = _rel(project_dir, rendered.get("review_pov_path"))
            plan_path = _rel(project_dir, rendered.get("plan_path"))
            construct_path = str(getattr(ref, "construct_path", "") or "")
            lines = _grounding_lines(
                frame_id=frame_id,
                location_id=location_id,
                construct_hash=construct.construct_hash,
                camera=camera,
                placements=placements,
                clean_path=clean_path,
            )
            lead_path = grounding_dir / f"{frame_id.replace('/', '_')}_lead_instruction.txt"
            lead_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            cast = [item for item in placements if item.get("kind") == "cast"]
            props = [item for item in placements if item.get("kind") != "cast"]
            payload = ActFramePayload(
                frame_id=frame_id,
                beat_id=beat_id,
                scene_id=scene_id,
                world_version=world_version,
                act_place_ref=f"native3d:{construct.construct_id}",
                location_construct_path=construct_path,
                location_construct_hash=construct.construct_hash,
                intent_hash=scene["intent_hash"],
                solve_hash=scene["solve_hash"],
                camera_facing=facing,
                camera=camera,
                cast_placement=cast,
                prop_placement=props,
                shot_description=str(getattr(frame, "shot_description", "") or ""),
                lighting=str(getattr(frame, "lighting", "") or ""),
                emotion=str(getattr(frame, "emotion", "") or ""),
                background_visual_description=str(
                    getattr(frame, "background_visual_description", "") or ""
                ),
                cast_ids=[str(item.get("entity_id") or "") for item in cast],
                prop_ids=[str(item.get("entity_id") or "") for item in props],
                location_id=location_id,
                reference_image_keys=[clean_path],
                pov_path=clean_path,
                clean_pov_path=clean_path,
                review_pov_path=review_path,
                plan_path=plan_path,
                artifacts=dict(rendered.get("artifacts") or {}),
                validation=dict(scene.get("validation") or {}),
                source="native3d",
                meta={
                    "provider": "native3d",
                    "renderer": rendered.get("renderer"),
                    "lead_instruction_path": _rel(project_dir, lead_path),
                    "visible_features": scene["solve"].get("visible_features") or [],
                    "engine_camera_input": scene["input_camera"],
                },
            )
            act_ref = write_act_frame(
                project_dir,
                payload,
                scene_id=scene_id,
                beat_id=beat_id,
                frame_id=frame_id,
                project_id=project_dir.name,
            )
            attach_act_frame_ref_to_frame_node(frame, act_ref)
            if hasattr(frame, "camera_facing"):
                frame.camera_facing = facing
            if hasattr(frame, "spatial_grounding"):
                frame.spatial_grounding = lines

            pack = {
                "schema_version": "morpheus.frame_grounding/v2",
                "frame_id": frame_id,
                "location_id": location_id,
                "location_construct_hash": construct.construct_hash,
                "intent_hash": scene["intent_hash"],
                "solve_hash": scene["solve_hash"],
                "camera": camera,
                "placements": placements,
                "artifacts": rendered.get("artifacts") or {},
                "act_frame_path": act_ref.act_frame_path,
                "act_frame_hash": act_ref.act_frame_hash,
                "validation": scene.get("validation") or {},
            }
            pack_path = grounding_dir / f"{frame_id.replace('/', '_')}_pack.json"
            pack_path.write_text(
                json.dumps(pack, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            summary["frames"].append({
                "frame_id": frame_id,
                "ok": True,
                "camera_facing": facing,
                "construct_hash": construct.construct_hash,
                "intent_hash": scene["intent_hash"],
                "solve_hash": scene["solve_hash"],
                "clean_pov": clean_path,
                "review_pov": review_path,
                "plan": plan_path,
                "act_frame": act_ref.act_frame_path,
                "validation": scene.get("validation") or {},
            })
            summary["written"] += 1
        except Exception as exc:  # noqa: BLE001
            error = f"{frame_id}: {type(exc).__name__}: {exc}"
            logger.warning("native3d grounding failed: %s", error)
            summary["errors"].append(error)
            summary["frames"].append({"frame_id": frame_id, "ok": False, "errors": [error]})

    if save_graph:
        try:
            from pipeline.graph.store import GraphStore

            GraphStore(project_dir).save(graph)
        except Exception as exc:  # noqa: BLE001
            summary["errors"].append(f"graph save: {type(exc).__name__}: {exc}")

    summary["grounding_dir"] = str(grounding_dir)
    summary["ok"] = (
        summary["requested"] > 0
        and summary["written"] == summary["requested"]
        and bool(construct_summary.get("ok"))
        and not summary["errors"]
    )
    return summary


__all__ = ["run_native_grounding"]
