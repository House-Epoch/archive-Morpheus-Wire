"""G-M6 — Spatial dirty cascade for scene/location/cast edits.

Scene location or cast_present change → ``mapcog_scope_status=stale``.
If a world pin exists and the location set changed → ``world_stale`` (rebuild
only after user confirm).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, MutableMapping, Optional, Sequence


def spatial_state_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / "spatial" / "dirty.json"


def load_spatial_dirty(project_dir: Path | str) -> dict[str, Any]:
    path = spatial_state_path(project_dir)
    if not path.is_file():
        return {
            "world_stale": False,
            "world_version": "",
            "stale_scopes": {},
            "pending_rebuild": False,
            "events": [],
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {
            "world_stale": False,
            "world_version": "",
            "stale_scopes": {},
            "pending_rebuild": False,
            "events": [],
        }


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
) -> dict[str, Any]:
    """Hook for gate_ops: cascade spatial dirty from narrative field edits."""
    fname = str(field or "").strip()
    if fname == "primary_location":
        return on_scene_location_changed(
            project_dir,
            beat_id,
            old_location=str(old_value or ""),
            new_location=str(new_value or ""),
            world_version=world_version,
        )
    if fname == "cast_present":
        return on_scene_cast_changed(project_dir, beat_id)
    return load_spatial_dirty(project_dir)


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
    "apply_graph_edit_cascade",
    "banners_for_ui",
    "clear_world_stale_after_rebuild",
    "confirm_world_rebuild",
    "load_spatial_dirty",
    "mark_scope_stale",
    "mark_world_stale",
    "on_scene_cast_changed",
    "on_scene_location_changed",
    "save_spatial_dirty",
    "spatial_state_path",
]
