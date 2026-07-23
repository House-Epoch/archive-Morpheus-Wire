# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""High-level engine API — the single surface the CLI and HTTP layers call.

Mirrors the original Node ``provider.js`` operations (solve_frame,
build_location, render_svg, render_capture, ping) so the JSON request/response
contract is unchanged, but everything runs in-process pure-Python.

The ``to_frame_cast_fields`` projection maps one solved entity onto the compact
blocking fields a downstream consumer (LLM agent / prompt assembler) cares about.
"""

from __future__ import annotations

import base64
import os
import tempfile
from typing import Any, Optional

from . import geometry as eng
from . import render_svg as svg_renderer

OPS = ("solve_frame", "build_location", "render_svg", "render_capture", "ping",
       "world_open", "world_validate", "world_resolve", "render_map", "render_world3d",
       "asset_catalog", "scene_get", "scene_place", "scene_camera", "scene_move")


def solve_frame(env: dict[str, Any], entities: list[dict[str, Any]],
                camera: dict[str, Any]) -> dict[str, Any]:
    """Deterministic geometry solve for one frame."""
    return eng.solve_frame(env or {}, entities or [], camera or {})


def build_location(env: dict[str, Any]) -> dict[str, Any]:
    """Per-cardinal 'what the camera sees' views + landmarks for a room."""
    return eng.derive_location_views(env or {})


def render_svg(env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any],
               solve: Optional[dict[str, Any]] = None, opts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Top-down SVG schematic (string) + the solve it was drawn from."""
    solve = solve or solve_frame(env, entities, camera)
    svg = svg_renderer.render_svg(env or {}, entities or [], camera or {}, solve=solve, opts=opts or {})
    return {"svg": svg, "solve": solve}


def render_capture(env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any],
                   out_path: Optional[str] = None, solve: Optional[dict[str, Any]] = None,
                   opts: Optional[dict[str, Any]] = None,
                   return_base64: bool = False) -> dict[str, Any]:
    """3D camera-POV PNG. Writes to ``out_path`` (a temp file if omitted).

    With ``return_base64`` the PNG bytes are also returned inline (the HTTP
    layer uses this so an agent can receive the image without a shared FS).
    """
    from . import render3d  # local import: only pulls numpy/Pillow when 3D is used

    solve = solve or solve_frame(env, entities, camera)
    tmp = None
    if not out_path:
        fd, out_path = tempfile.mkstemp(prefix="directional_capture_", suffix=".png")
        os.close(fd)
        tmp = out_path
    res = render3d.render_capture(env or {}, entities or [], camera or {}, out_path, solve=solve, opts=opts or {})
    res["solve"] = solve
    if return_base64:
        with open(res["path"], "rb") as fh:
            res["png_base64"] = base64.b64encode(fh.read()).decode("ascii")
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            res["path"] = None
    return res


def ping() -> dict[str, Any]:
    return {"pong": True, "ops": list(OPS)}


# ---------------------------------------------------------------------------
# Asset library + scene authoring (place / position / camera / act out).
# ---------------------------------------------------------------------------
def asset_catalog() -> dict[str, Any]:
    """The placeable-asset contract (actor/object names + enums)."""
    from . import assets
    return assets.catalog()


def scene_get(world: dict[str, Any], room_id: str) -> dict[str, Any]:
    """Return a room's shot payload ``{env, entities, camera}``."""
    from . import scene
    return scene.get_scene(world or {}, room_id)


def scene_place(world: dict[str, Any], room_id: str, assets: list[dict[str, Any]],
                replace: bool = False) -> dict[str, Any]:
    """Place assets into a room; returns the updated world."""
    from . import scene
    return scene.place_assets(world or {}, room_id, assets or [], replace=replace)

def scene_camera(world: dict[str, Any], room_id: str, camera: dict[str, Any]) -> dict[str, Any]:
    """Set a room's shot camera; returns the updated world."""
    from . import scene
    return scene.set_camera(world or {}, room_id, camera or {})


def scene_move(world: dict[str, Any], room_id: str,
               moves: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Apply per-entity position/pose overrides in a room; returns the updated world."""
    from . import scene
    return scene.move(world or {}, room_id, moves or {})


# ---------------------------------------------------------------------------
# Multi-scale world graph ops (the t2PV expansion).
# ---------------------------------------------------------------------------
def world_open(world: dict[str, Any]) -> dict[str, Any]:
    """Validate + normalize a world; return ``{world, problems}``.

    The returned world carries each node's exact integer world origin
    (``_world_uu``) so downstream measure/zoom/render ops need no re-derivation.
    """
    from . import worldgraph
    problems = worldgraph.validate_world(world or {})
    normalized = worldgraph.build_world(world or {})
    return {"world": worldgraph.wrap(normalized), "problems": problems}


def world_validate(world: dict[str, Any]) -> dict[str, Any]:
    """Validate a world against the graph contract; ``{valid, problems}``."""
    from . import worldgraph
    problems = worldgraph.validate_world(world or {})
    return {"valid": not problems, "problems": problems}


def world_resolve(world: dict[str, Any], ref: str,
                  here: Optional[str] = None) -> dict[str, Any]:
    """Resolve a reference to ``{world_uu, scale, kind, id}`` against a world."""
    from . import worldgraph
    return worldgraph.resolve_ref(ref, world or {}, here=here)


def render_map(world: dict[str, Any], root: str, out_path: Optional[str] = None,
               opts: Optional[dict[str, Any]] = None,
               return_base64: bool = False) -> dict[str, Any]:
    """Top-down PNG map of scope node ``root`` (its children placed in scale)."""
    from . import render_map as map_renderer

    tmp = None
    if not out_path:
        fd, out_path = tempfile.mkstemp(prefix="directional_map_", suffix=".png")
        os.close(fd)
        tmp = out_path
    res = map_renderer.render_map(world or {}, root, out_path, opts=opts or {})
    if return_base64:
        with open(res["path"], "rb") as fh:
            res["png_base64"] = base64.b64encode(fh.read()).decode("ascii")
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            res["path"] = None
    return res


def render_world3d(world: dict[str, Any], root: str, out_path: Optional[str] = None,
                   opts: Optional[dict[str, Any]] = None,
                   return_base64: bool = False) -> dict[str, Any]:
    """3D perspective render of scope ``root`` (building dollhouse / municipal massing)."""
    from . import render_world3d as world3d

    tmp = None
    if not out_path:
        fd, out_path = tempfile.mkstemp(prefix="directional_world3d_", suffix=".png")
        os.close(fd)
        tmp = out_path
    res = world3d.render_world3d(world or {}, root, out_path, opts=opts or {})
    if return_base64:
        with open(res["path"], "rb") as fh:
            res["png_base64"] = base64.b64encode(fh.read()).decode("ascii")
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            res["path"] = None
    return res


def render_act(world: dict[str, Any], act_doc: dict[str, Any], beat_index: int,
               out_path: Optional[str] = None, *,
               root: Optional[str] = None,
               opts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Render one beat of an act instance overlaid on the world_construct.

    ``world`` is the constructed map (a t2pv worldgraph); ``act_doc`` is an
    act_instance overlay. The beat's named items (people/cameras/objects/routes)
    are resolved to world µu and drawn on top of the construct at the chosen
    ``root`` zoom (defaults to the act's construct node, else the map root). A
    beat camera drives the shot.

    ``opts["force_shot"]`` (with ``opts["shot"]``) overrides a beat-placed camera
    with a framing preset — used by CLI ``--shot`` so bad eyes can be salvaged.
    When every active person is staged ``in`` a room and no explicit root is
    given, the view auto-zooms to that room so interior action is visible.
    """
    from . import act_instance, render_world3d as world3d, worldgraph

    act_instance.stamp_kind_ids(act_doc)
    rb = act_instance.resolve_beat(act_doc, world, beat_index)
    inner = worldgraph._unwrap(world)
    nodes = inner.get("nodes") or {}
    act = act_instance._unwrap_act(act_doc)
    view_root = root or str(act.get("construct") or "") or str(inner.get("root") or "")
    if view_root not in nodes:
        view_root = str(inner.get("root") or "")

    # Interior beats: if all placed people share one room `in`, prefer that room
    # so Ann-in-tea-room is not rendered as a distant exterior massing shot.
    if root is None:
        rooms_in = {
            str(it.get("in"))
            for it in rb["items"]
            if it.get("kind") == "person" and it.get("in")
        }
        if len(rooms_in) == 1:
            rid = next(iter(rooms_in))
            if rid in nodes and str(nodes[rid].get("kind")) == "room":
                view_root = rid

    o = dict(opts or {})
    cam = rb.get("camera")
    camera_view = bool(o.get("camera_view") or o.get("strict_camera"))
    # True camera POV: always use a placed lens (promote/synthesize if needed)
    # and never let force_shot / framing presets replace it.
    if camera_view:
        cam = act_instance.ensure_camera_view(rb)
        o.pop("force_shot", None)
        o.pop("shot", None)
    active_cam_id = None
    beats = act.get("beats") or []
    if 0 <= rb["beat"] < len(beats):
        cref = beats[rb["beat"]].get("camera")
        if isinstance(cref, str):
            active_cam_id = cref
    # In camera_view mode hide ALL camera meshes (we're looking through one)
    if camera_view:
        hide_cams = {it["id"] for it in rb["items"] if it.get("kind") == "camera"}
        if active_cam_id:
            hide_cams.add(active_cam_id)
        overlay = [it for it in rb["items"] if it.get("id") not in hide_cams]
    else:
        # don't draw the camera we're looking THROUGH (it would flood the near plane)
        overlay = [it for it in rb["items"] if it.get("id") != active_cam_id]
    # Interior room zoom: drop far exterior overlay items so the room fills
    # the frame (routes/cameras/people staged outside explode the bbox).
    if view_root in nodes and str(nodes[view_root].get("kind")) == "room":
        room_uu = nodes[view_root].get("_world_uu") or {}
        if not room_uu:
            from . import worldgraph as _wg
            _wg.build_world(world)
            room_uu = (inner.get("nodes") or {}).get(view_root, {}).get("_world_uu") or {}
        rx, ry, rz = int(room_uu.get("x", 0)), int(room_uu.get("y", 0)), int(room_uu.get("z", 0))
        near: list = []
        for it in overlay:
            if str(it.get("in") or "") == view_root:
                near.append(it)
                continue
            if it.get("kind") == "route":
                continue
            wu = it.get("world_uu") or {}
            if not wu:
                continue
            # ~12 m of the room centre keeps doorstep props; not quarter-scale
            if (abs(int(wu.get("x", 0)) - rx) <= 12000
                    and abs(int(wu.get("z", 0)) - rz) <= 12000
                    and abs(int(wu.get("y", 0)) - ry) <= 4000):
                near.append(it)
        overlay = near
    o["overlay"] = overlay
    force_shot = bool(o.get("force_shot")) and bool(o.get("shot")) and not camera_view
    if cam and not force_shot:
        if cam.get("eye_uu"):
            o["overlay_camera"] = cam
        if cam.get("shot") and not camera_view:
            o["shot"] = cam["shot"]
        if cam.get("fov"):
            o["fov"] = cam["fov"]
    elif cam and force_shot and cam.get("fov") and not o.get("fov"):
        o["fov"] = cam["fov"]

    tmp = None
    if not out_path:
        fd, out_path = tempfile.mkstemp(prefix="directional_act_", suffix=".png")
        os.close(fd)
        tmp = out_path
    res = world3d.render_world3d(world or {}, view_root, out_path, opts=o)
    res.update({"beat": rb["beat"], "event": rb["event"],
                "item_count": len(rb["items"]), "root": view_root,
                "camera_view": camera_view,
                "camera_source": (cam or {}).get("source") if cam else None})
    return res


def to_frame_cast_fields(solved_entity: dict[str, Any]) -> dict[str, Any]:
    """Map one solved entity onto compact blocking fields for a consumer."""
    return {
        "position": solved_entity.get("screen_position", ""),
        "depth": solved_entity.get("depth", ""),
        "head_facing": solved_entity.get("head_facing", ""),
        "body_facing": solved_entity.get("body_facing", ""),
        "eye_direction": solved_entity.get("eye_direction", ""),
    }


def blocking_by_entity(solve: dict[str, Any]) -> dict[str, dict]:
    """{entity_id: compact blocking fields} for every solved entity."""
    out: dict[str, dict] = {}
    for e in (solve or {}).get("entities", []) or []:
        eid = e.get("id")
        if eid:
            out[str(eid)] = to_frame_cast_fields(e)
    return out


def handle(req: dict[str, Any]) -> dict[str, Any]:
    """Dispatch one provider-style request dict to its op. Raises on bad input."""
    op = (req or {}).get("op")
    if op == "ping":
        return ping()
    if op == "solve_frame":
        return solve_frame(req.get("env"), req.get("entities"), req.get("camera"))
    if op == "build_location":
        return build_location(req.get("env"))
    if op == "render_svg":
        return render_svg(req.get("env"), req.get("entities"), req.get("camera"),
                          solve=req.get("solve"), opts=req.get("opts"))
    if op == "render_capture":
        return render_capture(req.get("env"), req.get("entities"), req.get("camera"),
                              out_path=req.get("out_path"), solve=req.get("solve"),
                              opts=req.get("opts"), return_base64=bool(req.get("return_base64")))
    if op == "world_open":
        return world_open(req.get("world"))
    if op == "world_validate":
        return world_validate(req.get("world"))
    if op == "world_resolve":
        return world_resolve(req.get("world"), req.get("ref"), here=req.get("here"))
    if op == "render_map":
        return render_map(req.get("world"), req.get("root"), out_path=req.get("out_path"),
                          opts=req.get("opts"), return_base64=bool(req.get("return_base64")))
    if op == "render_world3d":
        return render_world3d(req.get("world"), req.get("root"), out_path=req.get("out_path"),
                              opts=req.get("opts"), return_base64=bool(req.get("return_base64")))
    if op == "asset_catalog":
        return asset_catalog()
    if op == "scene_get":
        return scene_get(req.get("world"), req.get("room"))
    if op == "scene_place":
        return scene_place(req.get("world"), req.get("room"), req.get("assets"),
                           replace=bool(req.get("replace")))
    if op == "scene_camera":
        return scene_camera(req.get("world"), req.get("room"), req.get("camera"))
    if op == "scene_move":
        return scene_move(req.get("world"), req.get("room"), req.get("moves"))
    if op == "construct_catalog":
        from . import world_construct
        return world_construct.catalog(req.get("world"))
    if op == "act_validate":
        from . import act_instance
        return {"problems": act_instance.validate_act(req.get("act"), req.get("world"))}
    if op == "act_resolve":
        from . import act_instance
        return {"beats": act_instance.resolve(req.get("act"), req.get("world"))}
    if op == "render_act":
        return render_act(req.get("world"), req.get("act"), int(req.get("beat", 0)),
                          out_path=req.get("out_path"), root=req.get("root"),
                          opts=req.get("opts"))
    raise ValueError(f"unknown op: {op!r}")


__all__ = [
    "OPS", "solve_frame", "build_location", "render_svg", "render_capture",
    "ping", "world_open", "world_validate", "world_resolve", "render_map", "render_world3d",
    "asset_catalog", "scene_get", "scene_place", "scene_camera", "scene_move",
    "render_act", "to_frame_cast_fields", "blocking_by_entity", "handle",
]
