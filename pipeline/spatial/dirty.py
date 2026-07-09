"""G-M6 / D6 — Spatial dirty cascade + place/camera/world separation.

Scene location or cast_present change → ``mapcog_scope_status=stale``.
If a world pin exists and the location set changed → ``world_stale`` (rebuild
only after user confirm).

D6 dirty kinds (resolve without world rebuild unless ``world``):
  * ``place``  — re-run place+camera for listed frames only
  * ``camera`` — re-run camera stamp only (no world export)
  * ``world``  — requires confirm then Gate B BUILD
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, MutableMapping, Optional, Sequence


DIRTY_KIND_PLACE = "place"
DIRTY_KIND_CAMERA = "camera"
DIRTY_KIND_WORLD = "world"


def spatial_state_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / "spatial" / "dirty.json"


def _empty_state() -> dict[str, Any]:
    return {
        "world_stale": False,
        "world_version": "",
        "stale_scopes": {},
        "pending_rebuild": False,
        "place_dirty_frames": [],
        "camera_dirty_frames": [],
        "events": [],
    }


def load_spatial_dirty(project_dir: Path | str) -> dict[str, Any]:
    path = spatial_state_path(project_dir)
    if not path.is_file():
        return _empty_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return _empty_state()
        base = _empty_state()
        base.update(data)
        base["place_dirty_frames"] = list(base.get("place_dirty_frames") or [])
        base["camera_dirty_frames"] = list(base.get("camera_dirty_frames") or [])
        return base
    except Exception:  # noqa: BLE001
        return _empty_state()


def save_spatial_dirty(project_dir: Path | str, state: Mapping[str, Any]) -> Path:
    path = spatial_state_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(state), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _append_event(state: MutableMapping[str, Any], event: Mapping[str, Any]) -> None:
    events = list(state.get("events") or [])
    events.append(dict(event))
    state["events"] = events[-50:]


def mark_scope_stale(
    project_dir: Path | str,
    scene_id: str,
    *,
    reason: str = "edit",
    auto_s0: bool = False,
) -> dict[str, Any]:
    """Mark MapCog Gate A scope draft stale for a scene/beat node."""
    state = load_spatial_dirty(project_dir)
    scopes = dict(state.get("stale_scopes") or {})
    scopes[str(scene_id)] = {
        "status": "stale",
        "reason": reason,
        "autoS0": bool(auto_s0),
    }
    state["stale_scopes"] = scopes
    _append_event(
        state,
        {"kind": "scope_stale", "sceneId": scene_id, "reason": reason, "autoS0": auto_s0},
    )
    save_spatial_dirty(project_dir, state)
    return state


def mark_world_stale(
    project_dir: Path | str,
    *,
    reason: str = "location_set_changed",
    world_version: str = "",
    require_confirm: bool = True,
) -> dict[str, Any]:
    """Flag world pin stale — rebuild only after explicit confirm."""
    state = load_spatial_dirty(project_dir)
    state["world_stale"] = True
    if world_version:
        state["world_version"] = world_version
    state["pending_rebuild"] = bool(require_confirm)
    state["world_stale_reason"] = reason
    _append_event(
        state,
        {
            "kind": "world_stale",
            "reason": reason,
            "worldVersion": world_version or state.get("world_version"),
            "pendingRebuild": state["pending_rebuild"],
        },
    )
    save_spatial_dirty(project_dir, state)
    return state


def confirm_world_rebuild(project_dir: Path | str) -> dict[str, Any]:
    """User confirmed H6 rebuild — clear pending flag (caller runs BUILD)."""
    state = load_spatial_dirty(project_dir)
    if not state.get("world_stale"):
        return {**state, "confirmed": False, "message": "world not stale"}
    state["pending_rebuild"] = False
    state["rebuild_confirmed"] = True
    _append_event(state, {"kind": "rebuild_confirmed"})
    save_spatial_dirty(project_dir, state)
    return {**state, "confirmed": True}


def clear_world_stale_after_rebuild(project_dir: Path | str, *, world_version: str = "") -> dict[str, Any]:
    state = load_spatial_dirty(project_dir)
    state["world_stale"] = False
    state["pending_rebuild"] = False
    state["rebuild_confirmed"] = False
    if world_version:
        state["world_version"] = world_version
    # scopes superseded on successful Gate B rebuild
    scopes = dict(state.get("stale_scopes") or {})
    for sid, meta in list(scopes.items()):
        scopes[sid] = {**(meta if isinstance(meta, dict) else {}), "status": "superseded"}
    state["stale_scopes"] = scopes
    _append_event(state, {"kind": "rebuild_complete", "worldVersion": world_version})
    save_spatial_dirty(project_dir, state)
    return state


def on_scene_location_changed(
    project_dir: Path | str,
    scene_id: str,
    *,
    old_location: str = "",
    new_location: str = "",
    world_version: str = "",
    auto_s0: bool = False,
) -> dict[str, Any]:
    """Cascade for primary_location edit on a scene/beat."""
    state = mark_scope_stale(
        project_dir,
        scene_id,
        reason=f"location {old_location!r}→{new_location!r}",
        auto_s0=auto_s0,
    )
    pin = world_version or str(state.get("world_version") or "")
    if pin and old_location != new_location:
        state = mark_world_stale(
            project_dir,
            reason="location_set_changed",
            world_version=pin,
            require_confirm=True,
        )
    return state


def on_scene_cast_changed(
    project_dir: Path | str,
    scene_id: str,
    *,
    auto_s0: bool = False,
) -> dict[str, Any]:
    return mark_scope_stale(
        project_dir,
        scene_id,
        reason="cast_present_changed",
        auto_s0=auto_s0,
    )


def apply_graph_edit_cascade(
    project_dir: Path | str,
    *,
    beat_id: str,
    field: str,
    old_value: Any = None,
    new_value: Any = None,
    world_version: str = "",
    frame_ids: Optional[Sequence[str]] = None,
) -> dict[str, Any]:
    """Hook for gate_ops: cascade spatial dirty from narrative field edits."""
    fname = str(field or "").strip()
    if fname == "primary_location":
        state = on_scene_location_changed(
            project_dir,
            beat_id,
            old_location=str(old_value or ""),
            new_location=str(new_value or ""),
            world_version=world_version,
        )
        # Location change dirties place for known frames (not world export yet —
        # world_stale still requires confirm).
        if frame_ids:
            state = mark_place_dirty(project_dir, frame_ids, reason="primary_location")
        return state
    if fname in {"cast_present", "cast_ids", "props_present"}:
        state = on_scene_cast_changed(project_dir, beat_id)
        if frame_ids:
            state = mark_place_dirty(project_dir, frame_ids, reason=fname)
        return state
    if fname in {"camera_facing", "shot_kind", "visual_flow_element", "rank"}:
        if frame_ids:
            return mark_camera_dirty(project_dir, frame_ids, reason=fname)
        return load_spatial_dirty(project_dir)
    return load_spatial_dirty(project_dir)


def _uniq_extend(existing: Sequence[str], added: Sequence[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for fid in list(existing) + list(added):
        s = str(fid or "").strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def mark_place_dirty(
    project_dir: Path | str,
    frame_ids: Sequence[str],
    *,
    reason: str = "edit",
) -> dict[str, Any]:
    """Mark frames needing place+camera re-run (does not mark world_stale)."""
    state = load_spatial_dirty(project_dir)
    state["place_dirty_frames"] = _uniq_extend(
        state.get("place_dirty_frames") or [], frame_ids
    )
    _append_event(
        state,
        {
            "kind": "place_dirty",
            "frameIds": list(frame_ids)[:40],
            "reason": reason,
        },
    )
    save_spatial_dirty(project_dir, state)
    return state


def mark_camera_dirty(
    project_dir: Path | str,
    frame_ids: Sequence[str],
    *,
    reason: str = "edit",
) -> dict[str, Any]:
    """Mark frames needing camera re-stamp only (no world rebuild, no place)."""
    state = load_spatial_dirty(project_dir)
    state["camera_dirty_frames"] = _uniq_extend(
        state.get("camera_dirty_frames") or [], frame_ids
    )
    _append_event(
        state,
        {
            "kind": "camera_dirty",
            "frameIds": list(frame_ids)[:40],
            "reason": reason,
        },
    )
    save_spatial_dirty(project_dir, state)
    return state


def clear_place_dirty(
    project_dir: Path | str, frame_ids: Optional[Sequence[str]] = None
) -> dict[str, Any]:
    state = load_spatial_dirty(project_dir)
    if frame_ids is None:
        state["place_dirty_frames"] = []
    else:
        drop = {str(f) for f in frame_ids}
        state["place_dirty_frames"] = [
            f for f in (state.get("place_dirty_frames") or []) if f not in drop
        ]
    save_spatial_dirty(project_dir, state)
    return state


def clear_camera_dirty(
    project_dir: Path | str, frame_ids: Optional[Sequence[str]] = None
) -> dict[str, Any]:
    state = load_spatial_dirty(project_dir)
    if frame_ids is None:
        state["camera_dirty_frames"] = []
    else:
        drop = {str(f) for f in frame_ids}
        state["camera_dirty_frames"] = [
            f for f in (state.get("camera_dirty_frames") or []) if f not in drop
        ]
    save_spatial_dirty(project_dir, state)
    return state


def resolve_spatial_dirty(
    project_dir: Path | str,
    graph: Any,
    *,
    kind: str,
    frame_ids: Optional[Sequence[str]] = None,
    confirm_world: bool = False,
) -> dict[str, Any]:
    """D6 resolve: place | camera | world.

    * camera — re-stamp cameras for dirty/selected frames; **never** world export
    * place — place+camera for dirty/selected frames; **never** world export
    * world — only after confirm_world; runs BUILD (caller may also run acts)
    """
    project_dir = Path(project_dir)
    kind_n = str(kind or "").strip().lower()
    state = load_spatial_dirty(project_dir)

    if kind_n in {DIRTY_KIND_CAMERA, "cam", "regen_act_camera"}:
        targets = list(frame_ids) if frame_ids is not None else list(
            state.get("camera_dirty_frames") or []
        )
        if not targets:
            return {
                "ok": True,
                "kind": DIRTY_KIND_CAMERA,
                "resolved": [],
                "worldExported": False,
                "message": "no camera-dirty frames",
                "stepType": "spatial.camera_frames",
            }
        from pipeline.spatial.camera_wave import run_place_and_camera_wave

        summary = run_place_and_camera_wave(
            project_dir,
            graph,
            frame_ids=targets,
            camera_only=True,
            force_mock=False,
        )
        clear_camera_dirty(project_dir, targets)
        return {
            "ok": True,
            "kind": DIRTY_KIND_CAMERA,
            "resolved": targets,
            "worldExported": False,
            "summary": summary,
            "stepType": "spatial.camera_frames",
        }

    if kind_n in {DIRTY_KIND_PLACE, "regen_act_place"}:
        targets = list(frame_ids) if frame_ids is not None else list(
            state.get("place_dirty_frames") or []
        )
        # Place dirty also covers frames only listed as camera-dirty when resolving place?
        # Spec: place re-runs place+cam for affected frames only.
        if not targets:
            return {
                "ok": True,
                "kind": DIRTY_KIND_PLACE,
                "resolved": [],
                "worldExported": False,
                "message": "no place-dirty frames",
                "stepType": "spatial.place_frames",
            }
        from pipeline.spatial.camera_wave import run_place_and_camera_wave

        summary = run_place_and_camera_wave(
            project_dir,
            graph,
            frame_ids=targets,
            camera_only=False,
            force_mock=False,
        )
        clear_place_dirty(project_dir, targets)
        # place implies camera refreshed
        clear_camera_dirty(project_dir, targets)
        return {
            "ok": True,
            "kind": DIRTY_KIND_PLACE,
            "resolved": targets,
            "worldExported": False,
            "summary": summary,
            "stepType": "spatial.place_frames",
        }

    if kind_n in {DIRTY_KIND_WORLD, "rebuild"}:
        if not confirm_world and state.get("pending_rebuild"):
            return {
                "ok": False,
                "kind": DIRTY_KIND_WORLD,
                "worldExported": False,
                "error": "world rebuild requires confirmWorld=true",
                "stepType": "spatial.world_build",
            }
        if confirm_world:
            confirm_world_rebuild(project_dir)
        from pipeline.spatial.world_export import run_world_build

        build = run_world_build(project_dir, graph, force_mock=False)
        return {
            "ok": True,
            "kind": DIRTY_KIND_WORLD,
            "worldExported": True,
            "build": {
                "mock": build.get("mock"),
                "pin": build.get("pin"),
            },
            "stepType": "spatial.world_build",
        }

    return {
        "ok": False,
        "error": f"unknown dirty kind {kind!r}; use place|camera|world",
        "worldExported": False,
    }


def banners_for_ui(project_dir: Path | str) -> list[dict[str, Any]]:
    """Studio banner payloads for spatial dirty state."""
    state = load_spatial_dirty(project_dir)
    banners: list[dict[str, Any]] = []
    if state.get("world_stale"):
        banners.append(
            {
                "kind": "world_stale",
                "severity": "warning",
                "message": (
                    "World pin is stale after location edits. Confirm rebuild "
                    "before re-placing acts (Gate B / H6)."
                ),
                "pendingRebuild": bool(state.get("pending_rebuild")),
            }
        )
    place_n = len(state.get("place_dirty_frames") or [])
    if place_n:
        banners.append(
            {
                "kind": "place_dirty",
                "severity": "warning",
                "message": f"{place_n} frame(s) need place+camera re-run (no world rebuild).",
                "frameIds": list(state.get("place_dirty_frames") or [])[:20],
            }
        )
    cam_n = len(state.get("camera_dirty_frames") or [])
    if cam_n:
        banners.append(
            {
                "kind": "camera_dirty",
                "severity": "info",
                "message": f"{cam_n} frame(s) need camera re-stamp only.",
                "frameIds": list(state.get("camera_dirty_frames") or [])[:20],
            }
        )
    stale = state.get("stale_scopes") or {}
    if isinstance(stale, Mapping) and stale:
        banners.append(
            {
                "kind": "scopes_stale",
                "severity": "info",
                "message": f"{len(stale)} scene scope draft(s) marked stale.",
                "sceneIds": list(stale.keys())[:20],
            }
        )
    return banners


__all__ = [
    "DIRTY_KIND_CAMERA",
    "DIRTY_KIND_PLACE",
    "DIRTY_KIND_WORLD",
    "apply_graph_edit_cascade",
    "banners_for_ui",
    "clear_camera_dirty",
    "clear_place_dirty",
    "clear_world_stale_after_rebuild",
    "confirm_world_rebuild",
    "load_spatial_dirty",
    "mark_camera_dirty",
    "mark_place_dirty",
    "mark_scope_stale",
    "mark_world_stale",
    "on_scene_cast_changed",
    "on_scene_location_changed",
    "resolve_spatial_dirty",
    "save_spatial_dirty",
    "spatial_state_path",
]
