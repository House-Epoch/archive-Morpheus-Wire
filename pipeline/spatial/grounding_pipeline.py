"""End-to-end native grounding: graph → previs PNGs + act_frame stamps + lead text.

Call after Stage 2 (or on any project with narrative_graph.json) to lock location
geometry before Phase 5 image generation.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("morpheuswire.spatial.grounding_pipeline")


def run_native_grounding(
    project_dir: Path | str,
    *,
    graph: Any = None,
    frame_ids: Optional[list[str]] = None,
    save_graph: bool = True,
    max_frames: int = 0,
) -> dict[str, Any]:
    """Render cam/plan previs for each frame and stamp act_frames.

    Soft-fail per frame: continues on render errors.

    ``max_frames``: 0 or negative = no cap (generate every requested frame).
    Positive = hard cap for exploratory / partial runs.
    """
    from pipeline.spatial.act_frame import (
        ActFramePayload,
        attach_act_frame_ref_to_frame_node,
        write_act_frame,
    )
    from pipeline.spatial.native_mapcog import (
        camera_from_frame,
        entities_from_frame,
        env_hash,
        grounding_dir,
        lead_instruction_for_frame,
        native_mapcog_available,
        render_frame_grounding,
        room_env_from_location,
    )

    project_dir = Path(project_dir)
    summary: dict[str, Any] = {
        "ok": False,
        "backend": "mapcog_native",
        "health": native_mapcog_available(),
        "frames": [],
        "written": 0,
        "errors": [],
    }
    if not summary["health"].get("ok"):
        summary["errors"].append(summary["health"].get("error") or "native MapCog unavailable")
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
            summary["errors"].append(f"graph load: {exc}")
            return summary

    frames = getattr(graph, "frames", None) or {}
    if not isinstance(frames, dict) or not frames:
        summary["errors"].append("graph has no frames")
        return summary

    locations = getattr(graph, "locations", None) or {}
    order = list(getattr(graph, "frame_order", None) or [])
    ids = [fid for fid in order if fid in frames]
    ids.extend(fid for fid in frames if fid not in set(ids))
    if frame_ids:
        want = set(frame_ids)
        ids = [fid for fid in ids if fid in want]
    try:
        cap = int(max_frames)
    except (TypeError, ValueError):
        cap = 0
    if cap > 0:
        ids = ids[:cap]

    gdir = grounding_dir(project_dir)
    gdir.mkdir(parents=True, exist_ok=True)

    # Cache env per geometry key (floorplan-bearing location / sublocation)
    env_cache: dict[str, dict[str, Any]] = {}
    env_hash_cache: dict[str, str] = {}
    sublocations = getattr(graph, "sublocations", None) or {}

    def _resolve_loc_node(loc_id: str) -> Any:
        """Resolve frame location_id → node that owns geometry (sub or parent floorplan)."""
        try:
            from pipeline.graph.directional_bridge import resolve_floorplan_location

            node = resolve_floorplan_location(graph, loc_id)
            if node is not None:
                return node
        except Exception:  # noqa: BLE001
            pass
        if loc_id and isinstance(sublocations, dict) and loc_id in sublocations:
            return sublocations[loc_id]
        if loc_id and isinstance(locations, dict) and loc_id in locations:
            return locations[loc_id]
        if isinstance(sublocations, dict) and sublocations:
            return next(iter(sublocations.values()))
        if isinstance(locations, dict) and locations:
            return next(iter(locations.values()))
        return None

    for frame_id in ids:
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "scene")
        beat_id = str(
            getattr(frame, "parent_beat_id", None)
            or getattr(frame, "beat_id", None)
            or scene_id
        )
        # Keep the frame's authored location_id for stamps; geometry may resolve to parent.
        frame_loc_id = str(getattr(frame, "location_id", "") or "")
        loc = _resolve_loc_node(frame_loc_id)
        geom_id = frame_loc_id or "room"
        if loc is not None:
            geom_id = str(
                getattr(loc, "location_id", None)
                or getattr(loc, "id", None)
                or frame_loc_id
                or "room"
            )
        stamp_loc_id = frame_loc_id or geom_id

        try:
            if geom_id not in env_cache:
                env_cache[geom_id] = room_env_from_location(
                    loc or {"id": stamp_loc_id or "room", "location_id": stamp_loc_id or "room"}
                )
                env_hash_cache[geom_id] = env_hash(env_cache[geom_id])
            env = env_cache[geom_id]
            ehash = env_hash_cache.get(geom_id) or env_hash(env)
            entities = entities_from_frame(frame)
            # Meter-scale camera for solid-lit media3d previs (creation-engine recipe)
            camera = camera_from_frame(frame, env=env)
            rendered = render_frame_grounding(
                env=env,
                entities=entities,
                camera=camera,
                out_dir=gdir,
                frame_id=frame_id,
                frame=frame,
                cam_width=1280,
                cam_height=720,
            )
            facing = str(getattr(frame, "camera_facing", None) or camera.get("cardinal") or "south")
            lead = lead_instruction_for_frame(
                frame_id=frame_id,
                camera_facing=facing,
                cam_path=rendered.get("cam_path"),
                plan_path=rendered.get("plan_path"),
                landmarks=list(rendered.get("landmarks") or []),
            )
            lead_path = gdir / f"{frame_id.replace('/', '_')}_lead_instruction.txt"
            lead_path.write_text(lead, encoding="utf-8")

            # Stamp FrameNode spatial_grounding if field exists
            sg_lines = [
                f"camera_facing={facing}",
                f"location_id={stamp_loc_id}",
                f"env_hash={ehash}",
            ]
            # Prefer human-readable keep-angle lead lines for Phase 5 assembler
            for line in lead.splitlines():
                line = line.strip()
                if line and line not in sg_lines:
                    sg_lines.append(line)
            for lm in (rendered.get("landmarks") or [])[:6]:
                token = f"landmark={lm}"
                if token not in sg_lines:
                    sg_lines.append(token)
            if rendered.get("cam_path"):
                token = f"previs_cam={Path(rendered['cam_path']).name}"
                if token not in sg_lines:
                    sg_lines.append(token)
            try:
                if hasattr(frame, "spatial_grounding"):
                    frame.spatial_grounding = sg_lines
                if hasattr(frame, "camera_facing") and facing:
                    frame.camera_facing = facing
            except Exception:  # noqa: BLE001
                pass

            cam_rel = rendered.get("cam_path") or ""
            plan_rel = rendered.get("plan_path") or ""
            try:
                if cam_rel:
                    cam_rel = str(Path(cam_rel).relative_to(project_dir)).replace("\\", "/")
            except ValueError:
                pass
            try:
                if plan_rel:
                    plan_rel = str(Path(plan_rel).relative_to(project_dir)).replace("\\", "/")
            except ValueError:
                pass
            payload = ActFramePayload(
                schema_version=1,
                frame_id=frame_id,
                beat_id=beat_id,
                scene_id=scene_id,
                world_version="native-1",
                act_place_ref=f"native:{stamp_loc_id or 'room'}",
                camera_facing=facing,
                camera={
                    "cardinal": facing,
                    "fov": camera.get("fov"),
                    "eye": camera.get("eye"),
                    "look_at": camera.get("look_at"),
                },
                cast_placement=[
                    {
                        "id": e["id"],
                        "world_facing": e.get("facing"),
                        "posture": e.get("posture"),
                        "pos": e.get("pos"),
                    }
                    for e in entities
                    if e.get("kind") == "person"
                ],
                prop_placement=[
                    {"id": e["id"], "pos": e.get("pos")}
                    for e in entities
                    if e.get("kind") != "person"
                ],
                shot_description=str(getattr(frame, "shot_description", "") or ""),
                lighting=str(getattr(frame, "lighting", "") or ""),
                background_visual_description=str(
                    getattr(frame, "background_visual_description", "") or ""
                ),
                cast_ids=[e["id"] for e in entities if e.get("kind") == "person"],
                prop_ids=[e["id"] for e in entities if e.get("kind") != "person"],
                location_id=stamp_loc_id,
                pov_path=cam_rel,
                plan_path=plan_rel,
                source="mapcog_native",
                meta={
                    "previs": {
                        "cam": rendered.get("cam_path"),
                        "plan": rendered.get("plan_path"),
                        "lead": str(lead_path),
                    },
                    "landmarks": rendered.get("landmarks") or [],
                    "render_errors": rendered.get("errors") or [],
                    "lead_instruction": lead,
                    "env_hash": ehash,
                    "geometry_location_id": geom_id,
                },
            )
            ref = write_act_frame(
                project_dir,
                payload,
                scene_id=scene_id,
                beat_id=beat_id,
                frame_id=frame_id,
                project_id=project_dir.name,
            )
            attach_act_frame_ref_to_frame_node(frame, ref)

            # sidecar pack for agents / Phase 5
            pack = {
                "frame_id": frame_id,
                "location_id": stamp_loc_id,
                "geometry_location_id": geom_id,
                "camera_facing": facing,
                "cam_path": rendered.get("cam_path"),
                "plan_path": rendered.get("plan_path"),
                "lead_instruction_path": str(lead_path),
                "lead_instruction": lead,
                "landmarks": rendered.get("landmarks") or [],
                "env_hash": ehash,
                "source": "mapcog_native",
            }
            (gdir / f"{frame_id.replace('/', '_')}_pack.json").write_text(
                json.dumps(pack, indent=2), encoding="utf-8"
            )

            summary["frames"].append({
                "frame_id": frame_id,
                "ok": bool(rendered.get("cam_path") or rendered.get("plan_path")),
                "cam": rendered.get("cam_path"),
                "plan": rendered.get("plan_path"),
                "errors": rendered.get("errors") or [],
            })
            if pack.get("cam_path") or pack.get("plan_path"):
                summary["written"] += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("native grounding failed for %s: %s", frame_id, exc)
            summary["frames"].append({
                "frame_id": frame_id,
                "ok": False,
                "errors": [f"{type(exc).__name__}: {exc}"],
            })
            summary["errors"].append(f"{frame_id}: {exc}")

    if save_graph:
        try:
            from pipeline.graph.store import GraphStore

            GraphStore(project_dir).save(graph)
        except Exception as exc:  # noqa: BLE001
            summary["errors"].append(f"graph save: {exc}")

    summary["ok"] = summary["written"] > 0
    summary["grounding_dir"] = str(gdir)
    return summary


__all__ = ["run_native_grounding"]
