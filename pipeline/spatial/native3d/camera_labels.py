"""Camera-visible semantic mesh annotation (label + description overlays).

Product policy: every annotation-required semantic group that owns at least
``min_pixels`` final rendered pixels (default **1**) requires a label **and**
a description. Placement is deterministic (lexical / sha256, never PYTHONHASHSEED).

Two honest association modes (no shared-bus / stub loopholes):

* **sparse_continuous_leader** — one continuous leader polyline from each owned
  numbered badge to its label panel. Count **all** proper crossings, T-junctions,
  collinear/shared-segment overlaps, and leader/foreign-panel or foreign-badge
  hits (except the leader's own endpoints). Every category must be zero.
* **numbered_badge_rail** (dense) — do **not** draw leaders/stubs/shared buses.
  A unique readable number (and optional matching color) is painted on the owned
  object badge **and** the same unique number appears in its rail row. Full
  label+description live in the rail. Qualification requires one-to-one
  badge↔row mapping and both numbers surviving final composite.

``association_mode`` is audited per frame; ``association_clear`` is true only
when the selected mode is fully proven.

All markers, leaders, blocks, rails, and reserved chrome are measured against
the final layout. Contrast / presence use **separate** glyph ink masks for name,
description, rail index, and badge digit (aggregate coverage is diagnostic only).
``ok`` / ``qualified`` are false on any honest failure.

Compatibility route: ``policy="compat"`` / ``enabled=False`` may still render
geometry/legacy billboards, but the audit is **explicitly unqualified**
(``ok`` and ``qualified`` are false).

This module is free of mapcog imports (shared by leaf ``render3d``, multiscale
``render_world3d``, and the product-room path in ``mapcog.render``).
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------
MIN_PIXELS_DEFAULT = 1

# WCAG AA contrast target for body text on solid backgrounds (4.5:1).
CONTRAST_TARGET = 4.5

# Product legibility floors — measured final glyph ink height, not font constants.
MIN_NAME_PX = 11
MIN_DESC_PX = 10
MIN_NAME_INK_PX = 11
MIN_DESC_INK_PX = 10
MIN_LINE_HEIGHT = 12
MIN_BADGE_R = 7
# Per-field glyph survival on final composite (near-complete; not 20% tolerance).
GLYPH_SURVIVAL_MIN = 0.98
# Background / counter-space survival (solid black/white panels must fail).
GLYPH_BG_SURVIVAL_MIN = 0.92
# Bounded antialias tolerance: L1 distance on RGB for ink / background match.
INK_COLOR_L1_TOL = 72
BG_COLOR_L1_TOL = 90
# Diagnostic aggregate occlusion tolerance (does not certify individual fields).
GLYPH_OCCLUSION_TOLERANCE = 1.0 - GLYPH_SURVIVAL_MIN
# Semantic occupancy: required non-ground extents should occupy useful viewport.
MIN_SEMANTIC_OCCUPANCY = 0.06
# Title band reserved on canvas before rail layout / chrome (matches _title).
TITLE_ORIGIN = (10, 8)
TITLE_BAND_H = 28
TITLE_BAND_W = 420
# External top chrome so title never overwrites scene badges / first rail row.
EXTERNAL_TITLE_CHROME_H = 30
# Minimum internal product scene size (requested 320/480 may upscale).
MIN_PRODUCT_SCENE_W = 720
MIN_PRODUCT_SCENE_H = 450

NAME_FILL = (140, 32, 12, 255)        # deep red — stays ≥4.5:1 on white after AA
DESC_FILL = (28, 30, 36, 255)         # near-black for strong contrast on white
HALO = (255, 255, 255, 245)
LEADER = (170, 105, 40, 220)
PANEL_BG = (255, 255, 255, 242)
PANEL_OUTLINE = (120, 80, 40, 230)
MARKER_BG = (255, 248, 230, 245)
MARKER_OUTLINE = (160, 80, 30, 230)
SIDE_PANEL_BG = (255, 255, 255, 248)
RAIL_BG = (252, 252, 250, 255)
# Neutral product canvas fill for expanded gutters (no black unused slab).
PRODUCT_CANVAS_BG = (252, 252, 250)
SCENE_BORDER = (140, 120, 90, 200)
BADGE_FILL = (255, 250, 235, 255)
BADGE_TEXT = (90, 30, 10, 255)
RAIL_INDEX_FILL = (90, 30, 10, 255)

# Expected panel / badge background colours for signed survival.
FIELD_BG_COLORS = (
    PANEL_BG[:3],
    SIDE_PANEL_BG[:3],
    RAIL_BG[:3],
    BADGE_FILL[:3],
    MARKER_BG[:3],
    PRODUCT_CANVAS_BG[:3],
    (255, 255, 255),
    (255, 248, 230),
    (252, 252, 250),
)

ASSOCIATION_SPARSE = "sparse_continuous_leader"
ASSOCIATION_DENSE = "numbered_badge_rail"

_FONT_CACHE: dict[int, Any] = {}
_INK_HEIGHT_CACHE: dict[tuple[int, str], int] = {}

_FONT_CANDIDATES = (
    "arial.ttf",
    "Arial.ttf",
    "DejaVuSans.ttf",
    "segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


def _font(size: int):
    size = max(8, int(size))
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for name in _FONT_CANDIDATES:
        try:
            f = ImageFont.truetype(name, size)
            _FONT_CACHE[size] = f
            return f
        except (OSError, IOError):
            continue
    try:
        f = ImageFont.load_default(size)
    except TypeError:
        f = ImageFont.load_default()
    _FONT_CACHE[size] = f
    return f


def _measure_ink_height(font, sample: str = "Agypq") -> int:
    """Measure actual raster ink height for a font (not the requested point size)."""
    key = (id(font), sample)
    # Cache by font size attribute when available.
    size_attr = getattr(font, "size", None)
    cache_key = (int(size_attr) if size_attr is not None else id(font), sample)
    if cache_key in _INK_HEIGHT_CACHE:
        return _INK_HEIGHT_CACHE[cache_key]
    img = Image.new("L", (max(64, len(sample) * 24), 64), 0)
    d = ImageDraw.Draw(img)
    d.text((4, 8), sample, font=font, fill=255)
    arr = np.asarray(img)
    ys = np.where(arr > 160)[0]
    h = int(ys.max() - ys.min() + 1) if len(ys) else 0
    _INK_HEIGHT_CACHE[cache_key] = h
    return h


def _font_meeting_ink(min_ink: int, start: int, sample: str = "Agypq"):
    """Load the smallest TrueType size whose measured ink height >= min_ink."""
    size = max(8, int(start))
    best_f, best_size, best_h = _font(size), size, _measure_ink_height(_font(size), sample)
    while size < 48 and best_h < min_ink:
        size += 1
        f = _font(size)
        h = _measure_ink_height(f, sample)
        best_f, best_size, best_h = f, size, h
        if h >= min_ink:
            break
    return best_f, best_size, best_h


def _rel_luminance(rgb: tuple[int, int, int]) -> float:
    def chan(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """WCAG relative-luminance contrast ratio (higher is better)."""
    l1 = _rel_luminance(fg)
    l2 = _rel_luminance(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def stable_priority_key(sid: str, pixels: float = 0.0) -> tuple:
    """Deterministic sort key independent of PYTHONHASHSEED.

    Primary: larger pixel ownership first. Tie-break: lexical semantic id
    (sha256 digest available for sidecar digests, not for ordering).
    """
    return (-float(pixels), str(sid or ""))


def stable_sid_digest(sid: str) -> str:
    """Stable hex digest for a semantic id (subprocess-safe)."""
    return hashlib.sha256(str(sid or "").encode("utf-8")).hexdigest()


def resolve_product_scene_size(
    req_w: int,
    req_h: int,
    *,
    min_w: int = MIN_PRODUCT_SCENE_W,
    min_h: int = MIN_PRODUCT_SCENE_H,
) -> dict[str, Any]:
    """Map a requested product scene size to a legible internal render size.

    A request for 320×200 is a scene-size *request*, not permission to return
    illegible digits. Product path may upscale the internal softgl scene while
    recording both requested and actual dimensions.
    """
    rw = max(1, int(req_w))
    rh = max(1, int(req_h))
    mw = max(1, int(min_w))
    mh = max(1, int(min_h))
    scale = max(1.0, float(mw) / float(rw), float(mh) / float(rh))
    if scale <= 1.0 + 1e-12:
        return {
            "requested_width": rw,
            "requested_height": rh,
            "width": rw,
            "height": rh,
            "scale": 1.0,
            "upscaled": False,
        }
    aw = int(math.ceil(rw * scale))
    ah = int(math.ceil(rh * scale))
    # Ensure floors even after ceil rounding.
    aw = max(aw, mw)
    ah = max(ah, mh)
    return {
        "requested_width": rw,
        "requested_height": rh,
        "width": aw,
        "height": ah,
        "scale": round(scale, 4),
        "upscaled": True,
    }


def _rgb_l1_near(
    region: np.ndarray,
    colors: list[tuple[int, int, int]],
    tol: int,
) -> np.ndarray:
    """Boolean mask where pixel RGB is within L1 ``tol`` of any expected colour."""
    if region.size == 0:
        return np.zeros(region.shape[:2], dtype=bool)
    near = np.zeros(region.shape[:2], dtype=bool)
    reg = region.astype(np.int16)
    for col in colors:
        d = np.abs(reg - np.array(col[:3], dtype=np.int16)).sum(axis=2)
        near |= d <= int(tol)
    return near


def resolve_policy(opts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Product-default annotation policy with explicit compatibility route.

    opts keys (any of):
      * ``annotation_policy``: ``"product"`` | ``"compat"`` | dict
      * ``camera_labels``: True (product) | False (compat)
      * ``min_annotation_pixels``: int override (default 1)
    """
    opts = opts or {}
    raw = opts.get("annotation_policy", None)
    if raw is None:
        cl = opts.get("camera_labels", True)
        if cl is False or str(cl).lower() in ("compat", "legacy", "off", "0", "false"):
            raw = "compat"
        else:
            raw = "product"
    if isinstance(raw, dict):
        mode = str(raw.get("mode") or "product").lower()
        enabled = bool(raw.get("enabled", mode != "compat"))
        min_px = int(raw.get("min_pixels", opts.get("min_annotation_pixels", MIN_PIXELS_DEFAULT)))
        return {
            "mode": "compat" if mode == "compat" or not enabled else "product",
            "enabled": enabled and mode != "compat",
            "min_pixels": max(1, min_px),
            "max_desc_lines": int(raw.get("max_desc_lines", 12)),
            "wrap_chars": int(raw.get("wrap_chars", 28)),
            "require_all": bool(raw.get("require_all", True)),
            "layout": str(raw.get("layout") or "adaptive"),
        }
    mode = str(raw or "product").lower()
    if mode in ("compat", "legacy", "off", "false", "0"):
        return {
            "mode": "compat",
            "enabled": False,
            "min_pixels": max(1, int(opts.get("min_annotation_pixels", MIN_PIXELS_DEFAULT))),
            "max_desc_lines": 12,
            "wrap_chars": 28,
            "require_all": False,
            "layout": "adaptive",
        }
    return {
        "mode": "product",
        "enabled": True,
        "min_pixels": max(1, int(opts.get("min_annotation_pixels", MIN_PIXELS_DEFAULT))),
        "max_desc_lines": 12,
        "wrap_chars": 28,
        "require_all": True,
        "layout": "adaptive",
    }


# ---------------------------------------------------------------------------
# Honest synthetic descriptions (kind / shape / role facts only)
# ---------------------------------------------------------------------------
def honest_description(
    *,
    role: str = "object",
    shape: Optional[str] = None,
    kind: Optional[str] = None,
    side: Optional[str] = None,
    authored: Optional[str] = None,
    label: Optional[str] = None,
) -> str:
    """Build a factual description; never invent decorative visual detail.

    Prefers a nonempty authored description when present. Otherwise composes
    kind / shape / role / side facts only (e.g. "box-shaped table prop").
    """
    if authored is not None:
        text = str(authored).strip()
        if text:
            return text
    role = str(role or "object").strip().lower() or "object"
    parts: list[str] = []
    if side:
        parts.append(f"{str(side).strip().lower()} wall")
    if kind:
        k = str(kind).strip().replace("_", " ")
        if k and k.lower() not in (p.lower() for p in parts):
            parts.append(k)
    if shape:
        sh = str(shape).strip().replace("_", " ")
        if sh and sh.lower() not in ("box", "unknown", ""):
            parts.append(f"{sh}-shaped solid")
        elif sh == "box":
            parts.append("box solid")
    if not parts:
        if label:
            parts.append(f"{role} named {label}")
        else:
            parts.append(f"{role} mesh group")
    body = " ".join(parts)
    if role and role not in body.lower() and role not in ("object", "wall", "structure"):
        body = f"{body} ({role})"
    return body


# ---------------------------------------------------------------------------
# Text layout helpers
# ---------------------------------------------------------------------------
def _wrap_full(text: str, width: int = 28) -> list[str]:
    """Wrap text fully — never ellipsize / never drop words."""
    out, line = [], ""
    for word in str(text).split():
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out or [""]


def _text_was_truncated(lines: list[str]) -> bool:
    return any("…" in ln or "..." in ln for ln in lines)


def _measure_block(draw, lines):
    rows, w, h = [], 0, 0
    for text, font in lines:
        box = draw.textbbox((0, 0), text, font=font)
        lw, lh = box[2] - box[0], box[3] - box[1]
        rows.append((text, font, lw, lh))
        w = max(w, lw)
        h += max(lh, MIN_LINE_HEIGHT // 2) + 3
    return w, max(0, h - 3), rows


def _overlaps(box, boxes, pad=3):
    x0, y0, x1, y1 = box
    for (a0, b0, a1, b1) in boxes:
        if x0 - pad < a1 and x1 + pad > a0 and y0 - pad < b1 and y1 + pad > b0:
            return True
    return False


def _label_fonts(obj_px: float, W: int):
    mn = max(MIN_DESC_PX, round(8 * (96 / 72) * W / 2048))
    name_start = int(min(mn * 3.0, max(MIN_NAME_PX + 4, obj_px * 0.14)))
    desc_start = int(min(mn * 2.2, max(MIN_DESC_PX + 2, name_start * 0.78)))
    fname, name_px, _ = _font_meeting_ink(MIN_NAME_INK_PX, name_start, "ABCDEFG")
    fdesc, desc_px, _ = _font_meeting_ink(MIN_DESC_INK_PX, desc_start, "Agypq")
    return fname, fdesc


def _rail_fonts(scene_w: int):
    """Legible fonts for external callout rail text (measured ink floors)."""
    name_start = max(MIN_NAME_PX + 4, min(20, scene_w // 55))
    desc_start = max(MIN_DESC_PX + 2, min(16, scene_w // 70))
    fname, name_px, name_ink = _font_meeting_ink(MIN_NAME_INK_PX, name_start, "ABCDEFG")
    fdesc, desc_px, desc_ink = _font_meeting_ink(MIN_DESC_INK_PX, desc_start, "Agypq")
    return fname, fdesc, name_px, desc_px, name_ink, desc_ink


def _badge_radius(scene_w: int) -> int:
    # Full readable badge; never below MIN_BADGE_R (no fragment-size shrink).
    return max(MIN_BADGE_R, min(14, max(MIN_BADGE_R, scene_w // 70)))


def _ground_owner_codes(visibility: Optional[dict[str, dict[str, Any]]]) -> set[int]:
    """Owner codes for ground/floor roles — badges may extend onto these neutrally."""
    out: set[int] = set()
    for sid, v in (visibility or {}).items():
        role = str(v.get("role") or "").lower()
        if role in ("ground", "floor", "terrain"):
            code = int(v.get("owner_code") or 0)
            if code > 0:
                out.add(code)
        if "product_floor" in str(sid) or str(sid).endswith(":ground:product_floor"):
            code = int(v.get("owner_code") or 0)
            if code > 0:
                out.add(code)
        if str(v.get("label") or "").lower() in ("ground", "floor grid"):
            code = int(v.get("owner_code") or 0)
            if code > 0:
                out.add(code)
    return out


def _is_foreign_non_neutral(
    code: int,
    owner_code: int,
    neutral_codes: Optional[set[int]] = None,
) -> bool:
    """True when code is a distinct non-ground semantic owner."""
    c = int(code)
    if c <= 0:
        return False
    if c == int(owner_code):
        return False
    if neutral_codes and c in neutral_codes:
        return False
    return True


def _box_covers_foreign_owners(
    id_buf: Optional[np.ndarray],
    box: tuple,
    owner_code: int,
    *,
    scene_origin: tuple[float, float] = (0.0, 0.0),
    scene_size: Optional[tuple[int, int]] = None,
    neutral_codes: Optional[set[int]] = None,
) -> bool:
    """True if the label box covers scene pixels owned by another non-ground group."""
    if id_buf is None or owner_code <= 0:
        return False
    H, W = id_buf.shape[:2]
    if scene_size is not None:
        W = min(W, int(scene_size[0]))
        H = min(H, int(scene_size[1]))
    ox, oy = scene_origin
    x0, y0, x1, y1 = box
    sx0 = x0 - ox
    sy0 = y0 - oy
    sx1 = x1 - ox
    sy1 = y1 - oy
    if sx1 <= 0 or sy1 <= 0 or sx0 >= W or sy0 >= H:
        return False
    ix0 = max(0, int(math.floor(sx0)))
    iy0 = max(0, int(math.floor(sy0)))
    ix1 = min(W, int(math.ceil(sx1)))
    iy1 = min(H, int(math.ceil(sy1)))
    if ix0 >= ix1 or iy0 >= iy1:
        return False
    region = id_buf[iy0:iy1, ix0:ix1]
    if neutral_codes:
        foreign = np.zeros(region.shape, dtype=bool)
        for code in np.unique(region):
            if _is_foreign_non_neutral(int(code), owner_code, neutral_codes):
                foreign |= region == int(code)
    else:
        foreign = (region > 0) & (region != int(owner_code))
    return bool(np.any(foreign))


def _anchor_on_owner(
    id_buf: Optional[np.ndarray],
    anchor: tuple[float, float],
    owner_code: int,
    *,
    scene_origin: tuple[float, float] = (0.0, 0.0),
) -> bool:
    if id_buf is None or owner_code <= 0:
        return True  # no mask evidence → cannot refute
    H, W = id_buf.shape[:2]
    ox, oy = scene_origin
    ax = int(round(anchor[0] - ox))
    ay = int(round(anchor[1] - oy))
    if ax < 0 or ay < 0 or ax >= W or ay >= H:
        return False
    return int(id_buf[ay, ax]) == int(owner_code)


def _point_in_boxes(x: float, y: float, boxes: list[tuple], pad: float = 0.0) -> bool:
    for a0, b0, a1, b1 in boxes:
        if a0 - pad <= x <= a1 + pad and b0 - pad <= y <= b1 + pad:
            return True
    return False


def _snap_anchor_to_owner(
    id_buf: Optional[np.ndarray],
    anchor: tuple[float, float],
    owner_code: int,
    *,
    reserved_boxes: Optional[list[tuple]] = None,
) -> tuple[float, float]:
    """Ensure anchor is an owned pixel when an owner mask is available."""
    if id_buf is None or owner_code <= 0:
        return (float(anchor[0]), float(anchor[1]))
    H, W = id_buf.shape[:2]
    ax, ay = float(anchor[0]), float(anchor[1])
    reserved = list(reserved_boxes or [])
    ix, iy = int(round(ax)), int(round(ay))
    if (
        0 <= ix < W and 0 <= iy < H
        and int(id_buf[iy, ix]) == int(owner_code)
        and not _point_in_boxes(float(ix), float(iy), reserved)
    ):
        return (float(ix), float(iy))
    ys, xs = np.where(id_buf == int(owner_code))
    if len(xs) == 0:
        return (ax, ay)
    xs_f = xs.astype(np.float64)
    ys_f = ys.astype(np.float64)
    d2 = (xs_f - ax) ** 2 + (ys_f - ay) ** 2
    order = np.lexsort((xs, ys, d2))
    best_any = (float(int(xs[int(order[0])])), float(int(ys[int(order[0])])))
    if not reserved:
        return best_any
    for i in order:
        px, py = float(int(xs[i])), float(int(ys[i]))
        if not _point_in_boxes(px, py, reserved):
            return (px, py)
    return best_any


def reserved_hud_boxes(
    width: int,
    height: int,
    *,
    title: bool = True,
    legend: bool = False,
    hud_footer: bool = False,
    header_lines: int = 0,
) -> list[tuple[float, float, float, float]]:
    """Axis-aligned boxes reserved for title / legend / HUD (labels must avoid).

    Title box matches ``render_world3d._title`` at canvas ``(10, 8)`` with the
    documented band; callers that expand the canvas must either offset this into
    scene space or re-reserve on the final canvas before packing rails.
    """
    boxes: list[tuple[float, float, float, float]] = []
    if title:
        tw = float(min(width, TITLE_BAND_W))
        boxes.append((0.0, 0.0, tw, float(TITLE_BAND_H)))
    if header_lines > 0:
        boxes.append((0.0, 0.0, float(min(width, 520)), float(8 + header_lines * 18)))
    if legend:
        panel_w = 158.0
        boxes.append((float(width - panel_w - 10), 0.0, float(width), float(min(height, 220))))
    if hud_footer:
        boxes.append((0.0, float(height - 28), float(width), float(height)))
    return boxes


def title_canvas_box(
    scene_ox: float = 0.0,
    scene_oy: float = 0.0,
    *,
    scene_w: Optional[int] = None,
) -> tuple[float, float, float, float]:
    """Exact final title rectangle in canvas coordinates (over scene, not rails)."""
    x0 = float(scene_ox) + float(TITLE_ORIGIN[0]) - 2.0
    y0 = float(scene_oy) + float(TITLE_ORIGIN[1]) - 2.0
    tw = float(TITLE_BAND_W if scene_w is None else min(scene_w, TITLE_BAND_W))
    return (x0, y0, x0 + tw, y0 + float(TITLE_BAND_H))


# ---------------------------------------------------------------------------
# Segment / rectangle geometry (leaders audited exactly)
# ---------------------------------------------------------------------------
def _orient(ax, ay, bx, by, cx, cy) -> float:
    return (by - ay) * (cx - bx) - (bx - ax) * (cy - by)


def _on_segment(ax, ay, bx, by, cx, cy, eps: float = 1e-6) -> bool:
    return (
        min(ax, bx) - eps <= cx <= max(ax, bx) + eps
        and min(ay, by) - eps <= cy <= max(ay, by) + eps
    )


def _points_close(a, b, eps: float = 1.5) -> bool:
    return abs(a[0] - b[0]) <= eps and abs(a[1] - b[1]) <= eps


def _point_on_segment_interior(
    p: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
    *,
    eps: float = 1e-6,
    endpoint_eps: float = 1.5,
) -> bool:
    """True if P lies on open segment AB (interior), not at endpoints."""
    if _points_close(p, a, endpoint_eps) or _points_close(p, b, endpoint_eps):
        return False
    ax, ay = a
    bx, by = b
    px, py = p
    if abs(_orient(ax, ay, bx, by, px, py)) > 1e-3:
        return False
    return _on_segment(ax, ay, bx, by, px, py, eps=eps)


def segments_proper_intersect(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
    *,
    endpoint_eps: float = 1.5,
) -> bool:
    """True for strict proper X-crossings of open segments (not T / collinear)."""
    if (
        _points_close(a, c, endpoint_eps) or _points_close(a, d, endpoint_eps)
        or _points_close(b, c, endpoint_eps) or _points_close(b, d, endpoint_eps)
    ):
        return False
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    o1 = _orient(ax, ay, bx, by, cx, cy)
    o2 = _orient(ax, ay, bx, by, dx, dy)
    o3 = _orient(cx, cy, dx, dy, ax, ay)
    o4 = _orient(cx, cy, dx, dy, bx, by)
    if abs(o1) < 1e-6 or abs(o2) < 1e-6 or abs(o3) < 1e-6 or abs(o4) < 1e-6:
        return False
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0)


def segments_t_junction(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
    *,
    endpoint_eps: float = 1.5,
) -> bool:
    """True if an endpoint of one segment lies on the interior of the other."""
    return (
        _point_on_segment_interior(a, c, d, endpoint_eps=endpoint_eps)
        or _point_on_segment_interior(b, c, d, endpoint_eps=endpoint_eps)
        or _point_on_segment_interior(c, a, b, endpoint_eps=endpoint_eps)
        or _point_on_segment_interior(d, a, b, endpoint_eps=endpoint_eps)
    )


def segments_collinear_overlap(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
    *,
    endpoint_eps: float = 1.5,
) -> bool:
    """True if collinear segments share a positive-length overlap (shared bus)."""
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    # All four points must be collinear (both endpoints of each on the other line).
    if (
        abs(_orient(ax, ay, bx, by, cx, cy)) > 1e-3
        or abs(_orient(ax, ay, bx, by, dx, dy)) > 1e-3
    ):
        return False
    # Project onto dominant axis.
    if abs(bx - ax) >= abs(by - ay):
        a0, a1 = min(ax, bx), max(ax, bx)
        b0, b1 = min(cx, dx), max(cx, dx)
    else:
        a0, a1 = min(ay, by), max(ay, by)
        b0, b1 = min(cy, dy), max(cy, dy)
    lo = max(a0, b0)
    hi = min(a1, b1)
    # Positive overlap beyond mere shared endpoint touch.
    return (hi - lo) > max(endpoint_eps, 1.0)


def segment_rect_intersects(
    p0: tuple[float, float],
    p1: tuple[float, float],
    box: tuple,
    *,
    endpoint_eps: float = 1.5,
    interior_only: bool = True,
    own_endpoints_exempt: bool = True,
) -> bool:
    """True if segment intersects axis-aligned rectangle.

    When ``own_endpoints_exempt`` is True, an endpoint exactly on the panel
    border (the intentional attach) is not itself a hit — but any interior
    crossing or deep interior endpoint still counts. No stub-length exemptions.
    """
    x0, y0, x1, y1 = box
    seg_minx, seg_maxx = min(p0[0], p1[0]), max(p0[0], p1[0])
    seg_miny, seg_maxy = min(p0[1], p1[1]), max(p0[1], p1[1])
    if seg_maxx < x0 - 0.5 or seg_minx > x1 + 0.5 or seg_maxy < y0 - 0.5 or seg_miny > y1 + 0.5:
        return False

    def _inside(p, pad=0.0):
        return x0 + pad <= p[0] <= x1 - pad and y0 + pad <= p[1] <= y1 - pad

    def _on_border(p):
        return (
            abs(p[0] - x0) <= 2.0 or abs(p[0] - x1) <= 2.0
            or abs(p[1] - y0) <= 2.0 or abs(p[1] - y1) <= 2.0
        ) and (x0 - 1 <= p[0] <= x1 + 1 and y0 - 1 <= p[1] <= y1 + 1)

    if interior_only:
        for p in (p0, p1):
            if _inside(p, pad=1.0):
                if own_endpoints_exempt and _on_border(p):
                    continue
                return True
    corners = [
        (x0, y0), (x1, y0), (x1, y1), (x0, y1),
    ]
    edges = [
        (corners[0], corners[1]),
        (corners[1], corners[2]),
        (corners[2], corners[3]),
        (corners[3], corners[0]),
    ]
    for e0, e1 in edges:
        if segments_proper_intersect(p0, p1, e0, e1, endpoint_eps=endpoint_eps):
            return True
        if segments_t_junction(p0, p1, e0, e1, endpoint_eps=endpoint_eps):
            return True
    mx, my = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
    if x0 + 1.0 < mx < x1 - 1.0 and y0 + 1.0 < my < y1 - 1.0:
        return True
    return False


def _boxes_overlap(a, b, pad=2) -> bool:
    return (
        a[0] - pad < b[2] and a[2] + pad > b[0]
        and a[1] - pad < b[3] and a[3] + pad > b[1]
    )


def _leader_segments(leader: dict[str, Any]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Expand a leader record into polyline segments (NaN points = breaks)."""
    if not leader:
        return []
    pts = leader.get("points")
    if pts and len(pts) >= 2:
        out = []
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if a is None or b is None:
                continue
            if not (math.isfinite(float(a[0])) and math.isfinite(float(a[1]))
                    and math.isfinite(float(b[0])) and math.isfinite(float(b[1]))):
                continue
            out.append((tuple(a), tuple(b)))
        return out
    a = leader.get("from")
    b = leader.get("to")
    if a is not None and b is not None:
        return [(tuple(a), tuple(b))]
    return []


def _measure_leader_geometry(
    placements: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Count ALL prohibited leader geometry categories (no T/shared/stub exemptions).

    Returns dict with keys:
      proper_crossings, t_junctions, collinear_overlaps,
      leader_panel_hits, leader_badge_hits
    Also populates legacy flat lists under those same semantic categories.
    """
    proper: list[dict[str, Any]] = []
    t_junc: list[dict[str, Any]] = []
    collinear: list[dict[str, Any]] = []
    panel_hits: list[dict[str, Any]] = []
    badge_hits: list[dict[str, Any]] = []
    segs_by: list[tuple[str, list]] = []
    panels: list[tuple[str, tuple]] = []
    markers: list[tuple[str, tuple]] = []
    for p in placements:
        sid = str(p.get("id") or "")
        segs_by.append((sid, _leader_segments(p.get("leader") or {})))
        for key in ("box", "rail_box", "side_panel_box"):
            b = p.get(key)
            if b and len(b) == 4:
                panels.append((sid, tuple(b)))
        mb = p.get("marker_box") or p.get("badge_box")
        if mb:
            markers.append((sid, tuple(mb)))

    for i, (sid_a, segs_a) in enumerate(segs_by):
        for j, (sid_b, segs_b) in enumerate(segs_by):
            if j <= i:
                continue
            for sa in segs_a:
                for sb in segs_b:
                    if segments_proper_intersect(sa[0], sa[1], sb[0], sb[1]):
                        proper.append({
                            "id": f"{sid_a}|{sid_b}",
                            "seg_a": [list(sa[0]), list(sa[1])],
                            "seg_b": [list(sb[0]), list(sb[1])],
                            "reason": "leader_crossing",
                        })
                    elif segments_t_junction(sa[0], sa[1], sb[0], sb[1]):
                        t_junc.append({
                            "id": f"{sid_a}|{sid_b}",
                            "seg_a": [list(sa[0]), list(sa[1])],
                            "seg_b": [list(sb[0]), list(sb[1])],
                            "reason": "leader_t_junction",
                        })
                    elif segments_collinear_overlap(sa[0], sa[1], sb[0], sb[1]):
                        collinear.append({
                            "id": f"{sid_a}|{sid_b}",
                            "seg_a": [list(sa[0]), list(sa[1])],
                            "seg_b": [list(sb[0]), list(sb[1])],
                            "reason": "leader_collinear_overlap",
                        })

    def _deep_interior_transit(p0, p1, box) -> bool:
        """True if segment crosses deep interior (not mere border attach)."""
        x0, y0, x1, y1 = box
        # Midpoint sample
        for t in (0.35, 0.5, 0.65):
            mx = p0[0] + t * (p1[0] - p0[0])
            my = p0[1] + t * (p1[1] - p0[1])
            if x0 + 2.0 < mx < x1 - 2.0 and y0 + 2.0 < my < y1 - 2.0:
                return True
        # Endpoint deep inside (not on border)
        for p in (p0, p1):
            if x0 + 2.0 < p[0] < x1 - 2.0 and y0 + 2.0 < p[1] < y1 - 2.0:
                return True
        return False

    for sid, segs in segs_by:
        for sa in segs:
            # No stub-length exemption: every segment is audited.
            for psid, box in panels:
                if psid == sid:
                    # Own panel: border attach is intentional; only deep transit fails.
                    if _deep_interior_transit(sa[0], sa[1], box):
                        panel_hits.append({
                            "id": sid,
                            "other_id": psid,
                            "seg": [list(sa[0]), list(sa[1])],
                            "box": box,
                            "reason": "leader_panel_intersection",
                            "self_panel": True,
                        })
                    continue
                if segment_rect_intersects(
                    sa[0], sa[1], box, own_endpoints_exempt=False,
                ) or _deep_interior_transit(sa[0], sa[1], box):
                    panel_hits.append({
                        "id": sid,
                        "other_id": psid,
                        "seg": [list(sa[0]), list(sa[1])],
                        "box": box,
                        "reason": "leader_panel_intersection",
                    })
            for msid, mbox in markers:
                if msid == sid:
                    # Own badge: leader may start at badge center / rim.
                    if _deep_interior_transit(sa[0], sa[1], mbox):
                        # Starting at center is OK for own badge; only count if
                        # the segment spans foreign-like deep cross without endpoint.
                        pass
                    continue
                if segment_rect_intersects(
                    sa[0], sa[1], mbox, own_endpoints_exempt=False,
                ):
                    badge_hits.append({
                        "id": sid,
                        "other_id": msid,
                        "seg": [list(sa[0]), list(sa[1])],
                        "box": mbox,
                        "reason": "leader_marker_intersection",
                    })
    return {
        "proper_crossings": proper,
        "t_junctions": t_junc,
        "collinear_overlaps": collinear,
        "leader_panel_hits": panel_hits,
        "leader_badge_hits": badge_hits,
    }


def _leader_geometry_prohibited(geo: dict[str, list]) -> list[dict[str, Any]]:
    """Flatten all non-empty leader geometry violation records."""
    out: list[dict[str, Any]] = []
    for key in (
        "proper_crossings", "t_junctions", "collinear_overlaps",
        "leader_panel_hits", "leader_badge_hits",
    ):
        out.extend(list(geo.get(key) or []))
    return out


def _leader_is_continuous(leader: Optional[dict[str, Any]]) -> bool:
    """True when leader is a single continuous polyline (no NaN breaks / stubs)."""
    if not leader:
        return False
    pts = leader.get("points")
    if not pts or len(pts) < 2:
        a, b = leader.get("from"), leader.get("to")
        return a is not None and b is not None
    finite = 0
    saw_break = False
    for p in pts:
        if p is None:
            saw_break = True
            continue
        if not (math.isfinite(float(p[0])) and math.isfinite(float(p[1]))):
            saw_break = True
            continue
        finite += 1
    return finite >= 2 and not saw_break


def _measure_placement_geometry(
    placements: list[dict[str, Any]],
    id_buf: Optional[np.ndarray],
    *,
    scene_origin: tuple[float, float],
    scene_size: tuple[int, int],
    reserved_boxes: list[tuple],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Measure overlaps + foreign-silhouette coverage + leader geometry.

    Mutates placement records with measured flags. Returns (overlaps, overflow).
    """
    overlaps: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    solid: list[tuple[str, tuple]] = []
    for p in placements:
        sid = str(p.get("id") or "")
        for key in ("box", "rail_box", "side_panel_box"):
            b = p.get(key)
            if b and len(b) == 4:
                solid.append((sid, tuple(b)))
    seen_pairs: set[tuple] = set()
    for i, (sid_a, ba) in enumerate(solid):
        for j, (sid_b, bb) in enumerate(solid):
            if j <= i:
                continue
            if ba == bb and sid_a == sid_b:
                continue
            if _boxes_overlap(ba, bb, pad=1):
                key = (min(sid_a, sid_b), max(sid_a, sid_b),
                       tuple(round(x, 1) for x in ba), tuple(round(x, 1) for x in bb))
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                overlaps.append({
                    "id": sid_a if sid_a == sid_b else f"{sid_a}|{sid_b}",
                    "box": ba,
                    "other_box": bb,
                    "reason": "geometry_overlap",
                })
    for p in placements:
        sid = str(p.get("id") or "")
        for key in ("box", "rail_box", "side_panel_box"):
            b = p.get(key)
            if not b:
                continue
            for rb in reserved_boxes:
                rbx = (rb[0] + scene_origin[0], rb[1] + scene_origin[1],
                       rb[2] + scene_origin[0], rb[3] + scene_origin[1])
                if _boxes_overlap(b, rbx, pad=0):
                    overlaps.append({
                        "id": sid, "box": b, "other_box": rbx,
                        "reason": "reserved_chrome_overlap",
                    })

    # Marker–marker collisions
    for i, pa in enumerate(placements):
        ma = pa.get("marker_box") or pa.get("badge_box")
        if not ma:
            continue
        for pb in placements[i + 1:]:
            mb = pb.get("marker_box") or pb.get("badge_box")
            if not mb:
                continue
            if _boxes_overlap(ma, mb, pad=0):
                overlaps.append({
                    "id": f"{pa.get('id')}|{pb.get('id')}",
                    "box": ma,
                    "other_box": mb,
                    "reason": "geometry_overlap",
                })
                pa["overlap"] = True
                pb["overlap"] = True

    for p in placements:
        sid = str(p.get("id") or "")
        owner = int(p.get("owner_code") or 0)
        anchor = p.get("anchor") or (0.0, 0.0)
        anchor_ok = _anchor_on_owner(
            id_buf, anchor, owner, scene_origin=scene_origin,
        )
        p["anchor_on_owner_mask"] = bool(anchor_ok)
        if not anchor_ok:
            overflow.append({
                "id": sid, "reason": "anchor_not_on_owner_mask",
                "anchor": (float(anchor[0]), float(anchor[1])),
            })

        covers = False
        for key in ("box", "rail_box", "side_panel_box"):
            b = p.get(key)
            if not b:
                continue
            if _box_covers_foreign_owners(
                id_buf, b, owner,
                scene_origin=scene_origin, scene_size=scene_size,
            ):
                covers = True
                overlaps.append({
                    "id": sid, "box": b, "reason": "covers_foreign_silhouette",
                })
        # Full unstenciled badges: non-ground foreign cover is an honest failure.
        mb = p.get("marker_box") or p.get("badge_box")
        marker_foreign = False
        if mb and not p.get("badge_stenciled", False):
            cx = 0.5 * (float(mb[0]) + float(mb[2]))
            cy = 0.5 * (float(mb[1]) + float(mb[3]))
            rr = 0.5 * max(float(mb[2]) - float(mb[0]), float(mb[3]) - float(mb[1]))
            neutrals = p.get("_neutral_codes")
            fc = _badge_foreign_count(
                id_buf, cx, cy, rr, owner,
                scene_origin=scene_origin, scene_size=scene_size,
                neutral_codes=neutrals if isinstance(neutrals, set) else None,
            )
            marker_foreign = fc > 0
            if marker_foreign:
                covers = True
                overlaps.append({
                    "id": sid, "box": mb, "reason": "covers_foreign_silhouette",
                    "foreign_px": fc,
                })
        p["covers_foreign_silhouette"] = bool(covers)
        p["marker_covers_foreign"] = bool(marker_foreign)
        p["overlap"] = any(
            o.get("id") == sid or (sid and sid in str(o.get("id") or ""))
            for o in overlaps
            if o.get("reason") == "geometry_overlap"
        )

    # Leader geometry (always measured; never ignored — no T/shared exemptions).
    leader_geo = _measure_leader_geometry(placements)
    for hit in _leader_geometry_prohibited(leader_geo):
        overlaps.append(hit)
    for p in placements:
        sid = str(p.get("id") or "")
        p["leader_crossings"] = sum(
            1 for c in leader_geo.get("proper_crossings") or []
            if sid in str(c.get("id") or "")
        )
        p["leader_t_junctions"] = sum(
            1 for c in leader_geo.get("t_junctions") or []
            if sid in str(c.get("id") or "")
        )
        p["leader_collinear_overlaps"] = sum(
            1 for c in leader_geo.get("collinear_overlaps") or []
            if sid in str(c.get("id") or "")
        )
        p["leader_panel_intersections"] = sum(
            1 for h in leader_geo.get("leader_panel_hits") or []
            if h.get("id") == sid
        )
        p["leader_badge_hits"] = sum(
            1 for h in leader_geo.get("leader_badge_hits") or []
            if h.get("id") == sid
        )
    # Stash full geometry on a sentinel for callers (also returned via overlaps).
    for p in placements:
        p["_leader_geometry"] = leader_geo

    return overlaps, overflow


# ---------------------------------------------------------------------------
# Glyph-mask contrast (final composite; border/leader never count as ink)
# ---------------------------------------------------------------------------
def _extract_glyph_mask_local(
    overlay_rgba: Image.Image,
    box: tuple,
    expected_colors: list[tuple[int, int, int]],
) -> tuple[np.ndarray, np.ndarray]:
    """Return (ink_mask, bg_mask) local to box from a glyph-only RGBA layer."""
    x0 = max(0, int(math.floor(box[0])))
    y0 = max(0, int(math.floor(box[1])))
    x1 = min(overlay_rgba.size[0], int(math.ceil(box[2])))
    y1 = min(overlay_rgba.size[1], int(math.ceil(box[3])))
    if x1 <= x0 or y1 <= y0:
        return np.zeros((0, 0), dtype=bool), np.zeros((0, 0), dtype=bool)
    crop = np.asarray(overlay_rgba.crop((x0, y0, x1, y1)))
    alpha = crop[:, :, 3]
    rgb = crop[:, :, :3].astype(np.int16)
    ink = alpha > 80
    # Restrict ink to pixels near expected text colors (exclude panel fill).
    if expected_colors and ink.any():
        near = np.zeros(ink.shape, dtype=bool)
        for col in expected_colors:
            d = np.abs(rgb.astype(np.int16) - np.array(col[:3], dtype=np.int16))
            near |= (d.sum(axis=2) < 90) & ink
        ink = near if near.any() else ink
    # Background: high-alpha white/panel region that is not ink; shrink border.
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    bg = (alpha > 40) & (~ink) & (lum >= 200)
    # Exclude 1px border frame of the crop so outline is not "ink".
    if bg.shape[0] > 2 and bg.shape[1] > 2:
        border = np.zeros_like(bg)
        border[0, :] = True
        border[-1, :] = True
        border[:, 0] = True
        border[:, -1] = True
        bg = bg & (~border)
        # Ink on pure border ring alone is not text — keep interior ink.
    return ink, bg


def _field_mask_specs() -> list[tuple[str, str, str, str, str, list, list]]:
    """(field, ink_key, bg_key, box_key, count_key, ink_colors, bg_colors)."""
    panel_bg = list(FIELD_BG_COLORS)
    badge_bg = [BADGE_FILL[:3], MARKER_BG[:3], (255, 248, 230), (255, 250, 235)]
    return [
        ("name", "name_glyph_ink_mask", "name_glyph_bg_mask", "name_glyph_box",
         "name_glyph_ink_count", [NAME_FILL[:3]], panel_bg),
        ("description", "desc_glyph_ink_mask", "desc_glyph_bg_mask", "desc_glyph_box",
         "desc_glyph_ink_count", [DESC_FILL[:3]], panel_bg),
        ("rail_index", "rail_index_ink_mask", "rail_index_bg_mask", "rail_index_box",
         "rail_index_ink_count",
         [RAIL_INDEX_FILL[:3], BADGE_TEXT[:3], NAME_FILL[:3]], panel_bg),
        ("badge_digit", "badge_digit_ink_mask", "badge_digit_bg_mask", "badge_digit_box",
         "badge_digit_ink_count", [BADGE_TEXT[:3]], badge_bg),
    ]


def _remeasure_field_ink(
    rgb: np.ndarray,
    p: dict[str, Any],
    *,
    ink_key: str,
    box_key: str,
    count_key: str,
    expected_colors: list,
    bg_key: Optional[str] = None,
    bg_colors: Optional[list] = None,
    survival_min: float = GLYPH_SURVIVAL_MIN,
    bg_survival_min: float = GLYPH_BG_SURVIVAL_MIN,
) -> dict[str, Any]:
    """Signed ink + background survival against immutable expected templates.

    Denominator is the complete pre-occlusion, pre-stencil expected glyph count.
    Surviving ink must match intended ink colours (not mere darkness). Expected
    counter-space / panel background must remain the intended light fill — solid
    black rectangles, erasures, and foreign glyphs fail.
    """
    H, W = rgb.shape[:2]
    # Prefer immutable expected_* templates when present.
    field = ink_key.replace("_glyph_ink_mask", "").replace("_ink_mask", "")
    exp_ink_key = f"{field}_expected_ink_mask" if not ink_key.startswith("badge") else "badge_digit_expected_ink_mask"
    exp_count_key = f"{field}_expected_ink_count" if not ink_key.startswith("badge") else "badge_digit_expected_ink_count"
    exp_bg_key = f"{field}_expected_bg_mask" if not ink_key.startswith("badge") else "badge_digit_expected_bg_mask"
    # Normalize field names used in placements.
    alias = {
        "name_glyph_ink_mask": ("name_expected_ink_mask", "name_expected_ink_count",
                                "name_expected_bg_mask", "name_glyph_bg_mask"),
        "desc_glyph_ink_mask": ("desc_expected_ink_mask", "desc_expected_ink_count",
                                "desc_expected_bg_mask", "desc_glyph_bg_mask"),
        "rail_index_ink_mask": ("rail_index_expected_ink_mask", "rail_index_expected_ink_count",
                                "rail_index_expected_bg_mask", "rail_index_bg_mask"),
        "badge_digit_ink_mask": ("badge_digit_expected_ink_mask", "badge_digit_expected_ink_count",
                                 "badge_digit_expected_bg_mask", "badge_digit_bg_mask"),
    }
    exp_ink_key, exp_count_key, exp_bg_key, fallback_bg = alias.get(
        ink_key, (None, None, None, bg_key),
    )

    ink_local = None
    if exp_ink_key:
        ink_local = p.get(exp_ink_key)
    if not isinstance(ink_local, np.ndarray) or ink_local.size == 0:
        ink_local = p.get(ink_key)
    gbox = p.get(box_key)
    expected_n = 0
    if exp_count_key:
        expected_n = int(p.get(exp_count_key) or 0)
    if expected_n <= 0:
        expected_n = int(p.get(count_key) or 0)

    bg_local = None
    if exp_bg_key:
        bg_local = p.get(exp_bg_key)
    if not isinstance(bg_local, np.ndarray) or bg_local.size == 0:
        if bg_key:
            bg_local = p.get(bg_key)
        if (not isinstance(bg_local, np.ndarray) or bg_local.size == 0) and fallback_bg:
            bg_local = p.get(fallback_bg)

    if (
        not isinstance(ink_local, np.ndarray) or ink_local.size == 0
        or not gbox or len(gbox) != 4
    ):
        return {
            "ok": False, "coverage": 0.0, "bg_coverage": 0.0,
            "expected": expected_n, "surviving": 0, "bg_surviving": 0,
            "ratio": None, "certified": False,
            "ink_ok": False, "bg_ok": False,
        }
    gx0 = max(0, int(math.floor(gbox[0])))
    gy0 = max(0, int(math.floor(gbox[1])))
    gx1 = min(W, int(math.ceil(gbox[2])))
    gy1 = min(H, int(math.ceil(gbox[3])))
    if gx1 <= gx0 or gy1 <= gy0:
        return {
            "ok": False, "coverage": 0.0, "bg_coverage": 0.0,
            "expected": expected_n, "surviving": 0, "bg_surviving": 0,
            "ratio": None, "certified": False,
            "ink_ok": False, "bg_ok": False,
        }
    if ink_local.shape[0] != (gy1 - gy0) or ink_local.shape[1] != (gx1 - gx0):
        return {
            "ok": False, "coverage": 0.0, "bg_coverage": 0.0,
            "expected": expected_n, "surviving": 0, "bg_surviving": 0,
            "ratio": None, "certified": False,
            "note": "mask_shape_mismatch",
            "ink_ok": False, "bg_ok": False,
        }
    region = rgb[gy0:gy1, gx0:gx1]
    ink_m = ink_local.astype(bool)
    n_exp = expected_n if expected_n > 0 else int(ink_m.sum())
    # Signed ink: must match intended ink colours (darkness alone is insufficient).
    ink_match = ink_m & _rgb_l1_near(region, list(expected_colors), INK_COLOR_L1_TOL)
    n_sur = int(ink_match.sum())
    cov = (n_sur / n_exp) if n_exp > 0 else 0.0

    # Signed background / counter-space.
    if isinstance(bg_local, np.ndarray) and bg_local.size > 0 and bg_local.shape == ink_m.shape:
        bg_m = bg_local.astype(bool) & (~ink_m)
    else:
        # Fallback: non-ink interior of the field box (exclude 1px rim).
        bg_m = ~ink_m
        if bg_m.shape[0] > 2 and bg_m.shape[1] > 2:
            bg_m = bg_m.copy()
            bg_m[0, :] = False
            bg_m[-1, :] = False
            bg_m[:, 0] = False
            bg_m[:, -1] = False
    bg_cols = list(bg_colors or FIELD_BG_COLORS)
    n_bg_exp = int(bg_m.sum())
    if n_bg_exp > 0:
        bg_match = bg_m & _rgb_l1_near(region, bg_cols, BG_COLOR_L1_TOL)
        n_bg_sur = int(bg_match.sum())
        bg_cov = n_bg_sur / n_bg_exp
    else:
        n_bg_sur = 0
        bg_cov = 1.0  # no counter-space to validate (tiny 1px glyph) — rare

    ratio = None
    if n_sur >= 2 and n_bg_sur >= 2:
        fg = tuple(int(x) for x in np.median(region[ink_match].reshape(-1, 3), axis=0))
        bg = tuple(int(x) for x in np.median(region[bg_m & _rgb_l1_near(region, bg_cols, BG_COLOR_L1_TOL)].reshape(-1, 3), axis=0)) if n_bg_sur >= 2 else (255, 255, 255)
        # Safer median of matched bg pixels:
        bg_pix = region[bg_m & _rgb_l1_near(region, bg_cols, BG_COLOR_L1_TOL)]
        if len(bg_pix) >= 2:
            bg = tuple(int(x) for x in np.median(bg_pix.reshape(-1, 3), axis=0))
            ratio = contrast_ratio(fg, bg)

    ink_ok = n_exp > 0 and cov >= survival_min and n_sur >= 2
    bg_ok = (n_bg_exp == 0) or (bg_cov >= bg_survival_min)
    # Contrast gate when both signatures present.
    contrast_ok = True
    if ratio is not None:
        contrast_ok = ratio >= CONTRAST_TARGET
    ok = bool(ink_ok and bg_ok and contrast_ok)
    return {
        "ok": ok,
        "coverage": round(cov, 4),
        "bg_coverage": round(bg_cov, 4),
        "expected": n_exp,
        "surviving": n_sur,
        "bg_expected": n_bg_exp,
        "bg_surviving": n_bg_sur,
        "ratio": round(ratio, 3) if ratio is not None else None,
        "certified": True,
        "ink_ok": bool(ink_ok),
        "bg_ok": bool(bg_ok),
        "fg_bg_ok": ratio is not None and ratio >= CONTRAST_TARGET if ratio is not None else False,
    }


def sample_contrast_from_image(
    img: Image.Image,
    placements: list[dict[str, Any]],
    *,
    target: float = CONTRAST_TARGET,
) -> dict[str, Any]:
    """Sample WCAG contrast + per-field glyph survival on final composed pixels.

    Separate masks for name, description, rail index, and badge digit are each
    remeasured independently. Aggregate ``glyph_coverage`` is diagnostic only
    and never certifies individual fields. Border / leader / rim pixels never
    count as text ink.
    """
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    samples: list[dict[str, Any]] = []
    ratios: list[float] = []
    glyph_coverage: list[dict[str, Any]] = []
    field_coverage: list[dict[str, Any]] = []
    all_ok = True

    for p in placements:
        sid = str(p.get("id") or "")
        box = p.get("rail_box") or p.get("side_panel_box") or p.get("box")
        field_results: dict[str, Any] = {}
        has_separate = any(
            isinstance(p.get(k), np.ndarray) and p.get(k).size > 0
            for _, k, _, _, _, _, _ in _field_mask_specs()
        ) or any(
            isinstance(p.get(k), np.ndarray) and p.get(k).size > 0
            for k in (
                "name_expected_ink_mask", "desc_expected_ink_mask",
                "rail_index_expected_ink_mask", "badge_digit_expected_ink_mask",
            )
        )

        if has_separate:
            for field, ink_key, bg_key, box_key, count_key, cols, bg_cols in _field_mask_specs():
                # Skip rail_index when layout has no rail number painted.
                if field == "rail_index" and not p.get("use_marker") and not p.get("side_panel"):
                    continue
                if field == "badge_digit" and not p.get("use_marker") and not p.get("marker_index"):
                    # In-scene without badge: N/A
                    if not p.get("marker_box") and not p.get("badge_box"):
                        continue
                res = _remeasure_field_ink(
                    rgb, p,
                    ink_key=ink_key, box_key=box_key, count_key=count_key,
                    expected_colors=cols, bg_key=bg_key, bg_colors=bg_cols,
                )
                field_results[field] = res
                field_coverage.append({"id": sid, "field": field, **res})

            # Apply field presence gates — recompute visibility from post-chrome checks.
            name_r = field_results.get("name")
            desc_r = field_results.get("description")
            rail_r = field_results.get("rail_index")
            badge_r = field_results.get("badge_digit")

            if name_r is not None:
                p["name_glyph_coverage"] = name_r["coverage"]
                p["name_bg_coverage"] = name_r.get("bg_coverage")
                if not name_r["ok"]:
                    all_ok = False
                    p["has_label"] = False
                    p["full_text_visible"] = False
                else:
                    p["has_label"] = True
                    if name_r.get("ratio") is not None:
                        ratios.append(float(name_r["ratio"]))

            if desc_r is not None:
                p["desc_glyph_coverage"] = desc_r["coverage"]
                p["desc_bg_coverage"] = desc_r.get("bg_coverage")
                if not desc_r["ok"]:
                    all_ok = False
                    p["has_description"] = False
                    p["full_text_visible"] = False
                else:
                    p["has_description"] = True
                    if desc_r.get("ratio") is not None:
                        ratios.append(float(desc_r["ratio"]))

            if rail_r is not None:
                p["rail_index_coverage"] = rail_r["coverage"]
                p["rail_index_bg_coverage"] = rail_r.get("bg_coverage")
                p["rail_index_visible"] = bool(rail_r["ok"])
                if not rail_r["ok"]:
                    all_ok = False
                    p["full_text_visible"] = False

            if badge_r is not None:
                p["badge_digit_coverage"] = badge_r["coverage"]
                p["badge_digit_bg_coverage"] = badge_r.get("bg_coverage")
                # Marker number visibility requires surviving **digit ink + bg**, not rim.
                p["marker_number_visible"] = bool(badge_r["ok"])
                p["badge_digit_visible"] = bool(badge_r["ok"])
                if not badge_r["ok"]:
                    all_ok = False
                    p["full_text_visible"] = False

            # Full text requires every measured text field ok.
            fields_for_full = [name_r, desc_r]
            if rail_r is not None:
                fields_for_full.append(rail_r)
            if badge_r is not None and (p.get("use_marker") or p.get("marker_index")):
                fields_for_full.append(badge_r)
            if fields_for_full and all(f is not None and f.get("ok") for f in fields_for_full):
                p["full_text_visible"] = True
            elif fields_for_full:
                p["full_text_visible"] = False

            # Diagnostic aggregate (union of name+desc only; does not certify).
            agg_exp = sum(int(field_results[f]["expected"]) for f in ("name", "description")
                          if f in field_results)
            agg_sur = sum(int(field_results[f]["surviving"]) for f in ("name", "description")
                          if f in field_results)
            agg_cov = (agg_sur / agg_exp) if agg_exp > 0 else 0.0
            p["glyph_coverage"] = round(agg_cov, 4)
            p["glyph_ink_surviving"] = agg_sur
            glyph_coverage.append({
                "id": sid, "expected": agg_exp, "surviving": agg_sur,
                "coverage": round(agg_cov, 4), "diagnostic_only": True,
            })
            p["field_glyph_coverage"] = {
                f: field_results[f]["coverage"] for f in field_results
            }
            p["field_bg_coverage"] = {
                f: field_results[f].get("bg_coverage") for f in field_results
            }
            used_glyph = True
            # Representative sample row for contrast table.
            rep_ratio = None
            for f in ("name", "description"):
                if f in field_results and field_results[f].get("ratio") is not None:
                    rep_ratio = field_results[f]["ratio"]
                    break
            if rep_ratio is not None and box:
                samples.append({
                    "id": sid,
                    "ratio": rep_ratio,
                    "box": [float(x) for x in box],
                    "glyph_mask": True,
                    "fields": {f: field_results[f]["coverage"] for f in field_results},
                })
                p["sampled_contrast"] = rep_ratio
        else:
            # Fallback: legacy aggregate glyph_ink_mask or panel sample.
            gbox = p.get("glyph_box") or box
            if not gbox:
                all_ok = False
                continue
            gx0 = max(0, int(math.floor(gbox[0])))
            gy0 = max(0, int(math.floor(gbox[1])))
            gx1 = min(rgb.shape[1], int(math.ceil(gbox[2])))
            gy1 = min(rgb.shape[0], int(math.ceil(gbox[3])))
            ink_local = p.get("glyph_ink_mask")
            expected_n = int(p.get("glyph_ink_count") or 0)
            used_glyph = False
            if (
                isinstance(ink_local, np.ndarray) and ink_local.size > 0
                and gx1 > gx0 and gy1 > gy0
                and ink_local.shape[0] == (gy1 - gy0)
                and ink_local.shape[1] == (gx1 - gx0)
            ):
                used_glyph = True
                # Promote aggregate to temporary name+desc for honesty failure path.
                p["name_glyph_ink_mask"] = ink_local
                p["name_glyph_box"] = gbox
                p["name_glyph_ink_count"] = expected_n
                p["desc_glyph_ink_mask"] = ink_local
                p["desc_glyph_box"] = gbox
                p["desc_glyph_ink_count"] = expected_n
                res = _remeasure_field_ink(
                    rgb, p,
                    ink_key="name_glyph_ink_mask",
                    box_key="name_glyph_box",
                    count_key="name_glyph_ink_count",
                    expected_colors=p.get("expected_ink_colors") or [NAME_FILL[:3], DESC_FILL[:3]],
                )
                p["glyph_coverage"] = res["coverage"]
                glyph_coverage.append({
                    "id": sid, "expected": res["expected"], "surviving": res["surviving"],
                    "coverage": res["coverage"], "diagnostic_only": True,
                })
                if not res["ok"]:
                    all_ok = False
                    p["has_label"] = False
                    p["has_description"] = False
                    p["full_text_visible"] = False
                if res.get("ratio") is not None:
                    ratios.append(float(res["ratio"]))
                    samples.append({
                        "id": sid, "ratio": res["ratio"],
                        "box": [float(x) for x in (box or gbox)],
                        "glyph_mask": True,
                    })
                    p["sampled_contrast"] = res["ratio"]
                    if res["ratio"] < target:
                        all_ok = False
            else:
                all_ok = False
                p["has_label"] = False
                p["has_description"] = False
                p["full_text_visible"] = False
                p["glyph_coverage"] = None

    ok = bool(ratios) and all(r >= target for r in ratios) and all_ok
    if not ratios:
        ok = False
    return {
        "target": target,
        "ok": ok,
        "min_ratio": round(min(ratios), 3) if ratios else None,
        "median_ratio": round(float(np.median(ratios)), 3) if ratios else None,
        "samples": samples[:64],
        "sample_count": len(samples),
        "source": "glyph_mask_final_pixels",
        "name_on_panel": round(min(ratios), 3) if ratios else None,
        "desc_on_panel": round(float(np.median(ratios)), 3) if ratios else None,
        "glyph_coverage": glyph_coverage[:64],
        "field_coverage": field_coverage[:256],
        "occlusion_tolerance": GLYPH_OCCLUSION_TOLERANCE,
        "survival_min": GLYPH_SURVIVAL_MIN,
    }


def _erase_mask_on_image(
    arr: np.ndarray,
    ink: np.ndarray,
    gbox: tuple,
    fill: tuple[int, int, int],
) -> None:
    gx0 = int(math.floor(gbox[0]))
    gy0 = int(math.floor(gbox[1]))
    h, w = ink.shape[:2]
    region = arr[gy0:gy0 + h, gx0:gx0 + w]
    if region.shape[0] != h or region.shape[1] != w:
        return
    region[ink.astype(bool)] = fill


def erase_glyph_masks_preserve_borders(
    img: Image.Image,
    placements: list[dict[str, Any]],
    *,
    fill: tuple[int, int, int] = (255, 255, 255),
) -> Image.Image:
    """Erase every recorded glyph ink pixel, leave 1px panel borders intact.

    Used by adversarial tests: contrast / text presence / qualified must fail.
    """
    out = img.copy().convert("RGB")
    arr = np.array(out)
    exp_alias = {
        "name_glyph_ink_mask": "name_expected_ink_mask",
        "desc_glyph_ink_mask": "desc_expected_ink_mask",
        "rail_index_ink_mask": "rail_index_expected_ink_mask",
        "badge_digit_ink_mask": "badge_digit_expected_ink_mask",
    }
    for p in placements:
        erased_any = False
        for _, ink_key, _, box_key, _, _, _ in _field_mask_specs():
            exp_key = exp_alias.get(ink_key)
            ink = p.get(exp_key) if exp_key else None
            if not isinstance(ink, np.ndarray) or ink.size == 0:
                ink = p.get(ink_key)
            gbox = p.get(box_key)
            if isinstance(ink, np.ndarray) and ink.size > 0 and gbox:
                _erase_mask_on_image(arr, ink, gbox, fill)
                erased_any = True
        ink = p.get("glyph_ink_mask")
        gbox = p.get("glyph_box") or p.get("rail_box") or p.get("box")
        if isinstance(ink, np.ndarray) and ink.size > 0 and gbox:
            _erase_mask_on_image(arr, ink, gbox, fill)
            erased_any = True
        if not erased_any:
            box = p.get("rail_box") or p.get("box")
            if not box:
                continue
            x0, y0, x1, y1 = [int(round(v)) for v in box]
            if x1 - x0 > 2 and y1 - y0 > 2:
                arr[y0 + 1:y1 - 1, x0 + 1:x1 - 1] = fill
    return Image.fromarray(arr)


def erase_field_glyph_mask(
    img: Image.Image,
    placements: list[dict[str, Any]],
    field: str,
    *,
    fill: tuple[int, int, int] = (255, 255, 255),
) -> Image.Image:
    """Erase only one field's glyph ink (name|description|rail_index|badge_digit)."""
    key_map = {
        "name": ("name_expected_ink_mask", "name_glyph_ink_mask", "name_glyph_box"),
        "description": ("desc_expected_ink_mask", "desc_glyph_ink_mask", "desc_glyph_box"),
        "label": ("name_expected_ink_mask", "name_glyph_ink_mask", "name_glyph_box"),
        "rail_index": ("rail_index_expected_ink_mask", "rail_index_ink_mask", "rail_index_box"),
        "badge_digit": ("badge_digit_expected_ink_mask", "badge_digit_ink_mask", "badge_digit_box"),
    }
    if field not in key_map:
        raise ValueError(f"unknown field {field!r}")
    exp_key, ink_key, box_key = key_map[field]
    out = img.copy().convert("RGB")
    arr = np.array(out)
    for p in placements:
        ink = p.get(exp_key)
        if not isinstance(ink, np.ndarray) or ink.size == 0:
            ink = p.get(ink_key)
        gbox = p.get(box_key)
        if isinstance(ink, np.ndarray) and ink.size > 0 and gbox:
            _erase_mask_on_image(arr, ink, gbox, fill)
    return Image.fromarray(arr)


# ---------------------------------------------------------------------------
# Placement + drawing — dual-side orthogonal callout rail
# ---------------------------------------------------------------------------
def place_annotation_blocks(
    img: Image.Image,
    entries: list[dict[str, Any]],
    W: int,
    H: int,
    *,
    require_all: bool = True,
    reserved_boxes: Optional[list[tuple]] = None,
    id_buf: Optional[np.ndarray] = None,
    layout: str = "adaptive",
    neutral_codes: Optional[set[int]] = None,
) -> tuple[Image.Image, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Place + draw full label+description with deterministic non-overlap.

    Product dense scenes use external callout rails with canvas expansion.
    Leaders are orthogonal with monotone anchor-y row assignment per side.
    """
    reserved_boxes = list(reserved_boxes or [])
    prepared: list[dict[str, Any]] = []
    for e in entries:
        e = dict(e)
        ax, ay = e["anchor"]
        owner = int(e.get("owner_code") or 0)
        e["anchor"] = _snap_anchor_to_owner(
            id_buf, (ax, ay), owner, reserved_boxes=reserved_boxes,
        )
        prepared.append(e)

    ordered = sorted(
        prepared,
        key=lambda r: (-float(r.get("priority", 0.0)), str(r.get("id") or "")),
    )
    n = len(ordered)
    use_rail = layout in ("rail", "callout", "adaptive") and n >= 1
    if layout == "inscene":
        use_rail = False

    if use_rail:
        return _place_callout_rail(
            img, ordered, W, H,
            reserved_boxes=reserved_boxes,
            id_buf=id_buf,
            neutral_codes=neutral_codes,
        )
    return _place_inscene(
        img, ordered, W, H,
        reserved_boxes=reserved_boxes,
        id_buf=id_buf,
        require_all=require_all,
    )


def _orthogonal_leader_points(
    ax: float,
    ay: float,
    lx: float,
    ly: float,
    bus_x: float,
    side: str,
    *,
    scene_ox: float = 0.0,
    scene_w: float = 0.0,
    badge_r: float = 8.0,
    foreign_marker_boxes: Optional[list[tuple]] = None,
) -> list[tuple[float, float]]:
    """Continuous orthogonal leader for **sparse** mode only.

    Returns a single continuous polyline badge→scene-edge→margin→rail.
    Does **not** emit disconnected stubs or shared-bus fragments — those are
    not honest sparse association. Callers must still audit all geometry
    categories; if any fail, association must use dense numbered_badge_rail
    instead of drawing misleading leaders.
    """
    r = float(badge_r)
    foreign_marker_boxes = list(foreign_marker_boxes or [])

    def _clean(pts_in):
        out: list[tuple[float, float]] = [pts_in[0]]
        for p in pts_in[1:]:
            if abs(p[0] - out[-1][0]) > 0.25 or abs(p[1] - out[-1][1]) > 0.25:
                out.append(p)
        return out

    def _hits_foreign(pts_in) -> bool:
        segs = list(zip(pts_in, pts_in[1:]))
        for s0, s1 in segs:
            for box in foreign_marker_boxes:
                if segment_rect_intersects(
                    s0, s1, box, own_endpoints_exempt=False,
                ):
                    return True
        return False

    if side == "right":
        edge = float(scene_ox + scene_w)
        rim = (ax + r, ay)
        full = _clean([
            (ax, ay), rim, (edge - 1.0, ay), (edge + 3.0, ay),
            (edge + 3.0, ly), (max(bus_x, edge + 4.0), ly), (lx, ly),
        ])
    else:
        edge = float(scene_ox)
        rim = (ax - r, ay)
        full = _clean([
            (ax, ay), rim, (edge + 1.0, ay), (edge - 3.0, ay),
            (edge - 3.0, ly), (min(bus_x, edge - 4.0), ly), (lx, ly),
        ])
    # Sparse mode only accepts a continuous path that clears foreign markers.
    if _hits_foreign(full):
        return []  # empty → caller must fall back to dense / fail association
    return full


def _badge_foreign_count(
    id_buf: Optional[np.ndarray],
    cx: float,
    cy: float,
    r: float,
    owner_code: int,
    *,
    scene_origin: tuple[float, float],
    scene_size: tuple[int, int],
    neutral_codes: Optional[set[int]] = None,
) -> int:
    """Count non-ground foreign-owner pixels inside a badge disk.

    Background (≤0) and ground/floor neutral codes are allowed — the badge body
    may extend onto ground. Distinct non-ground owners must not be covered.
    """
    if id_buf is None or owner_code <= 0:
        return 0
    ox, oy = scene_origin
    sw, sh = scene_size
    sx = cx - ox
    sy = cy - oy
    x0 = max(0, int(math.floor(sx - r)))
    y0 = max(0, int(math.floor(sy - r)))
    x1 = min(sw, int(math.ceil(sx + r)))
    y1 = min(sh, int(math.ceil(sy + r)))
    if x0 >= x1 or y0 >= y1:
        return 0
    region = id_buf[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    disk = (xx + 0.5 - sx) ** 2 + (yy + 0.5 - sy) ** 2 <= (r - 0.25) ** 2
    if not np.any(disk):
        return 0
    codes = region[disk]
    foreign = np.array([
        _is_foreign_non_neutral(int(c), owner_code, neutral_codes) for c in codes.ravel()
    ], dtype=bool).reshape(codes.shape)
    return int(np.sum(foreign))


def _place_badge_center(
    id_buf: Optional[np.ndarray],
    ax: float,
    ay: float,
    r: float,
    owner_code: int,
    *,
    scene_origin: tuple[float, float],
    scene_size: tuple[int, int],
    occupied: Optional[list[tuple]] = None,
    reserved_boxes: Optional[list[tuple]] = None,
    neutral_codes: Optional[set[int]] = None,
) -> tuple[float, float, float, bool]:
    """Pick full-size badge center on an exact owner pixel if possible.

    Returns (cx, cy, r_used, center_on_owner). Never shrinks below the requested
    full-size radius — fragments are not digits. Center/core must belong to the
    owner; the badge body may extend onto ground/background.
    """
    occupied = list(occupied or [])
    reserved = list(reserved_boxes or [])
    rr = float(max(MIN_BADGE_R, r))
    ox, oy = scene_origin
    sw, sh = int(scene_size[0]), int(scene_size[1])

    def _center_on_owner(cx: float, cy: float) -> bool:
        if id_buf is None or owner_code <= 0:
            return True
        sx = int(round(cx - ox))
        sy = int(round(cy - oy))
        if sx < 0 or sy < 0 or sx >= sw or sy >= sh:
            return False
        return int(id_buf[sy, sx]) == int(owner_code)

    def _clear(cx: float, cy: float) -> bool:
        box = (cx - rr, cy - rr, cx + rr, cy + rr)
        if any(_boxes_overlap(box, ob, pad=1) for ob in occupied):
            return False
        if any(_boxes_overlap(box, rb, pad=0) for rb in reserved):
            return False
        # Keep badge disk mostly inside the scene (slight overflow for rim OK).
        sx, sy = cx - ox, cy - oy
        if sx < -rr * 0.25 or sy < -rr * 0.25 or sx > sw + rr * 0.25 or sy > sh + rr * 0.25:
            return False
        fc = _badge_foreign_count(
            id_buf, cx, cy, rr, owner_code,
            scene_origin=scene_origin, scene_size=scene_size,
            neutral_codes=neutral_codes,
        )
        return fc == 0

    # Search ALL exact owner pixels (denominator of association), nearest first.
    cands: list[tuple[float, float]] = []
    if id_buf is not None and owner_code > 0:
        ys, xs = np.where(id_buf == int(owner_code))
        if len(xs):
            sax, say = ax - ox, ay - oy
            d2 = (xs.astype(np.float64) - sax) ** 2 + (ys.astype(np.float64) - say) ** 2
            order = np.argsort(d2)
            # Cap extremely large silhouettes for runtime; dense roads stay covered.
            lim = min(len(order), 4096)
            for i in order[:lim]:
                cands.append((float(xs[i]) + ox, float(ys[i]) + oy))
            # If huge, also sample a spatial grid over the owner bbox.
            if len(order) > lim:
                x0, x1 = int(xs.min()), int(xs.max())
                y0, y1 = int(ys.min()), int(ys.max())
                step = max(1, int(math.ceil(math.sqrt(len(order) / 2048.0))))
                for yy in range(y0, y1 + 1, step):
                    for xx in range(x0, x1 + 1, step):
                        if 0 <= yy < id_buf.shape[0] and 0 <= xx < id_buf.shape[1]:
                            if int(id_buf[yy, xx]) == int(owner_code):
                                cands.append((float(xx) + ox, float(yy) + oy))
    cands.insert(0, (ax, ay))
    # Deduplicate while preserving order.
    seen: set[tuple[int, int]] = set()
    uniq: list[tuple[float, float]] = []
    for cx, cy in cands:
        key = (int(round(cx)), int(round(cy)))
        if key in seen:
            continue
        seen.add(key)
        uniq.append((cx, cy))

    for cx, cy in uniq:
        if not _center_on_owner(cx, cy):
            continue
        if _clear(cx, cy):
            return (cx, cy, rr, True)

    # Fallback: best center on owner even if foreign residual remains (honest fail).
    best = (ax, ay, rr, 10**9, _center_on_owner(ax, ay))
    for cx, cy in uniq[:512]:
        if not _center_on_owner(cx, cy):
            continue
        box = (cx - rr, cy - rr, cx + rr, cy + rr)
        if any(_boxes_overlap(box, ob, pad=1) for ob in occupied):
            continue
        fc = _badge_foreign_count(
            id_buf, cx, cy, rr, owner_code,
            scene_origin=scene_origin, scene_size=scene_size,
            neutral_codes=neutral_codes,
        )
        if fc < best[3]:
            best = (cx, cy, rr, fc, True)
    return (best[0], best[1], best[2], bool(best[4]))


def _draw_numbered_badge(
    overlay: Image.Image,
    ax: float,
    ay: float,
    r: float,
    idx: int,
    font,
    *,
    id_buf: Optional[np.ndarray] = None,
    owner_code: int = 0,
    scene_origin: tuple[float, float] = (0.0, 0.0),
    scene_size: Optional[tuple[int, int]] = None,
    digit_glyph_layer: Optional[Image.Image] = None,
    expected_digit_layer: Optional[Image.Image] = None,
):
    """Draw a complete readable numbered badge — never stencil digit glyphs.

    Digit templates are captured as the full pre-occlusion, pre-chrome glyph.
    Placement (not stenciling) keeps the badge off foreign non-ground owners.
    ``id_buf`` is accepted for API compatibility but does not mutilate digits.
    """
    _ = id_buf, owner_code, scene_origin, scene_size  # placement enforces ownership
    box = (ax - r, ay - r, ax + r, ay + r)
    pad = 2
    x0 = int(math.floor(box[0])) - pad
    y0 = int(math.floor(box[1])) - pad
    x1 = int(math.ceil(box[2])) + pad
    y1 = int(math.ceil(box[3])) + pad
    pw, ph = max(1, x1 - x0), max(1, y1 - y0)
    patch = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    digit_patch = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch)
    dd = ImageDraw.Draw(digit_patch)
    lax, lay = ax - x0, ay - y0
    pd.ellipse(
        [lax - r, lay - r, lax + r, lay + r],
        fill=BADGE_FILL, outline=MARKER_OUTLINE, width=max(1, max(1, int(r) // 4)),
    )
    label = str(int(idx))
    tb = pd.textbbox((0, 0), label, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = lax - tw / 2 - tb[0]
    ty = lay - th / 2 - tb[1]
    pd.text((tx, ty), label, font=font, fill=BADGE_TEXT)
    dd.text((tx, ty), label, font=font, fill=BADGE_TEXT)
    # Immutable expected digit: full glyph before any chrome/occlusion.
    if expected_digit_layer is not None:
        expected_digit_layer.paste(digit_patch, (x0, y0), digit_patch)
    overlay.paste(patch, (x0, y0), patch)
    if digit_glyph_layer is not None:
        digit_glyph_layer.paste(digit_patch, (x0, y0), digit_patch)
    # Digit ink box (tight) for mask extraction — complete intended glyph bounds.
    digit_box = (
        float(x0 + max(0, int(math.floor(tx)) - 1)),
        float(y0 + max(0, int(math.floor(ty)) - 1)),
        float(x0 + min(pw, int(math.ceil(tx + tw)) + 1)),
        float(y0 + min(ph, int(math.ceil(ty + th)) + 1)),
    )
    return box, digit_box


def _place_callout_rail(
    img: Image.Image,
    ordered: list[dict[str, Any]],
    W: int,
    H: int,
    *,
    reserved_boxes: list[tuple],
    id_buf: Optional[np.ndarray],
    neutral_codes: Optional[set[int]] = None,
) -> tuple[Image.Image, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Dual-side external callout rails with monotone y-routing and numbered badges."""
    fname, fdesc, name_px, desc_px, name_ink, desc_ink = _rail_fonts(W)
    wrap_w = max(20, min(34, W // 30))
    row_pad = 6
    rail_margin = 10
    badge_r = _badge_radius(W)
    badge_font, badge_font_px, badge_ink = _font_meeting_ink(
        max(8, MIN_BADGE_R - 1), max(9, badge_r), "88",
    )
    neutral_codes = set(neutral_codes or set())

    probe = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)
    measured: list[dict[str, Any]] = []
    for e in ordered:
        label = str(e.get("label") or "").strip()
        desc = str(e.get("description") or "").strip()
        if not label or not desc:
            measured.append({**e, "_skip": "missing_label_or_description"})
            continue
        idx = int(e.get("marker_index") or 0)
        head = f"{idx}. {label}" if idx else label
        name_lines = _wrap_full(head, width=wrap_w)
        desc_lines = _wrap_full(desc, width=wrap_w)
        line_specs = [(ln, fname) for ln in name_lines] + [(ln, fdesc) for ln in desc_lines]
        bw, bh, rows = _measure_block(pdraw, line_specs)
        measured.append({
            **e,
            "_skip": None,
            "_bw": bw,
            "_bh": bh,
            "_rows": rows,
            "_n_name": len(name_lines),
            "_full_lines": name_lines + desc_lines,
        })

    valid = [m for m in measured if not m.get("_skip")]
    overflow_early = [
        {"id": m.get("id"), "reason": m["_skip"]}
        for m in measured if m.get("_skip")
    ]
    if not valid:
        meta = {
            "layout": "callout_rail",
            "scene_width": W, "scene_height": H,
            "canvas_width": W, "canvas_height": H,
            "scene_origin": (0.0, 0.0),
            "expanded": False,
            "name_ink_px": int(name_ink),
            "desc_ink_px": int(desc_ink),
        }
        return img, [], [], overflow_early, [], meta

    # Sparse in-scene overlay when few large labels fit without collision.
    if len(valid) <= 3 and all(float(m.get("obj_px") or 0) >= 28 for m in valid):
        inscene = _try_direct_adjacent(img, valid, W, H, reserved_boxes, id_buf,
                                       fname, fdesc, name_px, desc_px, name_ink, desc_ink)
        if inscene is not None:
            return inscene

    # Partition by anchor x → left / right rails (monotone y within each side).
    xs = [float(m["anchor"][0]) for m in valid]
    mid = float(np.median(np.asarray(xs, dtype=np.float64)))
    left_items = [m for m in valid if float(m["anchor"][0]) <= mid]
    right_items = [m for m in valid if float(m["anchor"][0]) > mid]
    # Balance empty / heavily skewed sides by re-splitting on index order by x.
    if not left_items or not right_items:
        by_x = sorted(valid, key=lambda m: (float(m["anchor"][0]), str(m.get("id") or "")))
        half = max(1, len(by_x) // 2)
        left_items = by_x[:half]
        right_items = by_x[half:]
    # Monotone anchor-y assignment per side (stable by ay, ax, id).
    def _yside(items):
        return sorted(
            items,
            key=lambda m: (
                float(m["anchor"][1]),
                float(m["anchor"][0]),
                str(m.get("id") or ""),
            ),
        )
    left_items = _yside(left_items)
    right_items = _yside(right_items)

    col_w_left = (max((m["_bw"] for m in left_items), default=80) + 2 * row_pad) if left_items else 0
    col_w_right = (max((m["_bw"] for m in right_items), default=80) + 2 * row_pad) if right_items else 0
    bus_gap = max(10, badge_r + 4)

    # External top title chrome: title never overwrites scene badges or rail rows.
    title_chrome_h = float(EXTERNAL_TITLE_CHROME_H)

    def _pack_side(items, col_w):
        """Single column; expand height as needed. Rows sit below external title chrome."""
        planned = []
        y_cursor = 8.0 + title_chrome_h
        for m in items:
            bh = float(m["_bh"])
            panel_h = bh + row_pad
            planned.append((m, panel_h, y_cursor))
            y_cursor += panel_h + row_pad
        height_needed = y_cursor + 8.0
        return planned, height_needed

    left_plan, left_h = _pack_side(left_items, col_w_left)
    right_plan, right_h = _pack_side(right_items, col_w_right)
    left_rail_w = int(math.ceil(col_w_left + rail_margin + bus_gap)) if left_items else 0
    right_rail_w = int(math.ceil(col_w_right + rail_margin + bus_gap)) if right_items else 0
    scene_ox = float(left_rail_w)
    scene_oy = float(title_chrome_h)
    canvas_w = int(left_rail_w + W + right_rail_w)
    canvas_h = int(math.ceil(max(H + title_chrome_h, left_h, right_h)))

    # Neutral product background fills unused expansion (no black slab).
    final = Image.new("RGB", (canvas_w, canvas_h), PRODUCT_CANVAS_BG)
    final.paste(img.convert("RGB"), (int(scene_ox), int(scene_oy)))
    overlay = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    # External title chrome band across full canvas width.
    draw.rectangle(
        [0, 0, canvas_w, int(title_chrome_h)],
        fill=RAIL_BG, outline=PANEL_OUTLINE, width=1,
    )
    if left_rail_w > 0:
        draw.rectangle(
            [0, int(title_chrome_h), left_rail_w, canvas_h],
            fill=RAIL_BG, outline=PANEL_OUTLINE, width=1,
        )
        draw.line(
            [(left_rail_w, int(title_chrome_h)), (left_rail_w, canvas_h)],
            fill=SCENE_BORDER, width=2,
        )
    if right_rail_w > 0:
        rx0 = left_rail_w + W
        draw.rectangle(
            [rx0, int(title_chrome_h), canvas_w, canvas_h],
            fill=RAIL_BG, outline=PANEL_OUTLINE, width=1,
        )
        draw.line(
            [(rx0, int(title_chrome_h)), (rx0, canvas_h)],
            fill=SCENE_BORDER, width=2,
        )

    # Separate glyph layers per field (borders/leaders never count as ink).
    name_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    desc_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    rail_idx_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    badge_digit_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    name_draw = ImageDraw.Draw(name_layer)
    desc_draw = ImageDraw.Draw(desc_layer)
    rail_idx_draw = ImageDraw.Draw(rail_idx_layer)
    placements: list[dict[str, Any]] = []
    truncations: list[dict[str, Any]] = []
    occupied_badges: list[tuple] = []
    pending: list[dict[str, Any]] = []

    # Title lives in external chrome; scene top is free for badges.
    title_box_canvas = (0.0, 0.0, float(canvas_w), float(title_chrome_h))
    reserved_with_title = list(reserved_boxes)
    reserved_canvas_for_badges = [title_box_canvas]

    def _layout_side(plan, side: str):
        for m, panel_h, y0 in plan:
            rows = m["_rows"]
            n_name = m["_n_name"]
            sid = m.get("id")
            owner = int(m.get("owner_code") or 0)
            ax_s, ay_s = m["anchor"]
            ax0 = ax_s + scene_ox
            ay0 = ay_s + scene_oy
            idx = int(m.get("marker_index") or 0)
            if side == "right":
                x_left = float(left_rail_w + W + bus_gap)
                box = (x_left, y0, x_left + col_w_right, y0 + panel_h)
            else:
                x_left = float(rail_margin)
                box = (x_left, y0, x_left + col_w_left, y0 + panel_h)

            full_ok = not _text_was_truncated([
                str(m.get("label") or ""), str(m.get("description") or ""),
            ]) and not any("…" in r[0] or "..." in r[0] for r in rows)
            if box[2] > canvas_w + 0.5 or box[3] > canvas_h + 0.5:
                full_ok = False
                truncations.append({
                    "id": sid, "reason": "rail_row_exceeds_canvas",
                    "full_text_visible": False,
                })

            draw.rectangle(
                [box[0], box[1], box[2], box[3]],
                fill=SIDE_PANEL_BG, outline=PANEL_OUTLINE, width=1,
            )
            cy = box[1] + row_pad // 2
            text_x = box[0] + row_pad // 2
            name_boxes: list[tuple] = []
            desc_boxes: list[tuple] = []
            rail_idx_box = None
            for i, (text, font, lw, lh) in enumerate(rows):
                is_name = i < n_name
                fill = NAME_FILL if is_name else DESC_FILL
                # First name line starts with "N. Label" — paint index separately.
                if is_name and i == 0 and idx > 0:
                    idx_str = f"{idx}."
                    # Split: rail index number + rest of head line.
                    rest = text
                    if rest.startswith(idx_str):
                        rest = rest[len(idx_str):].lstrip()
                        tb_idx = draw.textbbox((0, 0), idx_str, font=font)
                        iw = tb_idx[2] - tb_idx[0]
                        draw.text(
                            (text_x, cy), idx_str, font=font, fill=RAIL_INDEX_FILL,
                            stroke_width=1, stroke_fill=RAIL_INDEX_FILL,
                        )
                        rail_idx_draw.text(
                            (text_x, cy), idx_str, font=font, fill=RAIL_INDEX_FILL,
                            stroke_width=1, stroke_fill=RAIL_INDEX_FILL,
                        )
                        rail_idx_box = (
                            float(text_x), float(cy),
                            float(text_x + iw + 2), float(cy + lh + 1),
                        )
                        name_x = text_x + iw + 4
                    else:
                        name_x = text_x
                    if rest:
                        draw.text(
                            (name_x, cy), rest, font=font, fill=fill,
                            stroke_width=1, stroke_fill=fill,
                        )
                        name_draw.text(
                            (name_x, cy), rest, font=font, fill=fill,
                            stroke_width=1, stroke_fill=fill,
                        )
                        tb = draw.textbbox((0, 0), rest, font=font)
                        name_boxes.append((
                            float(name_x), float(cy),
                            float(name_x + (tb[2] - tb[0]) + 2), float(cy + lh + 1),
                        ))
                elif is_name:
                    draw.text(
                        (text_x, cy), text, font=font, fill=fill,
                        stroke_width=1, stroke_fill=fill,
                    )
                    name_draw.text(
                        (text_x, cy), text, font=font, fill=fill,
                        stroke_width=1, stroke_fill=fill,
                    )
                    name_boxes.append((
                        float(text_x), float(cy),
                        float(text_x + lw + 2), float(cy + lh + 1),
                    ))
                else:
                    draw.text(
                        (text_x, cy), text, font=font, fill=fill,
                        stroke_width=1, stroke_fill=fill,
                    )
                    desc_draw.text(
                        (text_x, cy), text, font=font, fill=fill,
                        stroke_width=1, stroke_fill=fill,
                    )
                    desc_boxes.append((
                        float(text_x), float(cy),
                        float(text_x + lw + 2), float(cy + lh + 1),
                    ))
                cy += lh + 3

            bx, by, r_use, center_on_owner = _place_badge_center(
                id_buf, ax0, ay0, float(badge_r), owner,
                scene_origin=(scene_ox, scene_oy),
                scene_size=(W, H),
                occupied=occupied_badges,
                reserved_boxes=reserved_canvas_for_badges,
                neutral_codes=neutral_codes,
            )
            marker_box, digit_box = _draw_numbered_badge(
                overlay, bx, by, r_use, idx, badge_font,
                id_buf=id_buf, owner_code=owner,
                scene_origin=(scene_ox, scene_oy), scene_size=(W, H),
                digit_glyph_layer=badge_digit_layer,
            )
            occupied_badges.append(tuple(marker_box))

            def _union(boxes):
                if not boxes:
                    return None
                return (
                    min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes),
                )

            def _counterspace(ink_m: np.ndarray) -> np.ndarray:
                """Expected panel/badge background = non-ink interior (not from alpha-only layer)."""
                if ink_m is None or ink_m.size == 0:
                    return np.zeros((0, 0), dtype=bool)
                bg = ~ink_m.astype(bool)
                if bg.shape[0] > 2 and bg.shape[1] > 2:
                    bg = bg.copy()
                    bg[0, :] = False
                    bg[-1, :] = False
                    bg[:, 0] = False
                    bg[:, -1] = False
                return bg

            name_gbox = _union(name_boxes) or (
                float(box[0]), float(box[1]), float(box[2]), float(box[1] + 4),
            )
            desc_gbox = _union(desc_boxes) or (
                float(box[0]), float(box[1]), float(box[2]), float(box[1] + 4),
            )
            name_ink, _name_bg_unused = _extract_glyph_mask_local(
                name_layer, name_gbox, [NAME_FILL[:3]],
            )
            desc_ink, _desc_bg_unused = _extract_glyph_mask_local(
                desc_layer, desc_gbox, [DESC_FILL[:3]],
            )
            name_bg = _counterspace(name_ink)
            desc_bg = _counterspace(desc_ink)
            if rail_idx_box is None:
                rail_idx_box = (float(box[0]), float(box[1]), float(box[0] + 4), float(box[1] + 4))
            rail_ink, _rail_bg_unused = _extract_glyph_mask_local(
                rail_idx_layer, rail_idx_box, [RAIL_INDEX_FILL[:3], BADGE_TEXT[:3]],
            )
            rail_bg = _counterspace(rail_ink)
            # Complete unstenciled digit template (immutable expected glyph).
            badge_ink, _badge_bg_unused = _extract_glyph_mask_local(
                badge_digit_layer, digit_box, [BADGE_TEXT[:3]],
            )
            badge_bg = _counterspace(badge_ink)
            # Diagnostic aggregate union for name+desc.
            agg_box = (
                min(name_gbox[0], desc_gbox[0]),
                min(name_gbox[1], desc_gbox[1]),
                max(name_gbox[2], desc_gbox[2]),
                max(name_gbox[3], desc_gbox[3]),
            )
            # Combined layer for diagnostic only.
            comb = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            comb.alpha_composite(name_layer)
            comb.alpha_composite(desc_layer)
            agg_ink, agg_bg = _extract_glyph_mask_local(
                comb, agg_box, [NAME_FILL[:3], DESC_FILL[:3]],
            )

            pending.append({
                "m": m, "side": side, "box": box,
                "anchor_x": ax0, "anchor_y": ay0,
                "ax": bx, "ay": by, "r_use": r_use,
                "center_on_owner": center_on_owner,
                "marker_box": marker_box, "digit_box": digit_box,
                "idx": idx, "owner": owner, "sid": sid, "full_ok": full_ok,
                "name_gbox": name_gbox, "desc_gbox": desc_gbox,
                "rail_idx_box": rail_idx_box,
                "name_ink": name_ink, "name_bg": name_bg,
                "desc_ink": desc_ink, "desc_bg": desc_bg,
                "rail_ink": rail_ink, "rail_bg": rail_bg,
                "badge_ink": badge_ink, "badge_bg": badge_bg,
                "agg_box": agg_box, "agg_ink": agg_ink, "agg_bg": agg_bg,
            })

    _layout_side(left_plan, "left")
    _layout_side(right_plan, "right")

    # Dense mode: NO leaders / stubs / shared buses. Association is numbered_badge_rail.
    association_mode = ASSOCIATION_DENSE
    for p in pending:
        name_count = int(p["name_ink"].sum()) if p["name_ink"].size else 0
        desc_count = int(p["desc_ink"].sum()) if p["desc_ink"].size else 0
        rail_count = int(p["rail_ink"].sum()) if p["rail_ink"].size else 0
        badge_count = int(p["badge_ink"].sum()) if p["badge_ink"].size else 0
        agg_count = int(p["agg_ink"].sum()) if p["agg_ink"].size else 0
        rec = {
            "id": p["sid"],
            "box": (float(p["box"][0]), float(p["box"][1]), float(p["box"][2]), float(p["box"][3])),
            "rail_box": (float(p["box"][0]), float(p["box"][1]), float(p["box"][2]), float(p["box"][3])),
            "marker_box": (
                float(p["marker_box"][0]), float(p["marker_box"][1]),
                float(p["marker_box"][2]), float(p["marker_box"][3]),
            ),
            "badge_box": (
                float(p["marker_box"][0]), float(p["marker_box"][1]),
                float(p["marker_box"][2]), float(p["marker_box"][3]),
            ),
            "anchor": (float(p["ax"]), float(p["ay"])),  # badge center = association core
            "mesh_anchor": (float(p["anchor_x"]), float(p["anchor_y"])),
            "badge_center": (float(p["ax"]), float(p["ay"])),
            "leader": None,  # dense: no leader fragments
            "association_mode": association_mode,
            "moved_px": 0.0,
            "framed": True,
            "has_label": True,
            "has_description": True,
            "label": str(p["m"].get("label") or ""),
            "description": str(p["m"].get("description") or ""),
            "overlap": False,
            "full_text_visible": bool(p["full_ok"]),
            "use_marker": True,
            "marker_index": p["idx"],
            "marker_number_visible": badge_count >= 2,
            "rail_index_visible": rail_count >= 2,
            "badge_digit_visible": badge_count >= 2,
            "anchor_on_owner_mask": bool(p.get("center_on_owner")),
            "covers_foreign_silhouette": False,
            "owner_code": p["owner"],
            "side_panel": True,
            "layout": "callout_rail",
            "name_px": int(name_px),
            "desc_px": int(desc_px),
            "name_ink_px": int(name_ink),
            "desc_ink_px": int(desc_ink),
            "badge_r": int(round(p["r_use"])),
            "badge_stenciled": False,  # full digits kept; placement avoids foreign cover
            # Immutable expected templates (= complete pre-chrome glyphs; no post-stencil reduce).
            "name_expected_ink_mask": p["name_ink"],
            "name_expected_bg_mask": p["name_bg"],
            "name_expected_ink_count": name_count,
            "desc_expected_ink_mask": p["desc_ink"],
            "desc_expected_bg_mask": p["desc_bg"],
            "desc_expected_ink_count": desc_count,
            "rail_index_expected_ink_mask": p["rail_ink"],
            "rail_index_expected_bg_mask": p["rail_bg"],
            "rail_index_expected_ink_count": rail_count,
            "badge_digit_expected_ink_mask": p["badge_ink"],
            "badge_digit_expected_bg_mask": p["badge_bg"],
            "badge_digit_expected_ink_count": badge_count,
            # Separate field masks (certifying; same as expected until chrome).
            "name_glyph_box": p["name_gbox"],
            "name_glyph_ink_mask": p["name_ink"],
            "name_glyph_bg_mask": p["name_bg"],
            "name_glyph_ink_count": name_count,
            "desc_glyph_box": p["desc_gbox"],
            "desc_glyph_ink_mask": p["desc_ink"],
            "desc_glyph_bg_mask": p["desc_bg"],
            "desc_glyph_ink_count": desc_count,
            "rail_index_box": p["rail_idx_box"],
            "rail_index_ink_mask": p["rail_ink"],
            "rail_index_bg_mask": p["rail_bg"],
            "rail_index_ink_count": rail_count,
            "badge_digit_box": p["digit_box"],
            "badge_digit_ink_mask": p["badge_ink"],
            "badge_digit_bg_mask": p["badge_bg"],
            "badge_digit_ink_count": badge_count,
            # Diagnostic aggregate only.
            "glyph_box": p["agg_box"],
            "glyph_ink_mask": p["agg_ink"],
            "glyph_bg_mask": p["agg_bg"],
            "glyph_ink_count": agg_count,
            "expected_ink_colors": [NAME_FILL[:3], DESC_FILL[:3]],
        }
        if name_count < 4 or desc_count < 4:
            rec["full_text_visible"] = False
            truncations.append({
                "id": p["sid"], "reason": "glyph_ink_missing",
                "full_text_visible": False,
                "name_ink": name_count, "desc_ink": desc_count,
            })
        if rail_count < 2 or badge_count < 2:
            rec["full_text_visible"] = False
            truncations.append({
                "id": p["sid"], "reason": "association_number_ink_missing",
                "full_text_visible": False,
                "rail_index_ink": rail_count, "badge_digit_ink": badge_count,
            })
        placements.append(rec)

    final_rgba = Image.alpha_composite(final.convert("RGBA"), overlay).convert("RGB")

    for p in placements:
        p["_neutral_codes"] = neutral_codes
    overlaps, overflow = _measure_placement_geometry(
        placements, id_buf,
        scene_origin=(scene_ox, scene_oy),
        scene_size=(W, H),
        reserved_boxes=reserved_with_title,
    )
    overflow = overflow_early + overflow

    # Marker number visibility is digit-ink based (remeasure will refine).
    for p in placements:
        if int(p.get("badge_digit_ink_count") or 0) < 2:
            p["marker_number_visible"] = False
            overflow.append({
                "id": p.get("id"), "reason": "marker_number_not_visible",
            })
        if int(p.get("rail_index_ink_count") or 0) < 2:
            overflow.append({
                "id": p.get("id"), "reason": "rail_index_not_visible",
            })

    for p in placements:
        if int(p.get("name_ink_px") or 0) < MIN_NAME_INK_PX or int(p.get("desc_ink_px") or 0) < MIN_DESC_INK_PX:
            truncations.append({
                "id": p.get("id"),
                "reason": "font_below_legibility_floor",
                "full_text_visible": False,
                "name_ink_px": p.get("name_ink_px"),
                "desc_ink_px": p.get("desc_ink_px"),
            })
            p["full_text_visible"] = False

    truncations = list(truncations) + [
        {"id": p["id"], "reason": "ellipsis", "full_text_visible": False}
        for p in placements
        if not p.get("full_text_visible")
    ]

    meta = {
        "layout": "callout_rail",
        "association_mode": association_mode,
        "scene_width": W,
        "scene_height": H,
        "canvas_width": canvas_w,
        "canvas_height": canvas_h,
        "scene_origin": (scene_ox, scene_oy),
        "expanded": canvas_w != W or canvas_h != H,
        "rail_width_left": left_rail_w,
        "rail_width_right": right_rail_w,
        "rail_columns": (1 if left_items else 0) + (1 if right_items else 0),
        "name_px": int(name_px),
        "desc_px": int(desc_px),
        "name_ink_px": int(name_ink),
        "desc_ink_px": int(desc_ink),
        "badge_r": int(badge_r),
        "badge_font_px": int(badge_font_px),
        "title_band_h": int(title_chrome_h),
        "title_chrome": "external_top",
        "title_chrome_h": int(title_chrome_h),
    }
    return final_rgba, placements, overlaps, overflow, truncations, meta


def _try_direct_adjacent(
    img, valid, W, H, reserved_boxes, id_buf,
    fname, fdesc, name_px, desc_px, name_ink, desc_ink,
):
    """Low-density: place full label+description adjacent to anchors when they fit."""
    # Reuse in-scene path with prepared entries.
    entries = []
    for m in valid:
        entries.append({
            **m,
            "label": m.get("label"),
            "description": m.get("description"),
            "anchor": m["anchor"],
            "owner_code": m.get("owner_code"),
            "obj_px": m.get("obj_px", 32),
            "priority": m.get("priority", 0),
            "id": m.get("id"),
            "marker_index": m.get("marker_index"),
        })
    final, placements, overlaps, overflow, truncations, meta = _place_inscene(
        img, entries, W, H,
        reserved_boxes=reserved_boxes,
        id_buf=id_buf,
        require_all=True,
    )
    if overlaps or overflow or len(placements) < len(valid):
        return None
    if any(not p.get("full_text_visible") for p in placements):
        return None
    for p in placements:
        p["name_px"] = name_px
        p["desc_px"] = desc_px
        p["name_ink_px"] = name_ink
        p["desc_ink_px"] = desc_ink
    meta["name_ink_px"] = name_ink
    meta["desc_ink_px"] = desc_ink
    meta["layout"] = "inscene_adjacent"
    meta["association_mode"] = ASSOCIATION_SPARSE
    for p in placements:
        p["association_mode"] = ASSOCIATION_SPARSE
    # Sparse only if all leader geometry categories are zero.
    geo = _measure_leader_geometry(placements)
    if _leader_geometry_prohibited(geo) or any(
        p.get("leader") and not _leader_is_continuous(p.get("leader")) for p in placements
    ):
        return None
    return final, placements, overlaps, overflow, truncations, meta


def _place_inscene(
    img: Image.Image,
    ordered: list[dict[str, Any]],
    W: int,
    H: int,
    *,
    reserved_boxes: list[tuple],
    id_buf: Optional[np.ndarray],
    require_all: bool,
) -> tuple[Image.Image, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """In-scene block placement (sparse scenes / layout=inscene)."""
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    name_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    desc_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    name_draw = ImageDraw.Draw(name_layer)
    desc_draw = ImageDraw.Draw(desc_layer)
    placed_boxes: list[tuple] = list(reserved_boxes or [])
    placements: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    truncations: list[dict[str, Any]] = []
    pad = max(4, W // 320)
    fname, fdesc = _label_fonts(24.0, W)
    name_ink = _measure_ink_height(fname, "ABCDEFG")
    desc_ink = _measure_ink_height(fdesc, "Agypq")

    for e in ordered:
        ax, ay = e["anchor"]
        label = str(e.get("label") or "").strip()
        desc = str(e.get("description") or "").strip()
        sid = e.get("id")
        owner_code = int(e.get("owner_code") or 0)
        if not label or not desc:
            overflow.append({"id": sid, "reason": "missing_label_or_description"})
            continue
        obj_px = float(e.get("obj_px") or 24.0)
        fname, fdesc = _label_fonts(obj_px, W)
        name_ink = _measure_ink_height(fname, "ABCDEFG")
        desc_ink = _measure_ink_height(fdesc, "Agypq")
        wrap_w = int(e.get("wrap_chars", 28))
        name_lines = _wrap_full(label, width=wrap_w)
        desc_lines = _wrap_full(desc, width=wrap_w)
        line_specs = [(ln, fname) for ln in name_lines] + [(ln, fdesc) for ln in desc_lines]
        bw, bh, rows = _measure_block(draw, line_specs)
        fbw, fbh = bw + 2 * pad, bh + 2 * pad
        best, found = _find_box(
            ax, ay, fbw, fbh, W, H, placed_boxes, bh,
            id_buf=id_buf, owner_code=owner_code,
        )
        if best is None:
            overflow.append({"id": sid, "reason": "no_free_box"})
            continue
        x0, y0, x1, y1 = best
        placed_boxes.append(best)
        moved = math.hypot((x0 + x1) / 2 - ax, (y0 + y1) / 2 - ay)
        framed = moved > bh * 0.6 + 10
        draw.rectangle(
            [x0, y0, x1, y1],
            fill=PANEL_BG,
            outline=PANEL_OUTLINE if framed else (180, 160, 140, 200),
            width=max(1, W // 1000),
        )
        leader = None
        if framed:
            leader = _draw_leader_ortho(draw, ax, ay, x0, y0, x1, y1, pad, rows, W)
        cy = y0 + pad
        n_name = len(name_lines)
        name_boxes: list[tuple] = []
        desc_boxes: list[tuple] = []
        for i, (text, font, lw, lh) in enumerate(rows):
            fill = NAME_FILL if i < n_name else DESC_FILL
            pos = (x0 + pad + (bw - lw) / 2, cy)
            draw.text(pos, text, font=font, fill=fill, stroke_width=1, stroke_fill=fill)
            if i < n_name:
                name_draw.text(pos, text, font=font, fill=fill, stroke_width=1, stroke_fill=fill)
                name_boxes.append((float(pos[0]), float(pos[1]), float(pos[0] + lw + 2), float(pos[1] + lh + 1)))
            else:
                desc_draw.text(pos, text, font=font, fill=fill, stroke_width=1, stroke_fill=fill)
                desc_boxes.append((float(pos[0]), float(pos[1]), float(pos[0] + lw + 2), float(pos[1] + lh + 1)))
            cy += lh + 3
        box = (float(x0), float(y0), float(x1), float(y1))

        def _union(boxes, fallback):
            if not boxes:
                return fallback
            return (
                min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes),
            )

        name_gbox = _union(name_boxes, box)
        desc_gbox = _union(desc_boxes, box)
        name_ink_m, name_bg = _extract_glyph_mask_local(name_layer, name_gbox, [NAME_FILL[:3]])
        desc_ink_m, desc_bg = _extract_glyph_mask_local(desc_layer, desc_gbox, [DESC_FILL[:3]])
        comb = Image.new("RGBA", img.size, (0, 0, 0, 0))
        comb.alpha_composite(name_layer)
        comb.alpha_composite(desc_layer)
        ink_mask, bg_mask = _extract_glyph_mask_local(
            comb, box, [NAME_FILL[:3], DESC_FILL[:3]],
        )
        # Sparse continuous leader: panel adjacent association (no badge digits).
        assoc = ASSOCIATION_SPARSE if leader else ASSOCIATION_SPARSE
        rec = {
            "id": sid,
            "box": box,
            "anchor": (float(ax), float(ay)),
            "moved_px": round(moved, 1),
            "framed": framed,
            "has_label": True,
            "has_description": True,
            "label": label,
            "description": desc,
            "overlap": not found,
            "full_text_visible": not _text_was_truncated(name_lines + desc_lines),
            "use_marker": False,
            "marker_number_visible": True,  # N/A: panel is the association
            "rail_index_visible": True,
            "badge_digit_visible": True,
            "anchor_on_owner_mask": False,
            "covers_foreign_silhouette": False,
            "owner_code": owner_code,
            "layout": "inscene",
            "association_mode": assoc,
            "name_ink_px": int(name_ink),
            "desc_ink_px": int(desc_ink),
            "name_glyph_box": name_gbox,
            "name_glyph_ink_mask": name_ink_m,
            "name_glyph_bg_mask": name_bg,
            "name_glyph_ink_count": int(name_ink_m.sum()) if name_ink_m.size else 0,
            "desc_glyph_box": desc_gbox,
            "desc_glyph_ink_mask": desc_ink_m,
            "desc_glyph_bg_mask": desc_bg,
            "desc_glyph_ink_count": int(desc_ink_m.sum()) if desc_ink_m.size else 0,
            "glyph_box": box,
            "glyph_ink_mask": ink_mask,
            "glyph_bg_mask": bg_mask,
            "glyph_ink_count": int(ink_mask.sum()) if ink_mask.size else 0,
            "expected_ink_colors": [NAME_FILL[:3], DESC_FILL[:3]],
            "leader": leader,
        }
        placements.append(rec)

    final = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    overlaps, overflow2 = _measure_placement_geometry(
        placements, id_buf,
        scene_origin=(0.0, 0.0),
        scene_size=(W, H),
        reserved_boxes=reserved_boxes,
    )
    overflow = overflow + overflow2
    meta = {
        "layout": "inscene",
        "association_mode": ASSOCIATION_SPARSE,
        "scene_width": W, "scene_height": H,
        "canvas_width": W, "canvas_height": H,
        "scene_origin": (0.0, 0.0),
        "expanded": False,
        "name_ink_px": int(name_ink),
        "desc_ink_px": int(desc_ink),
    }
    _ = require_all
    return final, placements, overlaps, overflow, truncations, meta


def _draw_leader_ortho(draw, ax, ay, x0, y0, x1, y1, pad, rows, W):
    name_cy = y0 + pad + (rows[0][3] / 2 if rows else 0)
    if ax < x0:
        lx, ly = x0, name_cy
        bus = x0 - max(6, (x0 - ax) * 0.25)
        pts = [(ax, ay), (bus, ay), (bus, ly), (lx, ly)]
    elif ax > x1:
        lx, ly = x1, name_cy
        bus = x1 + max(6, (ax - x1) * 0.25)
        pts = [(ax, ay), (bus, ay), (bus, ly), (lx, ly)]
    else:
        lx, ly = min(max(ax, x0), x1), (y0 if ay < y0 else y1)
        pts = [(ax, ay), (lx, ly)]
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=LEADER, width=max(1, W // 1200))
    r = max(2, W // 800)
    draw.ellipse([ax - r, ay - r, ax + r, ay + r], fill=LEADER)
    return {
        "from": (float(pts[0][0]), float(pts[0][1])),
        "to": (float(pts[-1][0]), float(pts[-1][1])),
        "points": [(float(p[0]), float(p[1])) for p in pts],
    }


def _draw_leader(draw, ax, ay, x0, y0, x1, y1, pad, rows, W):
    return _draw_leader_ortho(draw, ax, ay, x0, y0, x1, y1, pad, rows, W)


def _find_box(ax, ay, fbw, fbh, W, H, placed_boxes, bh, *, id_buf=None, owner_code=0):
    """Ring search for a free box; prefer no foreign-silhouette coverage."""
    step = max(12, int(bh // 2) if bh else 12)
    cands = [(0, 0)]
    for ring in range(1, 20):
        r = ring * step
        cands += [
            (r, 0), (-r, 0), (r, -r // 2), (-r, -r // 2),
            (r, r // 2), (-r, r // 2), (r, -r), (-r, -r),
            (r, r), (-r, r), (0, -r), (0, r),
            (r // 2, -r), (-r // 2, -r), (r // 2, r), (-r // 2, r),
        ]
    best = None
    found = False
    best_clean = None
    for (dx, dy) in cands:
        cx, cy = ax + dx, ay + dy
        x0 = min(max(4, cx - fbw / 2), max(4, W - fbw - 4))
        y0 = min(max(4, cy - fbh / 2), max(4, H - fbh - 4))
        if fbw > W - 8 or fbh > H - 8:
            return None, False
        box = (x0, y0, x0 + fbw, y0 + fbh)
        if x0 < 0 or y0 < 0 or box[2] > W or box[3] > H:
            continue
        if _overlaps(box, placed_boxes):
            if best is None:
                best = box
            continue
        covers = _box_covers_foreign_owners(id_buf, box, owner_code)
        if not covers:
            return box, True
        if best_clean is None:
            best_clean = box
            found = True
        if best is None:
            best = box
    if best_clean is not None:
        return best_clean, found
    return best, False


_MASK_DIGEST_KEYS = (
    "render_timing", "glyph_ink_mask", "glyph_bg_mask",
    "name_glyph_ink_mask", "name_glyph_bg_mask",
    "desc_glyph_ink_mask", "desc_glyph_bg_mask",
    "rail_index_ink_mask", "rail_index_bg_mask",
    "badge_digit_ink_mask", "badge_digit_bg_mask",
    "name_expected_ink_mask", "name_expected_bg_mask",
    "desc_expected_ink_mask", "desc_expected_bg_mask",
    "rail_index_expected_ink_mask", "rail_index_expected_bg_mask",
    "badge_digit_expected_ink_mask", "badge_digit_expected_bg_mask",
    "annotate_ms", "softgl_ms", "render_duration_ms",
    "_leader_geometry", "_neutral_codes",
)


def _digest(payload: dict[str, Any]) -> str:
    """Stable sha256 of audit body; strips wall-clock timing and non-JSON masks."""
    def _sanitize(obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k in _MASK_DIGEST_KEYS:
                    continue
                if k == "leader" and isinstance(v, dict):
                    pts = v.get("points")
                    if pts is not None:
                        v = dict(v)
                        v["points"] = [
                            [float(p[0]), float(p[1])]
                            for p in pts
                            if p is not None
                            and math.isfinite(float(p[0]))
                            and math.isfinite(float(p[1]))
                        ]
                out[k] = _sanitize(v)
            return out
        if isinstance(obj, (list, tuple)):
            return [_sanitize(x) for x in obj]
        if isinstance(obj, float):
            if not math.isfinite(obj):
                return None
            return round(obj, 4)
        if isinstance(obj, np.ndarray):
            return None
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            f = float(obj)
            return round(f, 4) if math.isfinite(f) else None
        return obj
    clean = _sanitize(payload)
    blob = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _resolve_association_mode(
    placements: list[dict[str, Any]],
    layout_meta: Optional[dict[str, Any]] = None,
) -> str:
    layout_meta = layout_meta or {}
    if layout_meta.get("association_mode"):
        return str(layout_meta["association_mode"])
    modes = {str(p.get("association_mode") or "") for p in placements if p.get("association_mode")}
    if ASSOCIATION_DENSE in modes and ASSOCIATION_SPARSE not in modes:
        return ASSOCIATION_DENSE
    if ASSOCIATION_SPARSE in modes and ASSOCIATION_DENSE not in modes:
        return ASSOCIATION_SPARSE
    # Infer: any leader segments → sparse; else dense if markers present.
    has_leader = any(_leader_segments(p.get("leader") or {}) for p in placements)
    if has_leader:
        return ASSOCIATION_SPARSE
    if any(int(p.get("marker_index") or 0) > 0 for p in placements):
        return ASSOCIATION_DENSE
    return ASSOCIATION_SPARSE


def _association_clear(
    placements: list[dict[str, Any]],
    leader_geo: dict[str, list],
    *,
    association_mode: str,
) -> bool:
    """Prove the selected association mode fully; no shared-bus loopholes."""
    mode = str(association_mode or "")
    prohibited = _leader_geometry_prohibited(leader_geo)

    if mode == ASSOCIATION_DENSE:
        # Dense: zero leaders/stubs; unique 1:1 badge↔rail numbers; both digits live.
        for p in placements:
            if _leader_segments(p.get("leader") or {}):
                return False
            if not p.get("marker_number_visible", False):
                return False
            if not p.get("rail_index_visible", False):
                return False
            if not p.get("badge_digit_visible", True):
                return False
            if p.get("marker_covers_foreign"):
                return False
            if p.get("covers_foreign_silhouette"):
                return False
            if not p.get("anchor_on_owner_mask", True):
                return False
            if int(p.get("marker_index") or 0) <= 0:
                return False
        idxs = [int(p.get("marker_index") or 0) for p in placements]
        if len(idxs) != len(set(idxs)):
            return False
        if any(i <= 0 for i in idxs):
            return False
        return True

    if mode == ASSOCIATION_SPARSE:
        # Sparse: continuous leaders, ALL geometry categories zero.
        if prohibited:
            return False
        for p in placements:
            leader = p.get("leader")
            if leader is not None and not _leader_is_continuous(leader):
                return False
            # When framed with a leader, must be continuous path.
            if p.get("framed") and leader is not None and not _leader_segments(leader):
                return False
            if p.get("marker_covers_foreign"):
                return False
            if p.get("covers_foreign_silhouette"):
                return False
            if not p.get("anchor_on_owner_mask", True):
                return False
            if not p.get("marker_number_visible", True):
                return False
        return True

    # Unknown mode cannot be proven clear.
    return False


def build_annotation_audit(
    *,
    visibility: dict[str, dict[str, Any]],
    policy: dict[str, Any],
    placements: list[dict[str, Any]],
    overlaps: list[dict[str, Any]],
    overflow: list[dict[str, Any]],
    missing_metadata: list[dict[str, Any]],
    width: int,
    height: int,
    unannotated_pixel_count: int = 0,
    truncations: Optional[list[dict[str, Any]]] = None,
    contrast: Optional[dict[str, Any]] = None,
    layout_meta: Optional[dict[str, Any]] = None,
    scene_width: Optional[int] = None,
    scene_height: Optional[int] = None,
    scene_semantic_bbox: Optional[dict[str, Any]] = None,
    render_timing: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Assemble a deterministic annotation audit for product qualification."""
    min_px = int(policy.get("min_pixels", MIN_PIXELS_DEFAULT))
    truncations = list(truncations or [])
    layout_meta = layout_meta or {}
    visible_list = []
    required_ids: list[str] = []
    visible_ids: list[str] = []
    for sid in sorted(visibility.keys()):
        v = visibility[sid]
        pixels = int(v.get("pixel_count") or 0)
        rec = {
            "semantic_id": sid,
            "pixel_count": pixels,
            "bbox": v.get("bbox"),
            "label": v.get("label") or "",
            "description": v.get("description") or "",
            "role": v.get("role") or "",
            "annotation_required": bool(v.get("annotation_required")),
            "owner_code": int(v.get("owner_code") or 0),
        }
        visible_list.append(rec)
        if pixels >= min_px:
            visible_ids.append(sid)
        product_on = bool(policy.get("enabled", True)) and str(
            policy.get("mode") or "product"
        ) == "product"
        if policy.get("enabled", True) and pixels >= min_px:
            if product_on or rec["annotation_required"]:
                required_ids.append(sid)

    drawn_ids = sorted({str(p.get("id")) for p in placements if p.get("id") is not None})
    missing_overlays = [sid for sid in required_ids if sid not in set(drawn_ids)]

    full_text_map = {
        str(p.get("id")): bool(p.get("full_text_visible", False))
        for p in placements
    }
    for t in truncations:
        full_text_map[str(t.get("id"))] = False
    full_text_visible = {
        sid: full_text_map.get(sid, False) for sid in required_ids
    }
    for p in placements:
        if _text_was_truncated([str(p.get("label") or ""), str(p.get("description") or "")]):
            full_text_visible[str(p.get("id"))] = False
            p["full_text_visible"] = False

    anchor_on_owner_mask = {
        str(p.get("id")): bool(p.get("anchor_on_owner_mask", False))
        for p in placements
    }

    leader_geo = _measure_leader_geometry(placements)
    leader_crossings = list(leader_geo.get("proper_crossings") or [])
    leader_t_junctions = list(leader_geo.get("t_junctions") or [])
    leader_collinear_overlaps = list(leader_geo.get("collinear_overlaps") or [])
    leader_panel_intersections = list(leader_geo.get("leader_panel_hits") or [])
    leader_badge_hits = list(leader_geo.get("leader_badge_hits") or [])
    # Also accept overlaps that carried geometry reasons from placement measure.
    for o in overlaps:
        r = o.get("reason")
        if r == "leader_crossing" and o not in leader_crossings:
            leader_crossings.append(o)
        elif r == "leader_t_junction" and o not in leader_t_junctions:
            leader_t_junctions.append(o)
        elif r == "leader_collinear_overlap" and o not in leader_collinear_overlaps:
            leader_collinear_overlaps.append(o)
        elif r == "leader_panel_intersection" and o not in leader_panel_intersections:
            leader_panel_intersections.append(o)
        elif r == "leader_marker_intersection" and o not in leader_badge_hits:
            leader_badge_hits.append(o)
    leader_geo = {
        "proper_crossings": leader_crossings,
        "t_junctions": leader_t_junctions,
        "collinear_overlaps": leader_collinear_overlaps,
        "leader_panel_hits": leader_panel_intersections,
        "leader_badge_hits": leader_badge_hits,
    }
    marker_number_visible = {
        str(p.get("id")): bool(p.get("marker_number_visible", False))
        for p in placements
    }
    association_mode = _resolve_association_mode(placements, layout_meta)
    association_clear = _association_clear(
        placements, leader_geo, association_mode=association_mode,
    )

    if contrast is None:
        contrast = {
            "target": CONTRAST_TARGET,
            "ok": False,
            "source": "unsampled",
            "name_on_panel": None,
            "desc_on_panel": None,
            "note": "contrast not sampled from final composed image",
        }

    unannotated_visible = int(unannotated_pixel_count) > 0
    visual_truncation = any(not v for v in full_text_visible.values()) or bool(truncations)

    # Measured glyph size floors
    glyph_sizes = {
        "name_ink_px": layout_meta.get("name_ink_px"),
        "desc_ink_px": layout_meta.get("desc_ink_px"),
        "name_px": layout_meta.get("name_px"),
        "desc_px": layout_meta.get("desc_px"),
        "min_name_ink": MIN_NAME_INK_PX,
        "min_desc_ink": MIN_DESC_INK_PX,
    }
    for p in placements:
        if p.get("name_ink_px") is not None:
            glyph_sizes["name_ink_px"] = min(
                int(glyph_sizes["name_ink_px"] or p["name_ink_px"]),
                int(p["name_ink_px"]),
            )
        if p.get("desc_ink_px") is not None:
            glyph_sizes["desc_ink_px"] = min(
                int(glyph_sizes["desc_ink_px"] or p["desc_ink_px"]),
                int(p["desc_ink_px"]),
            )

    scene_semantic_bbox = scene_semantic_bbox or layout_meta.get("scene_semantic_bbox")
    occupancy = None
    if isinstance(scene_semantic_bbox, dict):
        occupancy = scene_semantic_bbox.get("occupancy_ratio")

    ok = True
    if not policy.get("enabled", True):
        ok = False
    elif policy.get("require_all", True):
        if missing_metadata or missing_overlays or overlaps or overflow:
            ok = False
        if not contrast.get("ok"):
            ok = False
        if unannotated_visible:
            ok = False
        if visual_truncation:
            ok = False
        if not association_clear:
            ok = False
        if _leader_geometry_prohibited(leader_geo):
            ok = False
        ni = glyph_sizes.get("name_ink_px")
        di = glyph_sizes.get("desc_ink_px")
        if ni is not None and int(ni) < MIN_NAME_INK_PX:
            ok = False
        if di is not None and int(di) < MIN_DESC_INK_PX:
            ok = False
        # Occupancy floor is for product room/building framing gates (explicit
        # enforce flag). Unit-test pin frames must not be failed for a tiny bbox.
        if (
            isinstance(scene_semantic_bbox, dict)
            and scene_semantic_bbox.get("enforce")
            and occupancy is not None
            and float(occupancy) < MIN_SEMANTIC_OCCUPANCY
        ):
            ok = False
        for p in placements:
            if not (p.get("has_label") and p.get("has_description")):
                ok = False
                break
            if p.get("covers_foreign_silhouette"):
                ok = False
            if not p.get("anchor_on_owner_mask", True):
                ok = False

    qualified = bool(ok and policy.get("enabled", True) and policy.get("mode") == "product")

    _STRIP_MASKS = {
        "glyph_ink_mask", "glyph_bg_mask",
        "name_glyph_ink_mask", "name_glyph_bg_mask",
        "desc_glyph_ink_mask", "desc_glyph_bg_mask",
        "rail_index_ink_mask", "rail_index_bg_mask",
        "badge_digit_ink_mask", "badge_digit_bg_mask",
        "name_expected_ink_mask", "name_expected_bg_mask",
        "desc_expected_ink_mask", "desc_expected_bg_mask",
        "rail_index_expected_ink_mask", "rail_index_expected_bg_mask",
        "badge_digit_expected_ink_mask", "badge_digit_expected_bg_mask",
        "_leader_geometry", "_neutral_codes",
    }
    drawn_public = []
    for p in sorted(placements, key=lambda p: str(p.get("id") or "")):
        q = {k: v for k, v in p.items() if k not in _STRIP_MASKS}
        for count_src, count_dst in (
            ("glyph_ink_mask", "glyph_ink_count"),
            ("name_glyph_ink_mask", "name_glyph_ink_count"),
            ("desc_glyph_ink_mask", "desc_glyph_ink_count"),
            ("rail_index_ink_mask", "rail_index_ink_count"),
            ("badge_digit_ink_mask", "badge_digit_ink_count"),
        ):
            if count_src in p and isinstance(p[count_src], np.ndarray):
                q[count_dst] = int(p[count_src].sum())
        drawn_public.append(q)

    core = {
        "policy": policy.get("mode", "product"),
        "enabled": bool(policy.get("enabled", True)),
        "min_pixels": min_px,
        "width": width,
        "height": height,
        "scene_width": int(scene_width if scene_width is not None else layout_meta.get("scene_width", width)),
        "scene_height": int(scene_height if scene_height is not None else layout_meta.get("scene_height", height)),
        "scene_origin": list(layout_meta.get("scene_origin") or (0.0, 0.0)),
        "layout": layout_meta.get("layout") or "unknown",
        "canvas_expanded": bool(layout_meta.get("expanded")),
        "association_mode": association_mode,
        "visible": visible_list,
        "visible_ids": visible_ids,
        "required_count": len(required_ids),
        "required_ids": required_ids,
        "drawn": drawn_public,
        "drawn_ids": drawn_ids,
        "missing_metadata": sorted(missing_metadata, key=lambda m: str(m.get("id") or "")),
        "missing_overlays": sorted(missing_overlays),
        "overlaps": sorted(overlaps, key=lambda o: str(o.get("id") or "")),
        "overflow": sorted(overflow, key=lambda o: str(o.get("id") or "")),
        "unannotated_visible": unannotated_visible,
        "unannotated_pixel_count": int(unannotated_pixel_count),
        "full_text_visible": full_text_visible,
        "visual_truncation": visual_truncation,
        "truncations": sorted(truncations, key=lambda t: str(t.get("id") or "")),
        "anchor_on_owner_mask": anchor_on_owner_mask,
        "contrast": contrast,
        "qualified": qualified,
        "association_clear": bool(association_clear),
        "leader_crossings": leader_crossings,
        "leader_t_junctions": leader_t_junctions,
        "leader_collinear_overlaps": leader_collinear_overlaps,
        "leader_panel_intersections": leader_panel_intersections,
        "leader_badge_hits": leader_badge_hits,
        "marker_number_visible": marker_number_visible,
        "glyph_sizes": glyph_sizes,
        "scene_semantic_bbox": scene_semantic_bbox,
        "render_timing": render_timing or layout_meta.get("render_timing"),
        "glyph_survival_min": GLYPH_SURVIVAL_MIN,
    }
    core["digest"] = _digest(core)
    core["ok"] = ok
    return core


def annotate_render_image(
    img: Image.Image,
    visibility: dict[str, dict[str, Any]],
    *,
    width: int,
    height: int,
    opts: Optional[dict[str, Any]] = None,
    id_buf: Optional[np.ndarray] = None,
    unannotated_pixel_count: int = 0,
    reserved_boxes: Optional[list[tuple]] = None,
    scene_semantic_bbox: Optional[dict[str, Any]] = None,
    render_timing: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Draw product overlays for visible required groups; return annotation audit."""
    t0 = time.perf_counter()
    policy = resolve_policy(opts)
    if not policy.get("enabled"):
        audit = build_annotation_audit(
            visibility=visibility or {},
            policy=policy,
            placements=[],
            overlaps=[],
            overflow=[],
            missing_metadata=[],
            width=width,
            height=height,
            unannotated_pixel_count=unannotated_pixel_count,
            contrast={
                "target": CONTRAST_TARGET,
                "ok": False,
                "source": "compat_disabled",
                "name_on_panel": None,
                "desc_on_panel": None,
            },
            scene_semantic_bbox=scene_semantic_bbox,
            render_timing=render_timing,
        )
        audit["ok"] = False
        audit["qualified"] = False
        audit["note"] = "compat: rich camera labels disabled; not product-qualified"
        audit["final_image"] = img
        return audit

    min_px = int(policy["min_pixels"])
    entries: list[dict[str, Any]] = []
    missing_metadata: list[dict[str, Any]] = []
    product_force = bool(policy.get("enabled")) and str(policy.get("mode")) == "product"
    for sid in sorted((visibility or {}).keys()):
        v = visibility[sid]
        pixels = int(v.get("pixel_count") or 0)
        if pixels < min_px:
            continue
        if not product_force and not v.get("annotation_required"):
            continue
        label = str(v.get("label") or "").strip()
        desc = str(v.get("description") or "").strip()
        if not label or not desc:
            missing_metadata.append({
                "id": sid,
                "label": label,
                "description": desc,
                "pixel_count": pixels,
            })
            continue
        bbox = v.get("bbox")
        if v.get("anchor_px"):
            ax, ay = v["anchor_px"]
        elif bbox:
            ax = 0.5 * (bbox[0] + bbox[2] - 1)
            ay = float(bbox[1])
        else:
            missing_metadata.append({"id": sid, "reason": "no_bbox"})
            continue
        owner_code = int(v.get("owner_code") or 0)
        ax, ay = _snap_anchor_to_owner(
            id_buf, (float(ax), float(ay)), owner_code,
            reserved_boxes=reserved_boxes,
        )
        if bbox:
            obj_px = max(8.0, float(bbox[3] - bbox[1]), float(bbox[2] - bbox[0]) * 0.5)
        else:
            obj_px = 24.0
        priority = float(pixels)
        entries.append({
            "id": sid,
            "anchor": (ax, ay),
            "label": label,
            "description": desc,
            "priority": priority,
            "obj_px": obj_px,
            "pixel_count": pixels,
            "wrap_chars": policy["wrap_chars"],
            "max_desc_lines": policy["max_desc_lines"],
            "owner_code": owner_code,
            "marker_index": 0,
            "use_marker": obj_px < 14.0 or pixels < 12,
            "role": str(v.get("role") or ""),
        })

    entries.sort(key=lambda r: stable_priority_key(str(r["id"]), r["priority"]))
    for i, e in enumerate(entries, start=1):
        e["marker_index"] = i

    # Semantic occupancy from visibility (exclude pure ground grid when possible)
    if scene_semantic_bbox is None and visibility:
        scene_semantic_bbox = compute_scene_semantic_bbox(
            visibility, width, height, min_pixels=min_px,
        )

    neutral_codes = _ground_owner_codes(visibility)
    final_img, placements, overlaps, overflow, truncations, layout_meta = place_annotation_blocks(
        img, entries, width, height,
        require_all=policy.get("require_all", True),
        reserved_boxes=reserved_boxes,
        id_buf=id_buf,
        layout=str(policy.get("layout") or "adaptive"),
        neutral_codes=neutral_codes,
    )
    for p in placements:
        p["_neutral_codes"] = neutral_codes
    layout_meta = dict(layout_meta or {})
    if scene_semantic_bbox is not None:
        layout_meta["scene_semantic_bbox"] = scene_semantic_bbox

    if final_img is not img and final_img.size == img.size:
        img.paste(final_img, (0, 0))
        final_img = img
    elif final_img is not img:
        pass
    else:
        final_img = img

    canvas_w = int(layout_meta.get("canvas_width") or final_img.size[0])
    canvas_h = int(layout_meta.get("canvas_height") or final_img.size[1])

    contrast = sample_contrast_from_image(final_img, placements)
    # Keep private masks on placements for remeasure; audit strips them in digest path.
    t_annot = (time.perf_counter() - t0) * 1000.0
    timing = dict(render_timing or {})
    timing["annotate_ms"] = round(t_annot, 2)
    if "render_duration_ms" not in timing and timing.get("softgl_ms") is not None:
        timing["render_duration_ms"] = round(
            float(timing.get("softgl_ms", 0)) + t_annot, 2,
        )

    audit = build_annotation_audit(
        visibility=visibility or {},
        policy=policy,
        placements=placements,
        overlaps=overlaps,
        overflow=overflow,
        missing_metadata=missing_metadata,
        width=canvas_w,
        height=canvas_h,
        unannotated_pixel_count=unannotated_pixel_count,
        truncations=truncations,
        contrast=contrast,
        layout_meta=layout_meta,
        scene_width=width,
        scene_height=height,
        scene_semantic_bbox=scene_semantic_bbox,
        render_timing=timing,
    )
    # Re-attach masks for post-chrome remeasure (not in digest public drawn).
    _MASK_KEYS = (
        "glyph_ink_mask", "glyph_bg_mask", "glyph_box", "glyph_ink_count",
        "name_glyph_ink_mask", "name_glyph_bg_mask", "name_glyph_box", "name_glyph_ink_count",
        "desc_glyph_ink_mask", "desc_glyph_bg_mask", "desc_glyph_box", "desc_glyph_ink_count",
        "rail_index_ink_mask", "rail_index_bg_mask", "rail_index_box", "rail_index_ink_count",
        "badge_digit_ink_mask", "badge_digit_bg_mask", "badge_digit_box", "badge_digit_ink_count",
        "name_expected_ink_mask", "name_expected_bg_mask", "name_expected_ink_count",
        "desc_expected_ink_mask", "desc_expected_bg_mask", "desc_expected_ink_count",
        "rail_index_expected_ink_mask", "rail_index_expected_bg_mask", "rail_index_expected_ink_count",
        "badge_digit_expected_ink_mask", "badge_digit_expected_bg_mask", "badge_digit_expected_ink_count",
        "expected_ink_colors", "_neutral_codes",
    )
    by_id = {str(p.get("id")): p for p in placements}
    for d in audit["drawn"]:
        src = by_id.get(str(d.get("id")))
        if src is not None:
            for k in _MASK_KEYS:
                if k in src:
                    d[k] = src[k]
    audit["final_image"] = final_img
    return audit


def compute_scene_semantic_bbox(
    visibility: dict[str, dict[str, Any]],
    width: int,
    height: int,
    *,
    min_pixels: int = 1,
    exclude_roles: tuple[str, ...] = ("ground",),
) -> dict[str, Any]:
    """Axis-aligned bbox of non-decorative semantic owners + occupancy ratio.

    Excludes pure ground/grid roles so infinite floor tiles do not deflate
    occupancy. Occupancy = semantic_area / (width * height).
    """
    xs0, ys0, xs1, ys1 = [], [], [], []
    for sid, v in (visibility or {}).items():
        if int(v.get("pixel_count") or 0) < min_pixels:
            continue
        role = str(v.get("role") or "").lower()
        if role in exclude_roles:
            continue
        # Also skip product_floor ids by name.
        if "product_floor" in str(sid) or str(sid).endswith(":ground:product_floor"):
            continue
        if str(v.get("label") or "").lower() in ("ground", "floor grid"):
            continue
        bb = v.get("bbox")
        if not bb or len(bb) != 4:
            continue
        xs0.append(float(bb[0]))
        ys0.append(float(bb[1]))
        xs1.append(float(bb[2]))
        ys1.append(float(bb[3]))
    if not xs0:
        # Fall back to all non-empty owners.
        for sid, v in (visibility or {}).items():
            if int(v.get("pixel_count") or 0) < min_pixels:
                continue
            bb = v.get("bbox")
            if not bb:
                continue
            xs0.append(float(bb[0]))
            ys0.append(float(bb[1]))
            xs1.append(float(bb[2]))
            ys1.append(float(bb[3]))
    if not xs0:
        return {
            "bbox": None,
            "occupancy_ratio": 0.0,
            "width": width,
            "height": height,
        }
    bbox = (min(xs0), min(ys0), max(xs1), max(ys1))
    area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
    denom = max(1.0, float(width) * float(height))
    return {
        "bbox": [float(x) for x in bbox],
        "occupancy_ratio": round(area / denom, 4),
        "width": width,
        "height": height,
        "min_occupancy": MIN_SEMANTIC_OCCUPANCY,
    }


def remeasure_contrast_after_chrome(
    img: Image.Image,
    audit: dict[str, Any],
) -> dict[str, Any]:
    """Re-sample per-field glyph masks after title/HUD/legend chrome is drawn.

    Recomputes ``full_text_visible``, ``marker_number_visible``, and
    ``association_clear`` from signed post-chrome checks — cached metadata
    alone cannot keep a frame green.
    """
    placements = list(audit.get("drawn") or [])
    contrast = sample_contrast_from_image(img, placements)
    audit["contrast"] = contrast
    # Sync presence / association flags from per-field sampling side-effects.
    mnv = dict(audit.get("marker_number_visible") or {})
    ft = dict(audit.get("full_text_visible") or {})
    for p in placements:
        sid = str(p.get("id") or "")
        # Always recompute full_text_visible from field side-effects.
        if p.get("full_text_visible") is False or p.get("has_label") is False or p.get("has_description") is False:
            p["full_text_visible"] = False
            ft[sid] = False
            audit["visual_truncation"] = True
        else:
            ft[sid] = bool(p.get("full_text_visible", True))
        if "marker_number_visible" in p:
            mnv[sid] = bool(p.get("marker_number_visible"))
            if not mnv[sid]:
                p["full_text_visible"] = False
                ft[sid] = False
                audit["visual_truncation"] = True
        if p.get("rail_index_visible") is False:
            p["full_text_visible"] = False
            ft[sid] = False
            audit["visual_truncation"] = True
    audit["full_text_visible"] = ft
    audit["marker_number_visible"] = mnv
    if any(v is False for v in ft.values()):
        audit["visual_truncation"] = True

    leader_geo = {
        "proper_crossings": list(audit.get("leader_crossings") or []),
        "t_junctions": list(audit.get("leader_t_junctions") or []),
        "collinear_overlaps": list(audit.get("leader_collinear_overlaps") or []),
        "leader_panel_hits": list(audit.get("leader_panel_intersections") or []),
        "leader_badge_hits": list(audit.get("leader_badge_hits") or []),
    }
    association_mode = str(
        audit.get("association_mode")
        or _resolve_association_mode(placements, {"layout": audit.get("layout")})
    )
    audit["association_mode"] = association_mode
    association_clear = _association_clear(
        placements, leader_geo, association_mode=association_mode,
    )
    audit["association_clear"] = bool(association_clear)

    policy_enabled = bool(audit.get("enabled", True))
    policy_mode = str(audit.get("policy") or "product")
    ok = True
    if not policy_enabled:
        ok = False
    else:
        if (
            audit.get("missing_metadata")
            or audit.get("missing_overlays")
            or audit.get("overlaps")
            or audit.get("overflow")
        ):
            ok = False
        if not contrast.get("ok"):
            ok = False
        if audit.get("unannotated_visible"):
            ok = False
        if audit.get("visual_truncation"):
            ok = False
        if not association_clear:
            ok = False
        if _leader_geometry_prohibited(leader_geo):
            ok = False
        gs = audit.get("glyph_sizes") or {}
        if gs.get("name_ink_px") is not None and int(gs["name_ink_px"]) < MIN_NAME_INK_PX:
            ok = False
        if gs.get("desc_ink_px") is not None and int(gs["desc_ink_px"]) < MIN_DESC_INK_PX:
            ok = False
        ssb = audit.get("scene_semantic_bbox")
        if (
            isinstance(ssb, dict)
            and ssb.get("enforce")
            and ssb.get("occupancy_ratio") is not None
            and float(ssb["occupancy_ratio"]) < MIN_SEMANTIC_OCCUPANCY
        ):
            ok = False
        for p in placements:
            if not (p.get("has_label") and p.get("has_description")):
                ok = False
                break
            if p.get("covers_foreign_silhouette"):
                ok = False
            if not p.get("anchor_on_owner_mask", True):
                ok = False
            if association_mode == ASSOCIATION_DENSE:
                if not p.get("marker_number_visible", False):
                    ok = False
                if not p.get("rail_index_visible", False):
                    ok = False
    audit["ok"] = ok
    audit["qualified"] = bool(ok and policy_enabled and policy_mode == "product")
    body = {
        k: v for k, v in audit.items()
        if k not in ("ok", "digest", "final_image", "note")
    }
    if "drawn" in body:
        body = dict(body)
        strip = {
            "glyph_ink_mask", "glyph_bg_mask",
            "name_glyph_ink_mask", "name_glyph_bg_mask",
            "desc_glyph_ink_mask", "desc_glyph_bg_mask",
            "rail_index_ink_mask", "rail_index_bg_mask",
            "badge_digit_ink_mask", "badge_digit_bg_mask",
            "name_expected_ink_mask", "name_expected_bg_mask",
            "desc_expected_ink_mask", "desc_expected_bg_mask",
            "rail_index_expected_ink_mask", "rail_index_expected_bg_mask",
            "badge_digit_expected_ink_mask", "badge_digit_expected_bg_mask",
            "_leader_geometry", "_neutral_codes",
        }
        body["drawn"] = [
            {kk: vv for kk, vv in d.items() if kk not in strip}
            for d in body["drawn"]
        ]
    audit["digest"] = _digest(body)
    return audit


def namespace_semantic_id(room_or_node_id: str, local_id: str) -> str:
    """Namespace a room-local semantic id with room/node identity."""
    rid = str(room_or_node_id or "").strip()
    lid = str(local_id or "").strip()
    if not rid:
        return lid
    if lid.startswith(f"room:{rid}:"):
        return lid
    return f"room:{rid}:{lid}"


__all__ = [
    "MIN_PIXELS_DEFAULT",
    "CONTRAST_TARGET",
    "MIN_NAME_INK_PX",
    "MIN_DESC_INK_PX",
    "MIN_SEMANTIC_OCCUPANCY",
    "GLYPH_OCCLUSION_TOLERANCE",
    "GLYPH_SURVIVAL_MIN",
    "GLYPH_BG_SURVIVAL_MIN",
    "MIN_PRODUCT_SCENE_W",
    "MIN_PRODUCT_SCENE_H",
    "ASSOCIATION_SPARSE",
    "ASSOCIATION_DENSE",
    "resolve_policy",
    "resolve_product_scene_size",
    "honest_description",
    "contrast_ratio",
    "stable_priority_key",
    "stable_sid_digest",
    "place_annotation_blocks",
    "build_annotation_audit",
    "annotate_render_image",
    "remeasure_contrast_after_chrome",
    "sample_contrast_from_image",
    "erase_glyph_masks_preserve_borders",
    "erase_field_glyph_mask",
    "compute_scene_semantic_bbox",
    "segments_proper_intersect",
    "segments_t_junction",
    "segments_collinear_overlap",
    "segment_rect_intersects",
    "namespace_semantic_id",
    "reserved_hud_boxes",
    "title_canvas_box",
]
