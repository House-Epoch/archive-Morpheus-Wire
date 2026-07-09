"""D5 — S-CAM camera forms + act_frame stamp write (mock-capable).

Builds camera layer after place forms. Stores act_frame.json + empty PNG
placeholders under project spatial/acts when MapCog render is unavailable.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from pipeline.spatial.act_frame import (
    ActFramePayload,
    attach_act_frame_ref_to_frame_node,
    write_act_frame,
)
from pipeline.spatial.artifact_store import stamp_storage_keys_on_ref


def build_camera_form_for_frame(
    graph: Any,
    frame_id: str,
    *,
    world_version: Any = 1,
    act_place_ref: str = "",
    project_token: str = "",
) -> dict[str, Any]:
    frames = getattr(graph, "frames", None) or {}
    frame = frames.get(frame_id) if isinstance(frames, Mapping) else None
    if frame is None:
        raise ValueError(f"unknown frame {frame_id}")

    beat_id = str(getattr(frame, "parent_beat_id", None) or "")
    cast_ids = list(getattr(frame, "cast_ids", None) or [])
    # Cannot invent cast ids not already on place layer
    look = cast_ids[0] if cast_ids else "scene"
    facing = str(getattr(frame, "camera_facing", None) or "south")
    kind = str(getattr(frame, "visual_flow_element", None) or "medium")

    return {
        "project_token": project_token or "mw_local",
        "world_version": world_version,
        "run_id": "cam_wave",
        "frames": [
            {
                "frame_id": frame_id,
                "beat_id": beat_id,
                "rank": int(getattr(frame, "rank", 1) or 1),
                "shot_kind_hint": kind,
                "cam_direction_hint": facing,
                "target_focus": look,
                "act_place_ref": act_place_ref or f"place:{frame_id}",
            }
        ],
        "options": {
            "max_cameras_per_beat": 3,
            "render_primary": True,
            "include_plan": True,
        },
    }


def mock_camera_stamp(
    frame_id: str,
    *,
    beat_id: str = "",
    scene_id: str = "",
    world_version: Any = 1,
    cast_ids: Optional[Sequence[str]] = None,
    camera_facing: str = "south",
    shot_description: str = "",
) -> ActFramePayload:
    cast_placement = [
        {
            "id": cid,
            "world_facing": 180,
            "posture": "standing",
            "screen": {"position": "center", "depth": "mid"},
        }
        for cid in (cast_ids or [])
    ]
    return ActFramePayload(
        schema_version=1,
        frame_id=frame_id,
        beat_id=beat_id,
        scene_id=scene_id,
        world_version=str(world_version),
        act_place_ref=f"place:{frame_id}",
        camera_facing=camera_facing or "south",
        camera={"fov": 40, "shot_kind": "medium"},
        cast_placement=cast_placement,
        prop_placement=[],
        shot_description=shot_description,
        cast_ids=list(cast_ids or []),
        source="mapcog_mock",
        meta={"take": "take_primary", "rank": 1},
    )


def store_act_frame_for_frame(
    project_dir: Path | str,
    graph: Any,
    frame_id: str,
    *,
    world_version: Any = 1,
    write_png_placeholders: bool = True,
) -> dict[str, Any]:
    """Write act_frame.json + optional empty PNG placeholders; attach ref on graph."""
    project_dir = Path(project_dir)
    frames = getattr(graph, "frames", None) or {}
    frame = frames.get(frame_id)
    if frame is None:
        raise ValueError(f"unknown frame {frame_id}")

    beat_id = str(getattr(frame, "parent_beat_id", None) or "")
    scene_id = str(getattr(frame, "scene_id", None) or beat_id)
    cast_ids = list(getattr(frame, "cast_ids", None) or [])
    facing = str(getattr(frame, "camera_facing", None) or "south")
    shot = str(getattr(frame, "narrative_beat", None) or getattr(frame, "shot_description", None) or "")

    payload = mock_camera_stamp(
        frame_id,
        beat_id=beat_id,
        scene_id=scene_id,
        world_version=world_version,
        cast_ids=cast_ids,
        camera_facing=facing,
        shot_description=shot,
    )
    # Paths for previs
    from pipeline.spatial.act_frame import act_frame_dir

    dest = act_frame_dir(
        project_dir, scene_id=scene_id or "scene", beat_id=beat_id or scene_id, frame_id=frame_id
    )
    dest.mkdir(parents=True, exist_ok=True)
    pov = dest / "pov.png"
    plan = dest / "plan.png"
    if write_png_placeholders:
        # Minimal valid-ish PNG header bytes so media paths exist
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
        if not pov.is_file():
            pov.write_bytes(png)
        if not plan.is_file():
            plan.write_bytes(png)
    payload.pov_path = str(pov.relative_to(project_dir)).replace("\\", "/")
    payload.plan_path = str(plan.relative_to(project_dir)).replace("\\", "/")

    ref = write_act_frame(
        project_dir,
        payload,
        scene_id=scene_id,
        beat_id=beat_id,
        frame_id=frame_id,
        project_id=project_dir.name,
    )
    ref = stamp_storage_keys_on_ref(ref, project_id=project_dir.name)
    ref.pov_path = payload.pov_path
    ref.plan_path = payload.plan_path
    ref.status = "stamped"
    attach_act_frame_ref_to_frame_node(frame, ref)
    # Mirror facing onto frame for prompt assemblers
    if hasattr(frame, "camera_facing") and payload.camera_facing:
        try:
            frame.camera_facing = payload.camera_facing
        except Exception:  # noqa: BLE001
            pass

    return {
        "frameId": frame_id,
        "actFramePath": ref.act_frame_path,
        "storageKey": ref.storage_key,
        "povPath": ref.pov_path,
        "planPath": ref.plan_path,
        "cameraFacing": payload.camera_facing,
        "worldVersion": str(world_version),
    }


def run_place_and_camera_wave(
    project_dir: Path | str,
    graph: Any,
    *,
    pin: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """D4+D5 soft pipeline: place forms → camera stamps → act_frame storage."""
    from pipeline.spatial.frame_act_form import (
        build_place_forms_for_project,
        write_place_forms,
    )
    from pipeline.spatial.world_export import load_world_pin

    project_dir = Path(project_dir)
    pin = dict(pin or load_world_pin(project_dir) or {})
    world_version = pin.get("world_version") or 1
    cref = pin.get("construct_ref_map") or {}
    token = str(pin.get("project_token") or f"mw_{project_dir.name}")

    forms = build_place_forms_for_project(
        graph,
        world_version=world_version,
        construct_ref_map=cref,
        project_token=token,
    )
    write_place_forms(project_dir, forms)

    stamped: list[dict[str, Any]] = []
    order = list(getattr(graph, "frame_order", None) or (getattr(graph, "frames", None) or {}).keys())
    for fid in order:
        try:
            stamped.append(
                store_act_frame_for_frame(
                    project_dir, graph, fid, world_version=world_version
                )
            )
        except Exception as exc:  # noqa: BLE001 — per-frame soft continue
            stamped.append({"frameId": fid, "error": str(exc)[:200], "status": "failed"})

    summary = {
        "ok": True,
        "placeForms": len(forms),
        "stamped": len([s for s in stamped if not s.get("error")]),
        "failed": len([s for s in stamped if s.get("error")]),
        "frames": stamped,
        "worldVersion": world_version,
    }
    out = project_dir / "spatial" / "acts_wave_summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


__all__ = [
    "build_camera_form_for_frame",
    "mock_camera_stamp",
    "run_place_and_camera_wave",
    "store_act_frame_for_frame",
]
