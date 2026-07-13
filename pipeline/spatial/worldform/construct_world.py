"""Optional zoom-ladder packaging (streamlined for Morpheuse).

The full MapCog construct_world (architect, city PCG, enrichment) is not ported.
WorldForm compile uses ``worldform.compile_text`` / ``compile_plan`` only.
Camera orbits for location previs live in ``default_cameras`` + ``orbit_grid``.
"""

from __future__ import annotations

from typing import Any, Optional


def render_zoom_ladder(
    construct: dict[str, Any],
    out_dir: str,
    *,
    include_camera_pack: bool = True,
    width: int = 640,
    **_kwargs: Any,
) -> dict[str, Any]:
    """Minimal zoom stub: optional default camera pack only (no city ladder)."""
    result: dict[str, Any] = {
        "ok": True,
        "views": {},
        "cameras": [],
        "errors": [],
        "stub": True,
    }
    if not include_camera_pack:
        return result
    try:
        from . import default_cameras

        pack = default_cameras.render_default_camera_pack(
            construct,
            out_dir,
            width=width,
            budget="lite",
        )
        result["cameras"] = list(pack.get("cameras") or [])
        result["views"] = dict(pack.get("views") or {})
        result["errors"] = list(pack.get("errors") or [])
    except Exception as exc:  # noqa: BLE001
        result["ok"] = False
        result["errors"].append(f"{type(exc).__name__}: {exc}")
    return result


def zoom_roots(construct: dict[str, Any]) -> list[str]:
    world = construct.get("world") if isinstance(construct.get("world"), dict) else construct
    root = str((world or {}).get("root") or "")
    return [root] if root else []


__all__ = ["render_zoom_ladder", "zoom_roots"]
