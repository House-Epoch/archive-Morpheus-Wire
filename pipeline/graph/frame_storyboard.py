"""Per-frame visual grounding + 3x3 scene storyboard (Stage-2 authoring).

Supports ``location_integration_plan.md`` Part A: synchronous per-frame
camera/cast authoring needs (a) a top-down floorplan render with the cast +
camera markers placed on the grid and the single camera-view render for the
frame being authored (the agent's "main focus"), and (b) a fixed 3x3 labeled
storyboard board stitched from the scene's frames (the "coherence layer").

This module is the only place that turns a per-frame ``frame_intent`` (the dict
returned by :func:`pipeline.graph.scene_construction.cold_place_items`) into the
Stage-2 grounding artifacts. It REUSES the directional engine provider and the
floorplan->env builder the same way :mod:`pipeline.handlers.location_grid` does
(engine 3D capture -> SVG raster -> flat placeholder), and defines its OWN 3x3
stitch geometry (distinct from location_grid's 2x2 ``_GRID_*`` / ``_cell_box``).

Every public entry point is additive + fail-safe: when the Node engine / Chromium
capture is unavailable, or anything raises, callers still get usable PLACEHOLDER
PNGs (labeled blank tiles) rather than an exception or a None that breaks them.
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)


# ── 3x3 storyboard geometry (LOCAL — distinct from location_grid's 2x2) ───────
# A fixed 3x3 board: three cells per axis with a separator band between and
# around them. The unpainted separator-colored canvas shows through the gaps,
# so the bars are produced automatically (same trick as location_grid's stitch).
# Canvas works out to 1488 x 858 (~16:9) so the board stays legible while keeping
# token-image cost bounded.
_SB_COLS = 3
_SB_ROWS = 3
_SB_CELLS = _SB_COLS * _SB_ROWS                       # 9
_SB_SEP_PX = 12                                       # separator / outer border bar
_SB_CELL_W = 480                                      # per-cell width
_SB_CELL_H = 270                                      # per-cell height (16:9 cell)
_SB_LABEL_BAND_PX = 26                                # corner label-chip height
_SB_SEP_COLOR = (8, 10, 14)                           # bold dark separator / blank cell
_SB_LABEL_BG = (0, 0, 0)
_SB_LABEL_FG = (255, 255, 255)
# Canvas = border + (cell + sep) * N on each axis.
_SB_CANVAS_W = _SB_SEP_PX + _SB_COLS * (_SB_CELL_W + _SB_SEP_PX)   # 1488
_SB_CANVAS_H = _SB_SEP_PX + _SB_ROWS * (_SB_CELL_H + _SB_SEP_PX)   # 858


def _sb_cell_box(col: int, row: int) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of board cell (col, row) at full canvas size.

    Local to this module — does NOT reuse location_grid's 2x2 ``_cell_box``.
    """
    left = _SB_SEP_PX + col * (_SB_CELL_W + _SB_SEP_PX)
    top = _SB_SEP_PX + row * (_SB_CELL_H + _SB_SEP_PX)
    return left, top, left + _SB_CELL_W, top + _SB_CELL_H


# ── Floorplan top-down render geometry ────────────────────────────────────────
_FP_W = 768                                           # floorplan render width
_FP_H = 768                                           # floorplan render height (square top-down)
_FP_MARGIN = 48                                       # inset from the canvas edge to the room extent
_FP_BG = (18, 22, 30)
_FP_ROOM_BG = (30, 36, 48)
_FP_ROOM_LINE = (90, 104, 128)
_FP_GRID_LINE = (44, 52, 66)
_FP_CAST_FILL = (76, 168, 255)                        # cast marker (blue dot)
_FP_PROP_FILL = (255, 176, 64)                        # prop marker (amber dot)
_FP_CAM_FILL = (255, 92, 92)                          # camera marker (red arrow)
_FP_DOT_R = 12                                        # marker dot radius (px)

# Camera-view render size (mirrors the per-frame blocking POV size).
_CAM_W = 768
_CAM_H = 432
_CAM_PLACEHOLDER_BG = (27, 34, 48)


def _font(size: int = 13) -> Optional[ImageFont.ImageFont]:
    """A best-effort font; falls back to PIL's bitmap default, then None."""
    try:
        return ImageFont.truetype("arial.ttf", size)
    except Exception:  # noqa: BLE001 - any font load failure -> bitmap default
        try:
            return ImageFont.load_default()
        except Exception:  # noqa: BLE001
            return None


def _provider_or_none(provider: Any) -> Any:
    """Lazily construct the same directional provider ``location_grid`` uses.

    Mirrors ``_render_cardinal_panels``: a None provider tries to build a
    :class:`pipeline.directional.DirectionalProvider`. Fail-safe — when the Node
    engine is unavailable (no ``node`` on PATH, provider missing) we return None
    so the caller falls straight through to the placeholder tile.
    """
    if provider is not None:
        return provider
    try:
        from pipeline.directional import DirectionalProvider

        return DirectionalProvider()
    except Exception as exc:  # noqa: BLE001 - engine unavailable -> placeholder path
        logger.debug("directional provider unavailable, using placeholders: %s", exc)
        return None


def _resolve_floorplan(location: Any) -> Any:
    """Pull a floorplan model/dict out of whatever ``location`` shape was passed.

    Accepts a LocationNode-like object (``.floorplan``), a ``Floorplan`` model, a
    dict floorplan, or None. Returns the floorplan (model or dict) or None.
    """
    if location is None:
        return None
    fp = getattr(location, "floorplan", None)
    if fp is not None:
        return fp
    # The location may itself BE the floorplan (model or dict).
    if isinstance(location, Mapping):
        if location.get("walls") is not None or location.get("objects") is not None:
            return location
        return None
    if getattr(location, "walls", None) is not None or getattr(location, "objects", None) is not None:
        return location
    return None


def _build_env(location: Any, frame_id: str) -> Optional[dict]:
    """Build the engine ``env`` from the location's floorplan. None on failure."""
    fp = _resolve_floorplan(location)
    if fp is None:
        return None
    try:
        from pipeline.graph.directional_bridge import build_env_from_floorplan
        from pipeline.graph.schema_support import Floorplan

        if isinstance(fp, Mapping):
            fp = Floorplan(**fp)
        return build_env_from_floorplan(fp, str(frame_id or "loc"))
    except Exception as exc:  # noqa: BLE001 - bad floorplan -> placeholder path
        logger.debug("env build failed for %s: %s", frame_id, exc)
        return None


def _half_extents(env: Optional[Mapping]) -> tuple[float, float]:
    """(half_width, half_depth) world half-extents from an env's grid (default 8x8)."""
    grid = (env or {}).get("grid") or {} if isinstance(env, Mapping) else {}
    return float(grid.get("width", 8.0)) / 2.0, float(grid.get("depth", 8.0)) / 2.0


def _placeholder_tile(
    path: Path, size: tuple[int, int], label: str, bg: tuple[int, int, int]
) -> Path:
    """Write a flat labeled placeholder PNG so the artifact always exists."""
    img = Image.new("RGB", size, bg)
    try:
        draw = ImageDraw.Draw(img)
        font = _font(15)
        draw.text((10, 8), label, fill=(210, 218, 230), font=font)
    except Exception:  # noqa: BLE001 - label is additive; never fail the placeholder
        pass
    img.save(path)
    return path


# ── normalized (-1..1) -> pixel mapping for the top-down floorplan ────────────
def _norm_to_px(x: float, z: float, w: int, h: int) -> tuple[int, int]:
    """Map a normalized room coord (-1..1) to floorplan pixels.

    +x = east -> right, +z = north -> UP (screen y inverted). 0,0 = room center.
    """
    try:
        nx = max(-1.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        nx = 0.0
    try:
        nz = max(-1.0, min(1.0, float(z)))
    except (TypeError, ValueError):
        nz = 0.0
    inner_w = w - 2 * _FP_MARGIN
    inner_h = h - 2 * _FP_MARGIN
    px = _FP_MARGIN + (nx + 1.0) / 2.0 * inner_w
    # +z is NORTH -> up, so larger z -> smaller pixel-y.
    py = _FP_MARGIN + (1.0 - (nz + 1.0) / 2.0) * inner_h
    return int(round(px)), int(round(py))


_CARDINAL_DXZ: dict[str, tuple[float, float]] = {
    # facing -> (dx, dz) unit direction in normalized room space (+z = north/up)
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
}


def _camera_dir_vector(camera: Mapping, placements: Sequence[Mapping]) -> tuple[float, float]:
    """Unit (dx, dz) the camera arrow points, in normalized room space.

    Prefers the camera's cardinal ``facing``; for a focus camera with no usable
    facing, points from the camera toward the ``on`` subject's placement. Falls
    back to north.
    """
    facing = str((camera or {}).get("facing") or "").strip().lower()
    if facing in _CARDINAL_DXZ:
        return _CARDINAL_DXZ[facing]
    # Focus camera: aim at the subject.
    on = str((camera or {}).get("on") or "").strip()
    if on:
        for p in placements or []:
            if str((p or {}).get("entity_id") or "") == on:
                cx = float((camera or {}).get("x", 0.0) or 0.0)
                cz = float((camera or {}).get("z", 0.0) or 0.0)
                dx = float(p.get("x", 0.0) or 0.0) - cx
                dz = float(p.get("z", 0.0) or 0.0) - cz
                mag = math.hypot(dx, dz)
                if mag > 1e-6:
                    return dx / mag, dz / mag
    return _CARDINAL_DXZ["north"]


def _draw_camera_marker(
    draw: "ImageDraw.ImageDraw", cx_px: int, cy_px: int, dx: float, dz: float
) -> None:
    """Draw the camera as a triangle/arrow at (cx_px, cy_px) pointing (dx, dz).

    ``dz`` is in room space (+z = up); screen-y is inverted, so the screen
    direction is (dx, -dz).
    """
    sdx, sdy = dx, -dz
    mag = math.hypot(sdx, sdy)
    if mag < 1e-6:
        sdx, sdy, mag = 0.0, -1.0, 1.0
    sdx, sdy = sdx / mag, sdy / mag
    # Perpendicular for the arrow base.
    pdx, pdy = -sdy, sdx
    length = 26
    half_base = 13
    tip = (cx_px + sdx * length, cy_px + sdy * length)
    base_l = (cx_px - sdx * 6 + pdx * half_base, cy_px - sdy * 6 + pdy * half_base)
    base_r = (cx_px - sdx * 6 - pdx * half_base, cy_px - sdy * 6 - pdy * half_base)
    try:
        draw.polygon([tip, base_l, base_r], fill=_FP_CAM_FILL)
    except Exception:  # noqa: BLE001 - marker is additive
        pass


def _render_floorplan_topdown(
    env: Optional[dict], frame_intent: Mapping, out_path: Path
) -> Path:
    """Draw the pure-Python top-down floorplan with cast + camera markers.

    Always succeeds: even with no env it renders an empty room outline so the
    artifact exists. The room extent is drawn from the env grid (or a default
    square), each placement as a labeled dot, and the camera as an arrow.
    """
    img = Image.new("RGB", (_FP_W, _FP_H), _FP_BG)
    draw = ImageDraw.Draw(img)
    font = _font(12)

    # Room rectangle (the full -1..1 normalized extent maps to the inset box).
    room_l, room_t = _FP_MARGIN, _FP_MARGIN
    room_r, room_b = _FP_W - _FP_MARGIN, _FP_H - _FP_MARGIN
    try:
        draw.rectangle((room_l, room_t, room_r, room_b), fill=_FP_ROOM_BG, outline=_FP_ROOM_LINE, width=3)
        # Light center cross + quarter grid for spatial reference.
        cx, cy = (room_l + room_r) // 2, (room_t + room_b) // 2
        draw.line((cx, room_t, cx, room_b), fill=_FP_GRID_LINE, width=1)
        draw.line((room_l, cy, room_r, cy), fill=_FP_GRID_LINE, width=1)
        # Cardinal hints (N up, S down, E right, W left).
        draw.text((cx - 4, room_t + 4), "N", fill=_FP_ROOM_LINE, font=font)
        draw.text((cx - 4, room_b - 18), "S", fill=_FP_ROOM_LINE, font=font)
        draw.text((room_r - 16, cy - 6), "E", fill=_FP_ROOM_LINE, font=font)
        draw.text((room_l + 6, cy - 6), "W", fill=_FP_ROOM_LINE, font=font)
    except Exception:  # noqa: BLE001 - decoration is additive
        pass

    # Structures drawn at their REAL footprint when a size is known (a big stage
    # reads as a big rectangle, not a dot); else a small square. A greedy
    # anti-overlap placer keeps dense scenes legible instead of stacking text.
    half_w, half_d = _half_extents(env)
    _label_boxes: list[tuple[float, float, float, float]] = []

    def _place_label(ax: float, ay: float, text: str, fill) -> None:
        if not text:
            return
        try:
            tb = draw.textbbox((ax, ay), text, font=font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
        except Exception:  # noqa: BLE001 - metrics best-effort
            tw, th = len(text) * 6, 12
        y = ay
        for _ in range(10):  # nudge down until clear of prior labels (capped)
            box = (ax, y, ax + tw, y + th)
            if not any(box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1]
                       for b in _label_boxes):
                break
            y += th + 2
        _label_boxes.append((ax, y, ax + tw, y + th))
        draw.rectangle((ax - 1, y - 1, ax + tw + 1, y + th + 1), fill=(18, 22, 30))
        draw.text((ax, y), text, fill=fill, font=font)

    try:
        for s in (env or {}).get("structures", []) or []:
            pos = (s or {}).get("pos") or {}
            wx, wz = float(pos.get("x", 0.0)), float(pos.get("z", 0.0))
            nx = (wx / half_w) if half_w else 0.0
            nz = (wz / half_d) if half_d else 0.0
            sx, sy = _norm_to_px(nx, nz, _FP_W, _FP_H)
            size = (s or {}).get("size") or {}
            sw = float(size.get("w", 0.0) or 0.0)
            sd = float(size.get("d", size.get("l", 0.0)) or 0.0)
            if sw > 0 and sd > 0 and half_w and half_d:
                x0, y0 = _norm_to_px((wx - sw / 2) / half_w, (wz - sd / 2) / half_d, _FP_W, _FP_H)
                x1, y1 = _norm_to_px((wx + sw / 2) / half_w, (wz + sd / 2) / half_d, _FP_W, _FP_H)
                draw.rectangle((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)),
                               outline=_FP_PROP_FILL, width=2)
            else:
                draw.rectangle((sx - 8, sy - 8, sx + 8, sy + 8), outline=_FP_PROP_FILL, width=2)
            _place_label(sx + 10, sy - 6, str((s or {}).get("id") or ""), _FP_PROP_FILL)
    except Exception:  # noqa: BLE001 - structures are additive
        pass

    # Cast / prop placement dots (frame_intent coords are normalized -1..1).
    placements = list((frame_intent or {}).get("placements") or [])
    for p in placements:
        try:
            eid = str((p or {}).get("entity_id") or "")
            px, py = _norm_to_px(p.get("x", 0.0), p.get("z", 0.0), _FP_W, _FP_H)
            fill = _FP_CAST_FILL if eid.startswith("cast_") else _FP_PROP_FILL
            draw.ellipse((px - _FP_DOT_R, py - _FP_DOT_R, px + _FP_DOT_R, py + _FP_DOT_R),
                         fill=fill, outline=(0, 0, 0))
            _place_label(px + _FP_DOT_R + 2, py - 7, eid, (225, 230, 240))
        except Exception:  # noqa: BLE001 - one bad placement never drops the render
            continue

    # Camera marker + arrow.
    camera = (frame_intent or {}).get("camera") or {}
    try:
        cam_x = float(camera.get("x", 0.0) or 0.0)
        cam_z = float(camera.get("z", 0.0) or 0.0)
        cpx, cpy = _norm_to_px(cam_x, cam_z, _FP_W, _FP_H)
        dx, dz = _camera_dir_vector(camera, placements)
        draw.ellipse((cpx - 7, cpy - 7, cpx + 7, cpy + 7), fill=_FP_CAM_FILL, outline=(0, 0, 0))
        _draw_camera_marker(draw, cpx, cpy, dx, dz)
        mode = str(camera.get("mode") or "global")
        draw.text((cpx + 10, cpy + 8), f"cam:{mode}", fill=_FP_CAM_FILL, font=font)
    except Exception:  # noqa: BLE001 - camera marker is additive
        pass

    img.save(out_path)
    return out_path


def _frame_camera_engine_dict(camera: Mapping, env: Optional[Mapping]) -> dict:
    """Map a ``frame_intent["camera"]`` to the engine camera dict the provider takes.

    Mirrors ``directional_bridge.build_engine_inputs``: focus cameras pass
    ``on``/``ots``/``angle``/``dist``; global cameras pass world ``pos`` + cardinal
    ``facing``. The frame_intent x/z are normalized (-1..1) so they are scaled to
    world by the env half-extents (matching the rest of the pipeline).
    """
    half_w, half_d = _half_extents(env)
    mode = str((camera or {}).get("mode") or "global").lower()
    if mode == "focus":
        return {
            "mode": "focus",
            "on": str((camera or {}).get("on") or ""),
            "ots": str((camera or {}).get("ots") or ""),
            "angle": str((camera or {}).get("angle") or ""),
            "dist": float((camera or {}).get("dist", 0.0) or 0.0),
        }
    try:
        wx = float((camera or {}).get("x", 0.0) or 0.0) * half_w
        wz = float((camera or {}).get("z", 0.0) or 0.0) * half_d
    except (TypeError, ValueError):
        wx, wz = 0.0, 0.0
    return {
        "mode": "global",
        "pos": {"x": wx, "z": wz},
        "facing": str((camera or {}).get("facing") or "north").lower() or "north",
    }


def _frame_entities(frame_intent: Mapping, env: Optional[Mapping]) -> list[dict]:
    """Map frame_intent placements -> engine entities (world coords).

    Mirrors ``build_engine_inputs``: cast_* -> kind=cast, else prop; normalized
    (-1..1) x/z scaled to world by the env half-extents; posture/surface passed
    through. Best-effort — a malformed placement is skipped.
    """
    half_w, half_d = _half_extents(env)
    out: list[dict] = []
    for p in (frame_intent or {}).get("placements") or []:
        try:
            eid = str((p or {}).get("entity_id") or "")
            if not eid:
                continue
            kind = "cast" if eid.startswith("cast_") else "prop"
            ent = {
                "id": eid,
                "kind": kind,
                "pos": {"x": float(p.get("x", 0.0) or 0.0) * half_w,
                        "z": float(p.get("z", 0.0) or 0.0) * half_d},
                "facing": str(p.get("facing") or ""),
                "looking_at": str(p.get("looking_at") or ""),
                "posture": str(p.get("posture") or "") or "standing",
                "surface": str(p.get("surface") or "") or "floor",
            }
            out.append(ent)
        except Exception:  # noqa: BLE001 - skip a bad placement
            continue
    return out


def _render_camera_view(
    env: Optional[dict], frame_intent: Mapping, provider: Any, out_path: Path
) -> Path:
    """Render the single camera-view PNG matching ``frame_intent["camera"]``.

    Mirrors ``location_grid._render_cardinal_panels``: try the engine 3D capture
    (puppeteer + three), fall back to the SVG schematic rasterized via cairosvg,
    and finally write a flat labeled placeholder. Always returns an existing path.
    """
    camera = (frame_intent or {}).get("camera") or {}
    label = f"camera-view {str(camera.get('facing') or camera.get('mode') or '')}".strip()

    if env is not None and provider is not None:
        engine_cam = _frame_camera_engine_dict(camera, env)
        entities = _frame_entities(frame_intent, env)
        # 1) Preferred: engine 3D capture straight to PNG.
        try:
            provider.render_capture(  # type: ignore[attr-defined]
                env, entities, engine_cam, str(out_path),
                # labels ON: this is the OBSERVABILITY grounding render the Frame
                # Contract Writer reads — entity names/facing + legend must show.
                opts={"width": _CAM_W, "height": _CAM_H, "labels": True},
            )
            if out_path.exists() and out_path.stat().st_size > 0:
                return out_path
        except Exception as exc:  # noqa: BLE001 - fall through to SVG raster
            logger.debug("camera-view render_capture unavailable: %s", exc)
        # 2) Fallback: SVG schematic rasterized via cairosvg.
        try:
            import cairosvg

            res = provider.render_svg(env, entities, engine_cam)  # type: ignore[attr-defined]
            svg = res.get("svg") if isinstance(res, dict) else None
            if svg:
                cairosvg.svg2png(
                    bytestring=svg.encode("utf-8"),
                    write_to=str(out_path),
                    output_width=_CAM_W, output_height=_CAM_H,
                )
                if out_path.exists() and out_path.stat().st_size > 0:
                    return out_path
        except Exception as exc:  # noqa: BLE001 - fall through to placeholder
            logger.debug("camera-view render_svg raster unavailable: %s", exc)

    # 3) Last resort: a flat labeled placeholder tile.
    return _placeholder_tile(out_path, (_CAM_W, _CAM_H), label or "camera-view", _CAM_PLACEHOLDER_BG)


def render_frame_grounding(
    location: Any,
    frame_intent: dict,
    *,
    out_dir: Any,
    frame_id: str,
    provider: Any = None,
) -> dict:
    """Render the per-frame visual grounding artifacts for ONE frame.

    ``frame_intent`` is the dict from
    :func:`pipeline.graph.scene_construction.cold_place_items`:
    ``{"placements": [{entity_id, x, z, facing, looking_at, posture, surface}, ...],
    "camera": {mode, x, z, facing, on, ots, angle, dist}}``.

    Returns ``{"floorplan": Path|None, "camera_view": Path|None}``:
      * ``floorplan`` — a TOP-DOWN render of the room with cast + camera markers
        placed on the normalized grid (pure-Python PIL; always produced).
      * ``camera_view`` — the single camera-view render matching
        ``frame_intent["camera"]`` (engine 3D capture -> SVG raster -> placeholder).

    Fail-safe by contract: when the directional engine / Chromium capture is
    unavailable or anything raises, each artifact falls back to a usable
    PLACEHOLDER PNG path rather than raising or returning a None that breaks the
    caller. Never raises on ordinary input.
    """
    if not isinstance(frame_intent, Mapping):
        frame_intent = {}
    fid = str(frame_id or "frame")

    try:
        ground_dir = Path(out_dir) / "frames" / "grounding"
        ground_dir.mkdir(parents=True, exist_ok=True)
    except Exception as exc:  # noqa: BLE001 - cannot make output dir -> best effort cwd
        logger.warning("grounding out_dir unavailable (%s); falling back to cwd", exc)
        try:
            ground_dir = Path(".")
        except Exception:  # noqa: BLE001
            return {"floorplan": None, "camera_view": None}

    fp_path = ground_dir / f"{fid}_floorplan.png"
    cam_path = ground_dir / f"{fid}_camview.png"

    env = _build_env(location, fid)
    prov = _provider_or_none(provider)

    # (1) Top-down floorplan with markers — pure-Python, always succeeds.
    try:
        floorplan_out = _render_floorplan_topdown(env, frame_intent, fp_path)
    except Exception as exc:  # noqa: BLE001 - never raise on the floorplan
        logger.warning("frame floorplan render failed for %s: %s", fid, exc)
        floorplan_out = _placeholder_tile(fp_path, (_FP_W, _FP_H), f"floorplan {fid}", _FP_BG)

    # (2) Camera-view render — engine if available, else placeholder.
    try:
        camview_out = _render_camera_view(env, frame_intent, prov, cam_path)
    except Exception as exc:  # noqa: BLE001 - never raise on the camera view
        logger.warning("frame camera-view render failed for %s: %s", fid, exc)
        camview_out = _placeholder_tile(cam_path, (_CAM_W, _CAM_H), f"camera-view {fid}", _CAM_PLACEHOLDER_BG)

    return {"floorplan": floorplan_out, "camera_view": camview_out}


def select_storyboard_window(
    frame_ids: list[str], center_frame_id: Any = None
) -> list:
    """Pick the 9 (3x3 row-major) frame ids that fill the storyboard board.

    Scene-length handling (``location_integration_plan.md`` §4.2):
      * ``len <= 9`` — partial fill in scene/frame order; remaining cells ``None``.
      * ``len == 9`` — one frame per cell, in order.
      * ``len > 9``  — a sliding 3x3 window CENTERED on ``center_frame_id`` (its
        nearest neighbors before/after in scene order), CLAMPED at the scene edges
        so the first/last frames sit off-center rather than padding past the scene.

    ``center_frame_id`` ``None``/absent (or not in ``frame_ids``) behaves as the
    ``<=9`` / first-window case (start at the scene's first frame). Returns a list
    of exactly 9 ``frame_id``-or-``None`` entries. Never raises.
    """
    ids = list(frame_ids or [])
    n = len(ids)

    # <= 9: partial fill in order, pad with None.
    if n <= _SB_CELLS:
        return (ids + [None] * _SB_CELLS)[:_SB_CELLS]

    # > 9: sliding window of 9 centered on center_frame_id, clamped to [0, n-9].
    try:
        center_idx = ids.index(center_frame_id) if center_frame_id is not None else 0
    except ValueError:
        center_idx = 0
    # Center cell is index 4 of the 3x3 board, so start 4 before the center.
    start = center_idx - (_SB_CELLS // 2)
    start = max(0, min(start, n - _SB_CELLS))
    return ids[start:start + _SB_CELLS]


def _label_chip(
    draw: "ImageDraw.ImageDraw", box: tuple[int, int, int, int], label: str
) -> None:
    """Burn a label chip into the top-left corner of a cell box. Fail-safe."""
    try:
        l, t, r, _b = box
        font = _font(13)
        text = label[:28]
        # Measure the text to size the chip.
        try:
            tb = draw.textbbox((0, 0), text, font=font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
        except Exception:  # noqa: BLE001 - older PIL: rough estimate
            tw, th = len(text) * 7, 12
        chip_w = min(r - l, tw + 12)
        chip_h = max(_SB_LABEL_BAND_PX, th + 8)
        draw.rectangle((l, t, l + chip_w, t + chip_h), fill=_SB_LABEL_BG)
        draw.text((l + 6, t + 4), text, fill=_SB_LABEL_FG, font=font)
    except Exception:  # noqa: BLE001 - label is additive; never break the stitch
        pass


def build_scene_storyboard(cells: list, *, out_path: Any) -> "Path | None":
    """Stitch a fixed 3x3 labeled storyboard board (row-major = frame order).

    ``cells`` is a list of ``(label: str|None, image_path: Path|None)`` up to 9
    items, row-major (top-left -> bottom-right). Each non-empty cell shows its
    image downsampled to the cell box with the label burned into the top-left
    corner; empty cells (missing label AND image, or an unreadable image) are left
    as the blank separator color. Uses this module's LOCAL 3x3 geometry constants.

    Returns the saved PNG ``Path``, or ``None`` on failure (fail-safe — never
    raises on ordinary input).
    """
    try:
        items = list(cells or [])[:_SB_CELLS]
        # Separator-colored canvas: the gaps between/around cells form the bars.
        board = Image.new("RGB", (_SB_CANVAS_W, _SB_CANVAS_H), _SB_SEP_COLOR)
        draw = ImageDraw.Draw(board)

        for idx in range(_SB_CELLS):
            col, row = idx % _SB_COLS, idx // _SB_COLS
            box = _sb_cell_box(col, row)
            l, t, r, b = box

            label: Optional[str] = None
            image_path: Any = None
            if idx < len(items):
                cell = items[idx]
                if isinstance(cell, (tuple, list)) and len(cell) >= 2:
                    label, image_path = cell[0], cell[1]
                elif cell is not None:
                    # Tolerate a bare image path or a bare label.
                    if isinstance(cell, (str, Path)):
                        image_path = cell
                    else:
                        label = str(cell)

            # Paint the cell background (a faint panel so empty cells read as cells).
            try:
                draw.rectangle(box, fill=_FP_ROOM_BG)
            except Exception:  # noqa: BLE001
                pass

            # Downsample + paste the image when present and readable.
            if image_path is not None:
                try:
                    with Image.open(image_path) as im:
                        tile = im.convert("RGB")
                        tile.thumbnail((r - l, b - t), Image.LANCZOS)
                        # Center the thumbnail in the cell box.
                        ox = l + ((r - l) - tile.width) // 2
                        oy = t + ((b - t) - tile.height) // 2
                        board.paste(tile, (ox, oy))
                except Exception as exc:  # noqa: BLE001 - unreadable image -> blank cell
                    logger.debug("storyboard cell image unreadable (%s): %s", image_path, exc)

            # Burn the label chip last so it sits on top of the image.
            if label:
                _label_chip(draw, box, str(label))

        out = Path(out_path)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
        except Exception:  # noqa: BLE001 - parent may already exist / be cwd
            pass
        board.save(out)
        return out
    except Exception as exc:  # noqa: BLE001 - stitch must never break the run
        logger.warning("scene storyboard stitch failed: %s", exc)
        return None


__all__ = [
    "render_frame_grounding",
    "select_storyboard_window",
    "build_scene_storyboard",
]
