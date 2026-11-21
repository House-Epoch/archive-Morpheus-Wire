"""Build Morpheus-ready stamp fragments from resolved act beats."""

from __future__ import annotations

from typing import Any, Optional


def stamp_from_resolved(
    *,
    frame_id: str,
    beat_id: str,
    world_version: int,
    act_place_ref: str,
    camera_take_id: str,
    rank: int,
    resolved_items: list[dict[str, Any]],
    camera: Optional[dict[str, Any]],
    previs: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    cast: dict[str, Any] = {}
    props: dict[str, Any] = {}
    for it in resolved_items:
        kind = str(it.get("kind") or "")
        if kind == "camera":
            continue
        iid = str(it.get("id") or "")
        pos = it.get("world_uu") or {}
        entry = {
            "world_pos": {
                "x": int(pos.get("x", 0)),
                "y": int(pos.get("y", 0)),
                "z": int(pos.get("z", 0)),
            },
            "posture": it.get("posture"),
        }
        if it.get("facing") is not None:
            entry["world_facing"] = it.get("facing")
        # screen fields optional; leaf solve not required for world acts
        if kind == "person":
            cast[iid] = entry
        else:
            props[iid] = entry

    cam_block: dict[str, Any] = {}
    facing = "south"
    if camera:
        if camera.get("eye_uu"):
            cam_block["eye_uu"] = camera["eye_uu"]
        if camera.get("look_uu"):
            cam_block["look_uu"] = camera["look_uu"]
        if camera.get("fov") is not None:
            cam_block["fov"] = camera["fov"]
        facing = str(camera.get("cardinal") or camera.get("facing") or facing)

    return {
        "frame_id": frame_id,
        "beat_id": beat_id,
        "mapcog_world_version": int(world_version),
        "act_place_ref": act_place_ref,
        "camera_take_id": camera_take_id,
        "rank": int(rank),
        "camera_facing": facing,
        "camera": cam_block,
        "cast": cast,
        "props": props,
        "previs": previs or {},
        "provenance": "spatial:mapcog:place+cam",
    }
