"""
Location Grid Handler — Generate multi-cell location reference images.

Model chain: google/nano-banana-2-lite -> fallback google/nano-banana-pro
(northstar: the location grid generates on nano banana, consistent with
the frame chain).
Aspect: 16:9 | Resolution: 1K.

Grid modes (control variable 1 — ``MORPHEUSWIRE_LOCATION_GRID_MODE``):
  * ``spatial_tour_2x3`` / ``21:9`` (default, Morpheuswire.io.md) — six-dir
    photo tour on a **21:9 even 2×3** canvas. Cell keys match Story Atom
    ``northwest|north|northeast|southwest|south|southeast`` for
    ``frame.camera_facing_direction``.
  * ``shot_spectrum_3x3`` — legacy 9-cell orbiting shot spectrum.
  * ``cardinal_2x2`` — legacy NORTH/EAST/WEST/SOUTH directional grid.

Previs (control variable 2 — ``MORPHEUSWIRE_LOCATION_PREVIS``):
  * ``solid_lit`` (default) — media3d solid-lit multi-structure skeleton
  * ``off`` — text-only location gen (legacy; stock-prone)

Frame pointer (control variable 3) lives in reference_collector:
  maps frame shot_type / camera_facing / camera_setup → spectrum cell.

Input: Location definition + preset template + optional floorplan/seed.
Output: Single composite grid image + per-cell variants under locations/variants/.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

from media.paths import (
    location_grid_guide_path,
    location_grid_provenance_path,
    location_photo_grid_path,
    location_variant_path,
)
from pipeline.media_style import (
    resolve_media_style_prefix,
    strip_leading_media_style_prefix,
)
from pipeline.spatial.location_contract import (
    CARDINAL_2X2,
    CARDINAL_SPECS,
    SHOT_SPECTRUM_3X3,
    SHOT_SPECTRUM_SPECS,
    SIX_DIR_VIEW_KEYS,
    SPATIAL_TOUR_2X3,
    SPATIAL_TOUR_SPECS,
    normalize_location_grid_mode,
)

from .base import BaseHandler, classify_replicate_error
from .models import (
    MODEL_ROUTES,
    RESOLUTION_SPECS,
    LocationGridInput,
    LocationGridOutput,
)

try:
    from observability.api_call_logger import generation_ledger
except Exception:  # noqa: BLE001 - ledger capture is optional observability
    from contextlib import contextmanager

    @contextmanager
    def generation_ledger(**_kwargs):  # type: ignore[misc]
        yield

logger = logging.getLogger("pipeline.handlers.location_grid")

_DIRECTION_PANEL_ORDER: dict[str, tuple[int, int]] = {
    spec.key: (spec.column, spec.row) for spec in CARDINAL_SPECS
}

# ── Shot-spectrum 3×3 (wide/mid/close × high/eye/low) ─────────────
# Granular interior coverage so frames can pull view_wide_eye / view_close_low
# etc. instead of only N/E/W/S. Previs stitches ~2K; photo grid targets ~4K cells.
_SPECTRUM_PANEL_ORDER: dict[str, tuple[int, int]] = {
    spec.key: (spec.column, spec.row) for spec in SHOT_SPECTRUM_SPECS
}
# Previs (~2K wide): 3*640 + 4*12 = 1968
_SS_PREV_SEP = 12
_SS_PREV_CELL_W = 640
_SS_PREV_CELL_H = 360
_SS_PREV_CANVAS_W = _SS_PREV_SEP * 4 + _SS_PREV_CELL_W * 3  # 1968
_SS_PREV_CANVAS_H = _SS_PREV_SEP * 4 + _SS_PREV_CELL_H * 3  # 1128
# Photo target (~4K-class cells): 3*1280 + 4*16 = 3904
_SS_PHOTO_SEP = 16
_SS_PHOTO_CELL_W = 1280
_SS_PHOTO_CELL_H = 720
_SS_PHOTO_CANVAS_W = _SS_PHOTO_SEP * 4 + _SS_PHOTO_CELL_W * 3  # 3904
_SS_PHOTO_CANVAS_H = _SS_PHOTO_SEP * 4 + _SS_PHOTO_CELL_H * 3  # 2224
_SS_LABEL_BAND = 36

# Shot optics live in pipeline.spatial.spectrum_grid (orbiting azimuth + scale/height).
# Re-export local aliases for any legacy callers that read these constants.
from pipeline.spatial.spectrum_grid import (  # noqa: E402
    SPECTRUM_HEIGHT_Y as _SS_HEIGHT,
    SPECTRUM_SHOT_OPTICS as _SS_SHOT_OPTICS,
)


def location_grid_mode(template_type: str = "") -> str:
    """Active location-grid mode (Morpheuswire.io.md location_reference_handler).

    Control variable 1 — ``MORPHEUSWIRE_LOCATION_GRID_MODE``:
      * ``spatial_tour_2x3`` / ``21:9`` / ``2x3`` (default) — six-dir photo tour
      * ``shot_spectrum_3x3`` — legacy 9-cell shot spectrum
      * ``cardinal_2x2`` — legacy N/E/W/S only

    ``template_type`` of ``interior`` / ``exterior`` / ``spatial_tour`` forces
    the product 2×3 tour so sublocation grids always match Story Atom view slices.
    """
    import os

    raw = (
        os.getenv("MORPHEUSWIRE_LOCATION_GRID_MODE") or SPATIAL_TOUR_2X3
    ).strip().lower()
    tt = (template_type or "").strip().lower()
    if tt in {
        "spatial_tour",
        "spatial_tour_2x3",
        "21:9",
        "2x3",
        "photo_tour",
        "interior",
        "exterior",
        "int",
        "ext",
    }:
        return SPATIAL_TOUR_2X3
    if tt in {"shot_spectrum", "spectrum", SHOT_SPECTRUM_3X3}:
        return SHOT_SPECTRUM_3X3
    if tt in {"cardinal", CARDINAL_2X2, "directional"}:
        return CARDINAL_2X2
    return normalize_location_grid_mode(raw)


def location_previs_enabled() -> bool:
    """Whether solid-lit Media3D / SpatialLang previs conditions the location grid.

    Northstar: ``is spatial active?`` — default **off** until spatial outputs
    improve. When off, locations use the bypass path (base still + nano-banana
    grid from graph prose, no rough skeleton).

    ``MORPHEUSWIRE_LOCATION_PREVIS``: off|0|false (default) | solid_lit|on|1.
    """
    import os

    try:
        from pipeline.spatial.runtime_defaults import ensure_pipeline_visual_standards

        ensure_pipeline_visual_standards()
    except Exception:  # noqa: BLE001
        pass
    raw = (os.getenv("MORPHEUSWIRE_LOCATION_PREVIS") or "off").strip().lower()
    return raw not in {"off", "0", "false", "none", "disabled", "text_only"}


def location_previs_layout() -> str:
    """Layout of the solid-lit build-up skeleton.

    Northstar (Morpheuswire.io.md): previs grid is **21:9 / 2×3** matching the
    photo tour (six even cells). Legacy spectrum/orbit remain opt-in only.

    ``MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT``:
      * ``tour`` / ``2x3`` / ``21:9`` / ``match_photo`` (default) — six-dir tour
      * ``spectrum`` — legacy 3×3 shot spectrum
      * ``orbit`` — legacy direction-ring skeleton
    """
    import os

    raw = (os.getenv("MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT") or "tour").strip().lower()
    if raw in {"orbit", "orbit_facing", "orbit_facing_3x3", "direction", "cardinal_ring"}:
        return "orbit"
    if raw in {"spectrum", "shot_spectrum", "3x3"}:
        return "spectrum"
    # tour | 2x3 | 21:9 | match_photo | photo | default
    return "tour"


def location_prompt_density() -> str:
    """How verbose the photo-grid text is (control for spatial vs prose fight).

    ``MORPHEUSWIRE_LOCATION_PROMPT_DENSITY``:
      * ``full`` — legacy long base prompt + full panel prose + text form
      * ``slim`` — short domain/materials only; no cardinal shells; short cells
      * ``skeleton_first`` (recommended with previs) — skeleton is spatial
        authority; text only domain/materials/forbidden tropes
    """
    import os

    # Default skeleton_first: solid-lit previs owns placement; long prose was
    # inventing alternate room massing (stock / ungrounded sets).
    raw = (os.getenv("MORPHEUSWIRE_LOCATION_PROMPT_DENSITY") or "skeleton_first").strip().lower()
    if raw in {"full", "legacy", "verbose"}:
        return "full"
    if raw in {"slim", "short", "minimal"}:
        return "slim"
    if raw in {"skeleton_first", "skeleton", "previs_first", "structure_first"}:
        return "skeleton_first"
    return "skeleton_first"


def slim_location_base_prompt(
    *,
    location_id: str,
    location_seed: dict | None = None,
    world_lock_snip: str = "",
    name: str = "",
) -> str:
    """Short material/domain base — deliberately omits layout/furniture coords.

    Use when solid-lit previs carries placement; long prose tends to invent a
    different room massing that fights the skeleton.
    """
    seed = location_seed if isinstance(location_seed, dict) else {}
    bits: list[str] = []
    nm = (name or str(seed.get("name") or "") or location_id).strip()
    if nm:
        bits.append(nm)
    arch = str(seed.get("architecture_style") or "").strip()
    if arch:
        bits.append(arch[:180])
    mats = str(seed.get("appearance") or seed.get("description") or "").strip()
    if mats:
        bits.append(mats[:120])
    structs = str(seed.get("structures") or "").strip()
    if structs:
        bits.append(f"set pieces: {structs[:140]}")
    if world_lock_snip:
        bits.append(world_lock_snip[:220])
    bits.append(
        "Finished empty set only. Materials and domain from text; "
        "spatial placement from the attached 3D skeleton when present."
    )
    return ". ".join(b for b in bits if b)


def spectrum_shot_keys() -> tuple[str, ...]:
    """Stable left-to-right, top-to-bottom order of spectrum cell keys."""
    return tuple(_SPECTRUM_PANEL_ORDER.keys())


def resolve_frame_shot_spectrum_key(frame: object | None) -> str:
    """Map frame camera fields → spectrum cell key (control variable 3).

    Scale (wide|mid|close) from ``shot_type`` / ``camera_setup`` / shot prose.
    Height (high|eye|low) from ``camera_facing`` (above/low) and setup text.
    Default: ``mid_eye``.
    """
    if frame is None:
        return "mid_eye"

    shot = " ".join(
        str(getattr(frame, k, "") or "")
        for k in ("shot_type", "camera_setup", "shot_description", "narrative_beat")
    ).lower()
    facing = (
        str(getattr(frame, "camera_facing", "") or "")
        .strip()
        .lower()
        .replace("camera_facing_", "")
    )

    # Scale
    if any(
        t in shot
        for t in (
            "extreme_close",
            "extreme close",
            "ecu",
            "close_up",
            "close-up",
            "closeup",
            "tight",
            "detail",
            "insert",
        )
    ):
        scale = "close"
    elif any(
        t in shot
        for t in (
            "extreme_wide",
            "extreme wide",
            "establishing",
            "wide shot",
            "wide_shot",
            "long shot",
            "long_shot",
            "master",
            "full shot",
            "full_shot",
        )
    ) or shot.strip() in {"wide", "ews", "ws", "ls"}:
        scale = "wide"
    elif any(t in shot for t in ("medium", "mid shot", "mid_shot", "ms", "waist", "cowboy")):
        scale = "mid"
    else:
        # bare tokens
        if "close" in shot and "wide" not in shot:
            scale = "close"
        elif "wide" in shot:
            scale = "wide"
        else:
            scale = "mid"

    # Height
    if facing in {"above", "high", "overhead", "top"} or any(
        t in shot for t in ("high angle", "high_angle", "overhead", "bird's eye", "birds eye", "crane down")
    ):
        height = "high"
    elif facing in {"low", "below", "worm"} or any(
        t in shot for t in ("low angle", "low_angle", "worm's eye", "worms eye", "from below")
    ):
        height = "low"
    else:
        height = "eye"

    key = f"{scale}_{height}"
    return key if key in _SPECTRUM_PANEL_ORDER else "mid_eye"


_SS_SCALE_ORDER = ("wide", "mid", "close")
_SS_HEIGHT_ORDER = ("high", "eye", "low")

_SS_PANEL_VIEW_DESC: dict[str, str] = {
    "wide_high": (
        "WIDE HIGH-ANGLE from NORTHWEST — elevated camera looking SE into the room; "
        "maximum architectural context, ceiling plane and full floor footprint visible"
    ),
    "mid_high": (
        "MEDIUM HIGH-ANGLE from NORTH — elevated camera looking south into room massing; "
        "furniture clusters and wall architecture readable"
    ),
    "close_high": (
        "CLOSE HIGH-ANGLE from NORTHEAST — elevated tight coverage looking SW onto a key "
        "landmark cluster; material and prop density dominate"
    ),
    "wide_eye": (
        "WIDE EYE-LEVEL from WEST — camera at standing eye height looking east; full room "
        "volume, opposing walls and circulation readable"
    ),
    "mid_eye": (
        "MEDIUM EYE-LEVEL from NORTH — hero mid coverage looking south; mid-distance "
        "furniture and wall detail balanced"
    ),
    "close_eye": (
        "CLOSE EYE-LEVEL from EAST — tight coverage looking west onto primary workstation / "
        "focal landmark; shallow environmental context, high material fidelity"
    ),
    "wide_low": (
        "WIDE LOW-ANGLE from SOUTHWEST — camera near floor looking NE/up; ceiling architecture, "
        "tall volumes, and room scale emphasized"
    ),
    "mid_low": (
        "MEDIUM LOW-ANGLE from SOUTH — low camera looking north; furniture undersides and "
        "vertical structure emphasized"
    ),
    "close_low": (
        "CLOSE LOW-ANGLE from SOUTHEAST — low tight coverage looking NW onto a landmark base / "
        "floor interface; dramatic scale on nearby props"
    ),
}

_SS_POSITION_LABEL: dict[str, str] = {
    "wide_high": "Top-left",
    "mid_high": "Top-center",
    "close_high": "Top-right",
    "wide_eye": "Middle-left",
    "mid_eye": "Middle-center",
    "close_eye": "Middle-right",
    "wide_low": "Bottom-left",
    "mid_low": "Bottom-center",
    "close_low": "Bottom-right",
}

_SPATIAL_TOUR_PANEL_ORDER: dict[str, tuple[int, int]] = {
    spec.key: (spec.column, spec.row) for spec in SPATIAL_TOUR_SPECS
}
_SPATIAL_TOUR_CANVAS_W = 2100
_SPATIAL_TOUR_CANVAS_H = 900
_SPATIAL_TOUR_SEP = 16


# ── Canonical stitched-grid geometry (cardinal 2×2) ───────────────
# Single source of truth shared by the WRITER (render_rough_floorplan_grid, which
# stitches the engine's four cardinal renders into the skeleton fed to nano-banana)
# and the READER (extract_directional_location_variants, which cuts the returned
# grid back into four cells). Because we control the input layout AND instruct the
# model to preserve it, dissection is deterministic: cells are computed from these
# constants and ratio-scaled to the returned image's actual size.
#
# Cells are sized so the overall canvas is ~16:9 (matching nano-banana's output
# aspect), with a bold separator band between/around cells that gives the model a
# visual cue to preserve and gives the cutter clean, known boundaries.
_GRID_SEP_PX = 16            # bold separator / outer border bar width
_GRID_CELL_W = 744           # per-cell width
_GRID_CELL_H = 408           # per-cell height
_GRID_LABEL_BAND_PX = 44     # corner label-chip band, inset out during dissection
_GRID_SEP_COLOR = (8, 10, 14)
_GRID_LABEL_BG = (0, 0, 0)
_GRID_LABEL_FG = (255, 255, 255)
# Canvas = border + cell + sep + cell + border on each axis → 1536 x 864 (16:9).
_GRID_CANVAS_W = _GRID_SEP_PX * 3 + _GRID_CELL_W * 2
_GRID_CANVAS_H = _GRID_SEP_PX * 3 + _GRID_CELL_H * 2


def _cell_box(col: int, row: int) -> tuple[int, int, int, int]:
    """Return the (left, top, right, bottom) of cell (col, row) at full canvas
    resolution, per the canonical stitched-grid geometry. Shared by the stitcher
    and the dissector so writer and reader can never desync."""
    left = _GRID_SEP_PX + col * (_GRID_CELL_W + _GRID_SEP_PX)
    top = _GRID_SEP_PX + row * (_GRID_CELL_H + _GRID_SEP_PX)
    return left, top, left + _GRID_CELL_W, top + _GRID_CELL_H


def _spectrum_cell_box(
    col: int, row: int, *, cell_w: int, cell_h: int, sep: int
) -> tuple[int, int, int, int]:
    left = sep + col * (cell_w + sep)
    top = sep + row * (cell_h + sep)
    return left, top, left + cell_w, top + cell_h


def _write_grid_provenance(
    *,
    grid_path: Path,
    location_id: str,
    variants_dir: Path,
    out: dict[str, dict[str, str]],
    grid_mode: str,
    grid_role: str = "",
    cut_geometry: str = "",
) -> None:
    """Record which cutter produced these cells.

    ``grid_mode`` alone is ambiguous: BOTH the separator-based tour cutter and
    the even-cell product cutter stamp ``spatial_tour_2x3``, but their cell
    boxes differ. A lazy repair that trusts grid_mode can therefore cut an
    older separator-layout plate with even-cell geometry and produce six
    subtly-wrong crops. ``cut_geometry`` names the actual geometry so a
    repair path can refuse when it cannot prove a match.
    """
    try:
        from .reference_pack import _sha256

        digest = _sha256(grid_path)
        if digest:
            role = str(grid_role or "").strip().lower()
            payload = {
                "location_id": str(location_id),
                "grid_primary": grid_path.name,
                "grid_sha256": digest,
                "grid_mode": grid_mode,
                "cut_geometry": str(cut_geometry or "").strip() or None,
                "grid_role": role or None,
                "cut_at": datetime.now(timezone.utc).isoformat(),
                "cells": sorted(info["tag"] for info in out.values()),
            }
            # Canonical sidecar (interior/default drives Studio spectrum cells).
            if role in {"", "interior"}:
                sidecar = variants_dir / Path(location_grid_provenance_path(location_id)).name
                sidecar.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            # Role-specific sidecar for dual exterior/interior composites.
            if role in {"exterior", "interior"}:
                role_sidecar = variants_dir / f"{location_id}_{role}.grid.json"
                role_sidecar.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001 - provenance is additive; never break the cut
        logger.warning("grid provenance sidecar write failed for %s", location_id, exc_info=True)


def _detect_grid_mode_from_image(grid_path: Path) -> str:
    """Heuristic: prefer spectrum when aspect is wide 3×3-class or env default."""
    try:
        with Image.open(grid_path) as im:
            w, h = im.size
        # Spectrum target ~1.75; cardinal stitched ~1.78 but 2×2 cells look
        # squarer per cell. Prefer provenance sidecar when present.
        sidecar = grid_path.parent.parent / "variants" / Path(
            location_grid_provenance_path(grid_path.stem.replace("_grid", ""))
        ).name
        # Fall through to env mode — extraction always knows intended mode
        # from the writer path; this is only for lazy re-cuts.
    except Exception:  # noqa: BLE001
        pass
    return location_grid_mode()


def _location_grid_project_layout(grid_path: Path) -> tuple[Path, Path]:
    """Return ``(variants_dir, contact_dir)`` for a location-grid primary.

    Ensemble writes grids at ``locations/{id}_grid.png``; the legacy primary
    path is ``locations/primary/{id}.png``. Both must land dissected cells in
    the canonical ``locations/variants/`` directory (see media.paths).
    """
    path = Path(grid_path).resolve()
    parent = path.parent
    if parent.name == "primary" and parent.parent.name == "locations":
        locations_dir = parent.parent
    elif parent.name == "locations":
        locations_dir = parent
    else:
        # Best-effort: treat parent as locations-like.
        locations_dir = parent
    variants_dir = locations_dir / "variants"
    contact_dir = locations_dir.parent / "logs"
    return variants_dir, contact_dir


# Northstar: frame.camera_facing_direction selects one of six sublocation view
# PNGs. Product grid cells ARE those keys; spectrum aliases remain for legacy.
SIX_DIR_KEYS = SIX_DIR_VIEW_KEYS

# Legacy spectrum orbit cell → six-dir frame pointer (older artifacts only).
SIX_DIR_FROM_SPECTRUM: dict[str, str] = {
    "northwest": "wide_high",
    "north": "mid_eye",
    "northeast": "close_high",
    "southeast": "close_low",
    "south": "mid_low",
    "southwest": "wide_low",
}
_FACING_LABELS: dict[str, str] = {
    "northwest": "Northwest",
    "north": "North",
    "northeast": "Northeast",
    "southeast": "Southeast",
    "south": "South",
    "southwest": "Southwest",
    "west": "West",
    "east": "East",
    "nw": "Northwest",
    "n": "North",
    "ne": "Northeast",
    "se": "Southeast",
    "s": "South",
    "sw": "Southwest",
    "w": "West",
    "e": "East",
    "wide_high": "Northwest",
    "mid_high": "North",
    "close_high": "Northeast",
    "wide_eye": "West",
    "mid_eye": "North",
    "close_eye": "East",
    "wide_low": "Southwest",
    "mid_low": "South",
    "close_low": "Southeast",
    "birds_eye": "Birds-eye",
    "establishing_wide": "Establishing Wide",
    "north_wide": "North Wide",
}


def _location_display_name(grid_path: Path, location_id: str) -> str:
    """Best-effort location/sublocation name from graph-v5 for glass tags."""
    variants_dir, _ = _location_grid_project_layout(grid_path)
    project_dir = variants_dir.parent.parent
    for rel in ("graph/narrative_graph.v5.json", "graph/narrative_graph.json"):
        path = project_dir / rel
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(data, dict):
            continue
        for coll_name in ("locations", "sublocations"):
            collections = data.get(coll_name) or []
            if isinstance(collections, dict):
                node = collections.get(location_id)
                if isinstance(node, dict):
                    name = str(node.get("name") or location_id).strip()
                    if name:
                        return name
                continue
            for node in collections if isinstance(collections, list) else []:
                if not isinstance(node, dict):
                    continue
                if str(node.get("location_id") or node.get("id") or "").strip() == location_id:
                    name = str(node.get("name") or location_id).strip()
                    if name:
                        return name
    return location_id


def _facing_label_for_cell_key(cell_key: str) -> str:
    raw = str(cell_key or "").strip().lower()
    if raw.startswith("exterior_"):
        raw = raw[len("exterior_") :]
    if raw in _FACING_LABELS:
        return _FACING_LABELS[raw]
    # Humanize shot keys that are not compass facings.
    return " ".join(part.capitalize() for part in re.sub(r"[_\-]+", " ", raw).split() if part)


def _publish_six_dir_aliases(
    location_id: str,
    variants_dir: Path,
    out: dict[str, dict[str, str]],
) -> None:
    """Copy spectrum cells onto six-dir paths for frame.camera_facing_direction."""
    import shutil

    for six_dir, spectrum_key in SIX_DIR_FROM_SPECTRUM.items():
        if six_dir in out:
            continue
        source_info = out.get(spectrum_key) or out.get(f"exterior_{spectrum_key}")
        if not isinstance(source_info, dict):
            continue
        source = Path(str(source_info.get("path") or ""))
        if not source.is_file():
            continue
        dest = variants_dir / Path(location_variant_path(location_id, six_dir)).name
        try:
            if source.resolve() != dest.resolve():
                shutil.copy2(source, dest)
        except Exception:  # noqa: BLE001
            logger.warning(
                "six-dir alias copy failed %s → %s", source.name, dest.name, exc_info=True
            )
            continue
        out[six_dir] = {"path": str(dest), "tag": dest.name}


def _tag_location_variant_pngs(
    grid_path: Path,
    location_id: str,
    out: dict[str, dict[str, str]],
) -> None:
    """Burn ``{location.name} — {facing}`` onto dissected location view PNGs.

    Soft-fails: tagging must never break grid extraction. Frames resolve these
    tagged cells via camera_facing_direction (Story Atom northstar).

    force=True because a cutter always writes FRESH crop bytes over whatever
    was at that path. With force=False the tag manifest short-circuits on the
    path it already lists, so a re-cut (the lazy repair path, or a regenerated
    grid) left the new crop untagged while the manifest still claimed it was
    tagged -- an unlabelled cell that nothing would ever re-label. The manifest
    exists to stop double-tagging the SAME bytes, and these are not the same
    bytes.
    """
    if not out:
        return
    name = _location_display_name(grid_path, location_id)
    variants_dir, _ = _location_grid_project_layout(grid_path)
    project_dir = variants_dir.parent.parent
    try:
        from media.image_tagger import tag_image
    except Exception:  # noqa: BLE001
        return
    for cell_key, info in list(out.items()):
        if not isinstance(info, dict):
            continue
        path = Path(str(info.get("path") or ""))
        if not path.is_file():
            continue
        facing = _facing_label_for_cell_key(cell_key)
        label = f"{name} — {facing}" if facing else name
        try:
            tag_image(path, label, project_dir, force=True)
        except Exception:  # noqa: BLE001
            logger.warning("location variant tag failed for %s", path.name, exc_info=True)


def _finalize_location_variant_cuts(
    grid_path: Path,
    location_id: str,
    out: dict[str, dict[str, str]],
    *,
    publish_six_dir: bool = True,
) -> dict[str, dict[str, str]]:
    """After cell crops: publish six-dir aliases (spectrum) and glass-tag PNGs."""
    variants_dir, _ = _location_grid_project_layout(grid_path)
    if publish_six_dir:
        _publish_six_dir_aliases(location_id, variants_dir, out)
    return out


def extract_location_variants(
    grid_path: Path, location_id: str, *, grid_mode: str | None = None
) -> dict[str, dict[str, str]]:
    """Dispatch tagger: spatial 2×3, spectrum 3×3, or cardinal 2×2."""
    mode = grid_mode or location_grid_mode()
    if mode == SPATIAL_TOUR_2X3:
        return extract_spatial_tour_location_variants(grid_path, location_id)
    if mode == "shot_spectrum_3x3":
        return extract_spectrum_location_variants(grid_path, location_id)
    return extract_directional_location_variants(grid_path, location_id)


def extract_spectrum_location_variants(
    grid_path: Path, location_id: str
) -> dict[str, dict[str, str]]:
    """TAGGER — split a generated 3×3 shot-spectrum location grid.

    Cells follow :data:`_SPECTRUM_PANEL_ORDER` (wide/mid/close × high/eye/low).
    Geometry is the photo-target canvas (``_SS_PHOTO_*``) ratio-scaled to the
    returned image size so writer/reader never desync.
    """
    variants_dir, contact_dir = _location_grid_project_layout(grid_path)
    variants_dir.mkdir(parents=True, exist_ok=True)

    out: dict[str, dict[str, str]] = {}
    with Image.open(grid_path) as grid:
        width, height = grid.size
        sx = width / float(_SS_PHOTO_CANVAS_W)
        sy = height / float(_SS_PHOTO_CANVAS_H)
        inset_x = max(2, round(_SS_LABEL_BAND * sx * 0.85))
        inset_y = max(2, round(_SS_LABEL_BAND * sy * 0.85))

        for shot_key, (col, row) in _SPECTRUM_PANEL_ORDER.items():
            l, t, r, b = _spectrum_cell_box(
                col, row, cell_w=_SS_PHOTO_CELL_W, cell_h=_SS_PHOTO_CELL_H, sep=_SS_PHOTO_SEP
            )
            left = round(l * sx) + inset_x
            top = round(t * sy) + inset_y
            right = round(r * sx) - inset_x
            bottom = round(b * sy) - inset_y
            if right <= left or bottom <= top:
                left, top, right, bottom = (
                    round(l * sx),
                    round(t * sy),
                    round(r * sx),
                    round(b * sy),
                )

            crop = grid.crop((left, top, right, bottom))
            out_path = variants_dir / Path(location_variant_path(location_id, shot_key)).name
            crop.save(out_path)
            tag = out_path.name
            try:
                from observability.continuity_report import (
                    CP_LOCATION_GRID_CUT,
                    SRC_MECHANICAL,
                    record_contact,
                )

                record_contact(
                    CP_LOCATION_GRID_CUT,
                    source=SRC_MECHANICAL,
                    report_dir=contact_dir,
                    location_id=str(location_id),
                    direction=shot_key,
                    shot_key=shot_key,
                    grid_mode="shot_spectrum_3x3",
                    variant=tag,
                )
            except Exception:  # noqa: BLE001
                pass
            out[shot_key] = {"path": str(out_path), "tag": tag}

    _write_grid_provenance(
        grid_path=grid_path,
        location_id=location_id,
        variants_dir=variants_dir,
        out=out,
        grid_mode="shot_spectrum_3x3",
    )
    return _finalize_location_variant_cuts(grid_path, location_id, out, publish_six_dir=True)


def extract_spatial_tour_location_variants(
    grid_path: Path, location_id: str
) -> dict[str, dict[str, str]]:
    """Cut the Northstar spatial-active 2×3 / 21:9 location tour."""
    variants_dir, contact_dir = _location_grid_project_layout(grid_path)
    variants_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, dict[str, str]] = {}
    with Image.open(grid_path) as grid:
        width, height = grid.size
        sx = width / float(_SPATIAL_TOUR_CANVAS_W)
        sy = height / float(_SPATIAL_TOUR_CANVAS_H)
        for shot_key, (col, row) in _SPATIAL_TOUR_PANEL_ORDER.items():
            usable_w = _SPATIAL_TOUR_CANVAS_W - _SPATIAL_TOUR_SEP * 4
            usable_h = _SPATIAL_TOUR_CANVAS_H - _SPATIAL_TOUR_SEP * 3
            cell_w = usable_w // 3
            cell_h = usable_h // 2
            base_left = _SPATIAL_TOUR_SEP + col * (cell_w + _SPATIAL_TOUR_SEP)
            base_top = _SPATIAL_TOUR_SEP + row * (cell_h + _SPATIAL_TOUR_SEP)
            left = round(base_left * sx)
            top = round(base_top * sy)
            right = round((base_left + cell_w) * sx)
            bottom = round((base_top + cell_h) * sy)
            inset = max(2, round(18 * min(sx, sy)))
            crop = grid.crop((left + inset, top + inset, right - inset, bottom - inset))
            out_path = variants_dir / Path(location_variant_path(location_id, shot_key)).name
            crop.save(out_path)
            tag = out_path.name
            out[shot_key] = {"path": str(out_path), "tag": tag}
            try:
                from observability.continuity_report import (
                    CP_LOCATION_GRID_CUT,
                    SRC_MECHANICAL,
                    record_contact,
                )

                record_contact(
                    CP_LOCATION_GRID_CUT,
                    source=SRC_MECHANICAL,
                    report_dir=contact_dir,
                    location_id=str(location_id),
                    direction=shot_key,
                    shot_key=shot_key,
                    grid_mode=SPATIAL_TOUR_2X3,
                    cut_geometry="spatial_tour_2x3",
                    variant=tag,
                )
            except Exception:  # noqa: BLE001
                pass
    _write_grid_provenance(
        grid_path=grid_path,
        location_id=location_id,
        variants_dir=variants_dir,
        out=out,
        grid_mode=SPATIAL_TOUR_2X3,
        cut_geometry="spatial_tour_separators",
    )
    # Spatial tour already uses cardinal keys; still glass-tag each cell.
    return _finalize_location_variant_cuts(grid_path, location_id, out, publish_six_dir=False)
    """TAGGER — split + label a generated 2x2 directional location grid.

    This is the deterministic tagger for the directional integration:

    (a) split the generated 2x2 grid PNG into the four cardinal panels per
        :data:`_DIRECTION_PANEL_ORDER` (north=TL, east=TR, west=BL, south=BR),
        cropping inward to drop the title banner and the small directional labels;
    (b) save each crop as the canonical tagged artifact
        ``locations/variants/{location_id}_{north|east|west|south}.png``;
    (c) TAG each split with one deterministic mechanical record via
        :func:`observability.continuity_report.record_contact`
        (``CP_LOCATION_GRID_CUT`` / ``SRC_MECHANICAL``, carrying
        ``location_id``/``direction``/``variant``);
    (d) return a mapping ``{direction: {"path": <abs path str>, "tag": <variant filename>}}``
        so a downstream pass can resolve a split by ``(location_id, direction)``;
    (e) write the ``locations/variants/{location_id}.grid.json`` provenance
        sidecar recording the sha256 of the grid primary the cells were cut
        from (content-addressed freshness for the per-frame reader).

    The location grid includes labels and a title banner near the panel edges.
    We crop inward on all sides so the downstream frame pipeline gets clean
    direction-specific environmental refs instead of the full labeled grid.

    Fail-safe: the observability tag never raises into the run, but a record is
    still surfaced in the returned ``tag`` regardless of whether the report dir
    is configured (the tag is the canonical variant filename).
    """
    variants_dir, contact_dir = _location_grid_project_layout(grid_path)
    variants_dir.mkdir(parents=True, exist_ok=True)

    out: dict[str, dict[str, str]] = {}
    with Image.open(grid_path) as grid:
        width, height = grid.size
        # DETERMINISTIC cut on the canonical stitched geometry. We control the
        # input skeleton's layout (bold separators + canonical cell positions) and
        # instruct nano-banana to PRESERVE it, so each cell box is computed from
        # _cell_box() and then RATIO-SCALED by the returned image's actual size
        # (nano-banana may return a different absolute resolution but the same
        # proportional 2x2). A small inner inset drops the baked cardinal label
        # chip + tolerates minor model drift at the separator seams.
        sx = width / _GRID_CANVAS_W
        sy = height / _GRID_CANVAS_H
        inset_x = round(_GRID_LABEL_BAND_PX * sx)
        inset_y = round(_GRID_LABEL_BAND_PX * sy)

        for direction, (col, row) in _DIRECTION_PANEL_ORDER.items():
            l, t, r, b = _cell_box(col, row)
            left = round(l * sx) + inset_x
            top = round(t * sy) + inset_y
            right = round(r * sx) - inset_x
            bottom = round(b * sy) - inset_y
            # Guard against a degenerate inset on a tiny image.
            if right <= left or bottom <= top:
                left, top, right, bottom = round(l * sx), round(t * sy), round(r * sx), round(b * sy)

            crop = grid.crop((left, top, right, bottom))
            # Canonical cardinal-variant filename (shared writer/reader contract).
            out_path = variants_dir / Path(location_variant_path(location_id, direction)).name
            crop.save(out_path)

            tag = out_path.name
            try:
                from observability.continuity_report import (
                    CP_LOCATION_GRID_CUT,
                    SRC_MECHANICAL,
                    record_contact,
                )

                record_contact(
                    CP_LOCATION_GRID_CUT,
                    source=SRC_MECHANICAL,
                    report_dir=contact_dir,
                    location_id=str(location_id),
                    direction=direction,
                    variant=tag,
                )
            except Exception:  # noqa: BLE001 - observability never breaks the run
                pass

            out[direction] = {"path": str(out_path), "tag": tag}

    # PROVENANCE sidecar — content-address the cut (shared helper).
    _write_grid_provenance(
        grid_path=grid_path,
        location_id=location_id,
        variants_dir=variants_dir,
        out=out,
        grid_mode="cardinal_2x2",
    )
    # Cardinal cells are not a full six-dir set; still glass-tag N/E/W/S PNGs.
    return _finalize_location_variant_cuts(grid_path, location_id, out, publish_six_dir=False)


# ── Panel Descriptor ──────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class PanelDesc:
    """One panel in the 2x2 directional grid."""

    direction: str       # e.g. "NORTH"
    position: str        # e.g. "Top-left"
    view_desc: str       # e.g. "front-facing wide establishing shot"
    label_corner: str    # e.g. "bottom-right inner corner"


# ── Preset Templates ─────────────────────────────────────────────

PRESET_TEMPLATES: dict[str, list[PanelDesc]] = {
    "exterior": [
        PanelDesc(
            direction="NORTH",
            position="Top-left",
            view_desc="front-facing wide establishing shot",
            label_corner="bottom-right inner corner",
        ),
        PanelDesc(
            direction="EAST",
            position="Top-right",
            view_desc="right-side wide shot",
            label_corner="bottom-left inner corner",
        ),
        PanelDesc(
            direction="WEST",
            position="Bottom-left",
            view_desc="left-side wide shot",
            label_corner="top-right inner corner",
        ),
        PanelDesc(
            direction="SOUTH",
            position="Bottom-right",
            view_desc="rear/back wide shot",
            label_corner="top-left inner corner",
        ),
    ],
    "interior": [
        PanelDesc(
            direction="NORTH",
            position="Top-left",
            view_desc="interior view looking toward the north wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="bottom-right inner corner",
        ),
        PanelDesc(
            direction="EAST",
            position="Top-right",
            view_desc="interior view looking toward the east wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="bottom-left inner corner",
        ),
        PanelDesc(
            direction="WEST",
            position="Bottom-left",
            view_desc="interior view looking toward the west wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="top-right inner corner",
        ),
        PanelDesc(
            direction="SOUTH",
            position="Bottom-right",
            view_desc="interior view looking toward the south wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="top-left inner corner",
        ),
    ],
}

_DIRECTIONAL_CONTINUITY_RULE = (
    "Generate each direction as a continuous view of the same location. "
    "Apply spatial logic and consistency from the neighboring directions: "
    "left and right relationships must line up across NORTH, EAST, WEST, and SOUTH, "
    "so each panel reads as the same place from a different camera-facing angle. "
    "Keep environment, structure, materials, scale, lighting, and major landmarks consistent."
)

# Fixed panel layout shared by the preset templates and the floorplan-derived
# panels: which cardinal sits where in the 2x2 grid and where its label goes.
_PANEL_LAYOUT: dict[str, tuple[str, str]] = {
    # direction -> (position, label_corner)
    "NORTH": ("Top-left", "bottom-right inner corner"),
    "EAST": ("Top-right", "bottom-left inner corner"),
    "WEST": ("Bottom-left", "top-right inner corner"),
    "SOUTH": ("Bottom-right", "top-left inner corner"),
}


# ── Floorplan → per-cardinal panels ───────────────────────────────


_CARDINAL_VIEW_KEYS: dict[str, str] = {
    "NORTH": "northfacing",
    "EAST": "eastfacing",
    "WEST": "westfacing",
    "SOUTH": "southfacing",
}


def panels_from_cardinal_views(cardinal_views: dict | None) -> list[PanelDesc] | None:
    """Per-cardinal panels from the location's SEMANTIC view text.

    ``cardinal_views`` carries the LLM-authored ``northfacing`` /
    ``southfacing`` / ``eastfacing`` / ``westfacing`` descriptions from the
    location record — the prompt-driven panel source ("what is visible when
    the camera faces that way"). This is the ONLY panel source in
    scene-construction bypass mode (no floorplan exists); in full mode it is
    the fallback when floorplan-derived panels are unavailable.

    Returns None when no cardinal carries usable text (caller falls back to
    the generic preset). A cardinal missing its text gets a direction-generic
    line so the 2x2 grid always renders all four views. Never raises.
    """
    if not isinstance(cardinal_views, dict):
        return None
    texts: dict[str, str] = {}
    for direction, key in _CARDINAL_VIEW_KEYS.items():
        value = str(cardinal_views.get(key) or "").strip()
        if value:
            texts[direction] = value
    if not texts:
        return None
    panels: list[PanelDesc] = []
    for direction, (position, label_corner) in _PANEL_LAYOUT.items():
        view = texts.get(direction)
        if view:
            desc = (
                f"view looking toward the {direction.lower()} — {view}. "
                "Render exactly what this direction's description establishes"
            )
        else:
            desc = (
                f"view looking toward the {direction.lower()} — the same "
                "location continued from the neighboring panels, consistent "
                "in structure, materials, scale, and lighting"
            )
        panels.append(PanelDesc(
            direction=direction,
            position=position,
            view_desc=desc,
            label_corner=label_corner,
        ))
    return panels


def panels_from_floorplan(floorplan: dict | None) -> list[PanelDesc] | None:
    """Derive per-cardinal panel descriptions from a floorplan's walls + objects.

    Each panel's ``view_desc`` is the camera looking toward that wall, composed
    from the matching `FloorplanWall.desc`, its `openings`, and any landmark
    objects — so a generated panel shows the *intended* cardinal geometry rather
    than only generic preset text. Returns None when the floorplan carries no
    usable wall/object data, so the caller falls back to the preset template.

    ``floorplan`` is the JSON form (``Floorplan.model_dump()``): keys
    ``grid_width``/``grid_depth``/``walls``/``objects``.
    """
    if not isinstance(floorplan, dict):
        return None
    walls = floorplan.get("walls") or []
    objects = floorplan.get("objects") or []
    if not walls and not objects:
        return None

    by_side: dict[str, dict] = {}
    for w in walls:
        side = str((w or {}).get("side", "")).strip().lower()
        if side:
            by_side[side] = w

    landmark_objs = [
        o for o in objects
        if isinstance(o, dict) and o.get("landmark") and str(o.get("desc", "")).strip()
    ]
    landmark_phrase = ""
    if landmark_objs:
        names = "; ".join(str(o.get("desc", "")).strip() for o in landmark_objs[:4])
        landmark_phrase = f" Key landmarks in the room: {names}."

    panels: list[PanelDesc] = []
    for direction, (position, label_corner) in _PANEL_LAYOUT.items():
        side = direction.lower()
        wall = by_side.get(side)
        wall_desc = str((wall or {}).get("desc", "")).strip()
        # Openings are now typed dicts ({type,desc,offset,...}) post FloorplanOpening;
        # legacy paths may still feed bare strings. Read the prose from either shape.
        openings = [
            txt
            for o in ((wall or {}).get("openings") or [])
            for txt in [str((o.get("desc") or o.get("type")) if isinstance(o, dict) else o).strip()]
            if txt
        ]

        view = (
            f"interior view looking toward the {side} wall"
        )
        if wall_desc:
            view += f" — {wall_desc}"
        else:
            view += " — full wall visible with consistent furnishings and lighting"
        if openings:
            view += f". Openings on this wall: {', '.join(openings)}"
        view += f".{landmark_phrase}"

        panels.append(
            PanelDesc(
                direction=direction,
                position=position,
                view_desc=view,
                label_corner=label_corner,
            )
        )
    return panels


def _burn_cardinal_labels(grid: "Image.Image") -> None:
    """Burn a small N/E/W/S label chip into each cell's top-left corner.

    Gives nano-banana a structural cue to preserve (alongside the bold separator
    bands) and makes the stitched skeleton human-verifiable. The labels sit inside
    the ``_GRID_LABEL_BAND_PX`` band that deterministic dissection insets out, so
    they never leak into the final cardinal cells. Fail-safe: any draw/font error
    leaves the grid unlabeled.
    """
    try:
        from PIL import ImageDraw, ImageFont

        draw = ImageDraw.Draw(grid)
        try:
            font = ImageFont.load_default()
        except Exception:  # noqa: BLE001
            font = None
        chip_w, chip_h = 96, _GRID_LABEL_BAND_PX - 12
        for facing, (col, row) in _DIRECTION_PANEL_ORDER.items():
            l, t, _r, _b = _cell_box(col, row)
            cx, cy = l + 8, t + 8
            draw.rectangle((cx, cy, cx + chip_w, cy + chip_h), fill=_GRID_LABEL_BG)
            draw.text((cx + 8, cy + 4), facing.upper(), fill=_GRID_LABEL_FG, font=font)
    except Exception:  # noqa: BLE001 — labels are additive; never break the render
        pass


def _env_from_location_seed(
    location_id: str,
    *,
    floorplan: dict | None = None,
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
) -> dict | None:
    """Build an env from authored floorplan data.

    Prose-derived geometry exists only in explicit bypass mode; full native
    mode never replaces a missing construct/floorplan with heuristic massing.
    """

    seed: dict = {"location_id": location_id}
    if isinstance(location_seed, dict):
        seed.update({k: v for k, v in location_seed.items() if v})
    if isinstance(cardinal_views, dict):
        for k in ("northfacing", "southfacing", "eastfacing", "westfacing"):
            if cardinal_views.get(k) and not seed.get(k):
                seed[k] = cardinal_views[k]
    if isinstance(floorplan, dict):
        seed.setdefault("floorplan", floorplan)

    if isinstance(floorplan, dict) and (floorplan.get("walls") or floorplan.get("objects")):
        try:
            from pipeline.graph.directional_bridge import build_env_from_floorplan
            from pipeline.graph.schema_support import Floorplan

            return build_env_from_floorplan(Floorplan(**floorplan), location_id)
        except Exception as exc:  # noqa: BLE001
            logger.debug("floorplan env build failed for %s: %s", location_id, exc)
    try:
        from pipeline.graph.directional import scene_construction_bypassed

        degraded = scene_construction_bypassed()
    except Exception:  # noqa: BLE001
        degraded = False
    # Solid-lit Media3D build-up still needs an env when Spatial3D failed /
    # storyatom left construct empty. Prefer explicit bypass, but also accept a
    # text/location_seed room when the seed carries real description material —
    # otherwise Stage-2 locations never emit rough_location_* and the Studio
    # "3D spatial build-up" card stays permanently pending.
    has_seed_material = any(
        bool(str(seed.get(key) or "").strip())
        for key in ("name", "description", "architecture_style", "size", "atmosphere")
    ) or bool(seed.get("structures"))
    if degraded or has_seed_material:
        try:
            from pipeline.spatial.native_mapcog import room_env_from_location

            env = room_env_from_location(seed)
            if isinstance(env, dict) and (env.get("structures") or env.get("walls")):
                return env
        except Exception as exc:  # noqa: BLE001
            logger.debug("degraded location env failed for %s: %s", location_id, exc)
    return None


def _location_text_form(
    location_id: str,
    *,
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
    base_prompt: str = "",
) -> str:
    """Compact text form defining the location for previs strip + photo prompt."""
    parts: list[str] = [f"LOCATION_ID={location_id}"]
    seed = location_seed if isinstance(location_seed, dict) else {}
    for key in (
        "name",
        "display_name",
        "architecture_style",
        "size",
        "atmosphere",
        "description",
        "structures",
    ):
        val = seed.get(key)
        if val:
            if isinstance(val, (list, tuple)):
                val = ", ".join(str(x) for x in val[:12] if str(x).strip())
            text = str(val).strip()
            if text:
                parts.append(f"{key}={text[:220]}")
    if isinstance(cardinal_views, dict):
        for k in ("northfacing", "eastfacing", "westfacing", "southfacing"):
            v = str(cardinal_views.get(k) or "").strip()
            if v:
                parts.append(f"{k}={v[:160]}")
    if base_prompt:
        # Keep strip readable — first ~280 chars of location prose
        parts.append(f"prompt={base_prompt.strip()[:280]}")
    return " | ".join(parts)


def render_rough_floorplan_grid(
    floorplan: dict | None,
    location_id: str,
    output_dir: Path,
    provider: object | None = None,
    *,
    anchor: dict | None = None,
    env: dict | None = None,
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
    base_prompt: str = "",
    grid_mode: str | None = None,
) -> Path | None:
    """Stitch solid-lit previs plates into the location-grid skeleton.

    Mode:
      * ``shot_spectrum_3x3`` — 9 interior shot plates (~2K canvas + text strip)
      * ``cardinal_2x2`` — four N/E/W/S plates (legacy)

    Primary path: **native solid-lit**. Packaged native SVG and placeholders
    are review fallbacks; no external spatial service is called.
    Returns ``{output_dir}/locations/rough_location_{location_id}_grid.png`` or None.
    """
    mode = grid_mode or location_grid_mode()
    try:
        if env is None:
            env = _env_from_location_seed(
                location_id,
                floorplan=floorplan,
                location_seed=location_seed,
                cardinal_views=cardinal_views,
            )
        if not env:
            return None

        if mode == SPATIAL_TOUR_2X3:
            return render_rough_spatial_tour_grid(
                env,
                location_id,
                output_dir,
                location_seed=location_seed,
                cardinal_views=cardinal_views,
                base_prompt=base_prompt,
            )
        if mode == "shot_spectrum_3x3":
            # Single 3×3 contract: skeleton cell keys/angles == photo grid
            # (spectrum) unless an explicit orbit override is requested.
            if location_previs_layout() == "orbit":
                return render_rough_orbit_grid(
                    env,
                    location_id,
                    output_dir,
                    location_seed=location_seed,
                    cardinal_views=cardinal_views,
                    base_prompt=base_prompt,
                )
            return render_rough_spectrum_grid(
                env,
                location_id,
                output_dir,
                location_seed=location_seed,
                cardinal_views=cardinal_views,
                base_prompt=base_prompt,
            )

        locations_dir = Path(output_dir) / "locations"
        locations_dir.mkdir(parents=True, exist_ok=True)
        out_path = locations_dir / f"rough_location_{location_id}_grid.png"

        panels = _render_cardinal_panels(env, _GRID_CELL_W, _GRID_CELL_H, provider, anchor)
        if not panels:
            return None

        # Separator-colored canvas: the unpainted gaps between/around the four
        # cells form the bold separator bars automatically.
        grid = Image.new("RGB", (_GRID_CANVAS_W, _GRID_CANVAS_H), _GRID_SEP_COLOR)
        for facing, (col, row) in _DIRECTION_PANEL_ORDER.items():
            img = panels.get(facing)
            if img is None:
                continue
            l, t, _r, _b = _cell_box(col, row)
            grid.paste(img, (l, t))
        _burn_cardinal_labels(grid)
        grid.save(out_path)

        try:
            from observability.continuity_report import record_contact
            record_contact(
                "location_grid_cut", source="media3d_solid_lit",
                location_id=str(location_id), rough_grid=out_path.name,
                panels=sorted(panels.keys()), grid_mode="cardinal_2x2",
            )
        except Exception:  # noqa: BLE001 — observability never breaks the run
            pass
        return out_path
    except Exception as exc:  # noqa: BLE001 — additive + fail-safe; never break generation
        logger.warning("rough floorplan grid render skipped for %s: %s", location_id, exc)
        return None


def render_rough_orbit_grid(
    env: dict,
    location_id: str,
    output_dir: Path,
    *,
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
    base_prompt: str = "",
) -> Path | None:
    """Stitch 9 solid-lit **orbit-facing** previs plates into a ~2K skeleton.

    Photo grid remains shot-spectrum for cell keys; this is build-up only.

    Layout (direction ring)::

        nw_high | n_eye  | ne_high
        w_eye   | top    | e_eye
        sw_mid  | s_eye  | se_mid
    """
    try:
        from pipeline.spatial.orbit_grid import ORBIT_PANEL_ORDER

        locations_dir = Path(output_dir) / "locations"
        locations_dir.mkdir(parents=True, exist_ok=True)
        out_path = locations_dir / f"rough_location_{location_id}_grid.png"

        text_form = _location_text_form(
            location_id,
            location_seed=location_seed,
            cardinal_views=cardinal_views,
            base_prompt=base_prompt,
        )
        text_band_h = 72
        canvas_h = _SS_PREV_CANVAS_H + text_band_h
        grid = Image.new("RGB", (_SS_PREV_CANVAS_W, canvas_h), _GRID_SEP_COLOR)

        panels = _render_orbit_panels(env, _SS_PREV_CELL_W, _SS_PREV_CELL_H)
        if not panels:
            return None

        for shot_key, (col, row) in ORBIT_PANEL_ORDER.items():
            img = panels.get(shot_key)
            if img is None:
                continue
            l, t, _r, _b = _spectrum_cell_box(
                col, row, cell_w=_SS_PREV_CELL_W, cell_h=_SS_PREV_CELL_H, sep=_SS_PREV_SEP
            )
            grid.paste(img, (l, t))
        _burn_orbit_labels(grid)
        _burn_location_text_strip(grid, text_form, band_h=text_band_h)
        grid.save(out_path)

        try:
            from observability.continuity_report import record_contact

            record_contact(
                "location_grid_cut",
                source="media3d_solid_lit_orbit",
                location_id=str(location_id),
                rough_grid=out_path.name,
                panels=sorted(panels.keys()),
                grid_mode="shot_spectrum_3x3",
                previs_mode="orbit_facing_3x3",
                canvas=f"{_SS_PREV_CANVAS_W}x{canvas_h}",
            )
        except Exception:  # noqa: BLE001
            pass
        return out_path
    except Exception as exc:  # noqa: BLE001
        logger.warning("rough orbit grid render skipped for %s: %s", location_id, exc)
        return None


def _burn_orbit_labels(grid: "Image.Image") -> None:
    try:
        from PIL import ImageDraw, ImageFont
        from pipeline.spatial.orbit_grid import ORBIT_PANEL_ORDER

        draw = ImageDraw.Draw(grid)
        try:
            font = ImageFont.load_default()
        except Exception:  # noqa: BLE001
            font = None
        chip_h = max(18, _SS_LABEL_BAND - 10)
        for shot_key, (col, row) in ORBIT_PANEL_ORDER.items():
            l, t, _r, _b = _spectrum_cell_box(
                col, row, cell_w=_SS_PREV_CELL_W, cell_h=_SS_PREV_CELL_H, sep=_SS_PREV_SEP
            )
            label = shot_key.upper().replace("_", " ")
            chip_w = min(_SS_PREV_CELL_W - 16, 8 + 7 * len(label))
            cx, cy = l + 6, t + 6
            draw.rectangle((cx, cy, cx + chip_w, cy + chip_h), fill=_GRID_LABEL_BG)
            draw.text((cx + 4, cy + 2), label, fill=_GRID_LABEL_FG, font=font)
    except Exception:  # noqa: BLE001
        pass


def _media3d_orbit_panel(
    env: dict, shot_key: str, width: int, height: int
) -> "Image.Image | None":
    """One solid-lit panel for an orbit-facing cell."""
    try:
        from pipeline.spatial.media3d.render import render_labeled_frame
        from pipeline.spatial.orbit_grid import orbit_eye_look
    except Exception:  # noqa: BLE001
        return None

    try:
        cam_spec = orbit_eye_look(env, key=shot_key)
    except Exception:  # noqa: BLE001
        return None

    walls = []
    for w in env.get("walls") or []:
        if not isinstance(w, dict):
            continue
        ww = dict(w)
        if not ww.get("design"):
            ww["design"] = ww.get("desc") or f"{ww.get('side', 'wall')} wall"
        walls.append(ww)
    scene3d = {
        "location_id": str(env.get("id") or "room"),
        "units": "m",
        "env": {
            "grid": env.get("grid") or {"width": 8.0, "depth": 8.0},
            "walls": walls,
            "structures": env.get("structures") or [],
            "buildings": env.get("buildings") or [],
            "paths": env.get("paths") or [],
            "floor_design": "",
        },
    }
    cam = {
        "eye": cam_spec["eye"],
        "look": cam_spec["look"],
        "fov_deg": float(cam_spec.get("fov_deg") or 55.0),
    }
    try:
        img = render_labeled_frame(
            scene3d, [], cam, width=width, height=height, conditioning=False
        )
        return img.convert("RGB").resize((width, height))
    except Exception as exc:  # noqa: BLE001
        logger.debug("media3d orbit panel failed %s/%s: %s", env.get("id"), shot_key, exc)
        return None


def _render_orbit_panels(
    env: dict, width: int, height: int
) -> dict[str, "Image.Image"]:
    from pipeline.spatial.orbit_grid import orbit_cell_keys

    out: dict[str, Image.Image] = {}
    for shot_key in orbit_cell_keys():
        img = _media3d_orbit_panel(env, shot_key, width, height)
        if img is None:
            img = Image.new("RGB", (width, height), (27, 34, 48))
        out[shot_key] = img
    return out


def render_rough_spectrum_grid(
    env: dict,
    location_id: str,
    output_dir: Path,
    *,
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
    base_prompt: str = "",
) -> Path | None:
    """Stitch 9 solid-lit spectrum previs plates into a ~2K skeleton + text strip.

    Layout (cols = scale wide→close, rows = height high→eye→low) with orbiting
    facings aligned to the compass ring (NW/N/NE · W/N/E · SW/S/SE)::

        wide_high (NW) | mid_high (N) | close_high (NE)
        wide_eye (W)   | mid_eye (N)  | close_eye (E)
        wide_low (SW)  | mid_low (S)  | close_low (SE)

    Bottom text band carries the location definition form so the photo model
    and human reviewers share the same spatial contract.
    """
    try:
        locations_dir = Path(output_dir) / "locations"
        locations_dir.mkdir(parents=True, exist_ok=True)
        out_path = locations_dir / f"rough_location_{location_id}_grid.png"

        text_form = _location_text_form(
            location_id,
            location_seed=location_seed,
            cardinal_views=cardinal_views,
            base_prompt=base_prompt,
        )
        text_band_h = 72
        canvas_h = _SS_PREV_CANVAS_H + text_band_h
        grid = Image.new("RGB", (_SS_PREV_CANVAS_W, canvas_h), _GRID_SEP_COLOR)

        panels = _render_spectrum_panels(env, _SS_PREV_CELL_W, _SS_PREV_CELL_H)
        if not panels:
            return None

        for shot_key, (col, row) in _SPECTRUM_PANEL_ORDER.items():
            img = panels.get(shot_key)
            if img is None:
                continue
            l, t, _r, _b = _spectrum_cell_box(
                col, row, cell_w=_SS_PREV_CELL_W, cell_h=_SS_PREV_CELL_H, sep=_SS_PREV_SEP
            )
            grid.paste(img, (l, t))
        _burn_spectrum_labels(grid)
        _burn_location_text_strip(grid, text_form, band_h=text_band_h)
        grid.save(out_path)

        try:
            from observability.continuity_report import record_contact
            record_contact(
                "location_grid_cut",
                source="media3d_solid_lit_spectrum",
                location_id=str(location_id),
                rough_grid=out_path.name,
                panels=sorted(panels.keys()),
                grid_mode="shot_spectrum_3x3",
                canvas=f"{_SS_PREV_CANVAS_W}x{canvas_h}",
            )
        except Exception:  # noqa: BLE001
            pass
        return out_path
    except Exception as exc:  # noqa: BLE001
        logger.warning("rough spectrum grid render skipped for %s: %s", location_id, exc)
        return None


def render_rough_spatial_tour_grid(
    env: dict,
    location_id: str,
    output_dir: Path,
    *,
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
    base_prompt: str = "",
) -> Path | None:
    """Stitch the six spatial-active previs views into the Northstar 2×3 sheet."""
    try:
        locations_dir = Path(output_dir) / "locations"
        locations_dir.mkdir(parents=True, exist_ok=True)
        out_path = locations_dir / f"rough_location_{location_id}_grid.png"
        usable_w = _SPATIAL_TOUR_CANVAS_W - _SPATIAL_TOUR_SEP * 4
        usable_h = _SPATIAL_TOUR_CANVAS_H - _SPATIAL_TOUR_SEP * 3
        cell_w = usable_w // 3
        cell_h = usable_h // 2
        spectrum = _render_spectrum_panels(env, cell_w, cell_h)
        # SIX_DIR_FROM_SPECTRUM is the module's canonical six-dir -> spectrum
        # cell map, so writer and reader cannot drift again. The local table
        # this replaced still carried the pre-rename panel vocabulary
        # (north_wide / birds_eye / establishing_wide / west / east) while the
        # loop below iterates _SPATIAL_TOUR_PANEL_ORDER, which was renamed to
        # the six-dir keys (northwest / north / northeast / southwest / south /
        # southeast). Every call therefore raised KeyError on the first panel,
        # taking the whole spatial-tour writer down -- the same failure
        # test_location_grid_tagger reproduces.
        #
        # .get() on the outer lookup too: an unknown key must degrade to the
        # placeholder cell, never crash the grid render.
        grid = Image.new("RGB", (_SPATIAL_TOUR_CANVAS_W, _SPATIAL_TOUR_CANVAS_H), _GRID_SEP_COLOR)
        for key, (col, row) in _SPATIAL_TOUR_PANEL_ORDER.items():
            source = spectrum.get(SIX_DIR_FROM_SPECTRUM.get(key, ""))
            if source is None:
                source = Image.new("RGB", (cell_w, cell_h), (27, 34, 48))
            left = _SPATIAL_TOUR_SEP + col * (cell_w + _SPATIAL_TOUR_SEP)
            top = _SPATIAL_TOUR_SEP + row * (cell_h + _SPATIAL_TOUR_SEP)
            grid.paste(source.resize((cell_w, cell_h)), (left, top))
        grid.save(out_path)
        try:
            from observability.continuity_report import record_contact

            record_contact(
                "location_grid_cut",
                source="media3d_spatial_tour",
                location_id=str(location_id),
                rough_grid=out_path.name,
                panels=list(_SPATIAL_TOUR_PANEL_ORDER),
                grid_mode=SPATIAL_TOUR_2X3,
                canvas=f"{_SPATIAL_TOUR_CANVAS_W}x{_SPATIAL_TOUR_CANVAS_H}",
            )
        except Exception:  # noqa: BLE001
            pass
        return out_path
    except Exception as exc:  # noqa: BLE001
        logger.warning("rough spatial tour render skipped for %s: %s", location_id, exc)
        return None


def _burn_spectrum_labels(grid: "Image.Image") -> None:
    """Burn shot-key chips into each spectrum cell (inside label band)."""
    try:
        from PIL import ImageDraw, ImageFont

        draw = ImageDraw.Draw(grid)
        try:
            font = ImageFont.load_default()
        except Exception:  # noqa: BLE001
            font = None
        chip_h = max(18, _SS_LABEL_BAND - 10)
        for shot_key, (col, row) in _SPECTRUM_PANEL_ORDER.items():
            l, t, _r, _b = _spectrum_cell_box(
                col, row, cell_w=_SS_PREV_CELL_W, cell_h=_SS_PREV_CELL_H, sep=_SS_PREV_SEP
            )
            label = shot_key.upper().replace("_", " ")
            chip_w = min(_SS_PREV_CELL_W - 16, 8 + 7 * len(label))
            cx, cy = l + 6, t + 6
            draw.rectangle((cx, cy, cx + chip_w, cy + chip_h), fill=_GRID_LABEL_BG)
            draw.text((cx + 4, cy + 2), label, fill=_GRID_LABEL_FG, font=font)
    except Exception:  # noqa: BLE001
        pass


def _burn_location_text_strip(grid: "Image.Image", text_form: str, *, band_h: int = 72) -> None:
    """Bottom strip: location text form for model + human (previs contract)."""
    try:
        from PIL import ImageDraw, ImageFont

        w, h = grid.size
        top = h - band_h
        draw = ImageDraw.Draw(grid)
        draw.rectangle((0, top, w, h), fill=(4, 6, 10))
        try:
            font = ImageFont.load_default()
        except Exception:  # noqa: BLE001
            font = None
        # Simple wrap by character budget for default bitmap font
        max_chars = max(40, w // 6)
        line = (text_form or "").replace("\n", " ").strip()
        y = top + 8
        while line and y < h - 10:
            chunk = line[:max_chars]
            line = line[max_chars:]
            draw.text((10, y), chunk, fill=(220, 230, 240), font=font)
            y += 14
    except Exception:  # noqa: BLE001
        pass


def _media3d_spectrum_panel(
    env: dict, shot_key: str, width: int, height: int
) -> "Image.Image | None":
    """One solid-lit panel for a spectrum cell (orbiting scale × height)."""
    try:
        from pipeline.spatial.media3d.render import render_labeled_frame
        from pipeline.spatial.spectrum_grid import spectrum_eye_look
    except Exception:  # noqa: BLE001
        return None

    try:
        cam_spec = spectrum_eye_look(env, key=shot_key or "mid_eye")
    except Exception:  # noqa: BLE001
        return None

    walls = []
    for w in env.get("walls") or []:
        if not isinstance(w, dict):
            continue
        ww = dict(w)
        if not ww.get("design"):
            ww["design"] = ww.get("desc") or f"{ww.get('side', 'wall')} wall"
        walls.append(ww)
    scene3d = {
        "location_id": str(env.get("id") or "room"),
        "units": "m",
        "env": {
            "grid": env.get("grid") or {"width": 8.0, "depth": 8.0},
            "walls": walls,
            "structures": env.get("structures") or [],
            "buildings": env.get("buildings") or [],
            "paths": env.get("paths") or [],
            "floor_design": "",
        },
    }
    cam = {
        "eye": cam_spec["eye"],
        "look": cam_spec["look"],
        "fov_deg": float(cam_spec.get("fov_deg") or 48.0),
    }
    try:
        img = render_labeled_frame(
            scene3d, [], cam, width=width, height=height, conditioning=False
        )
        return img.convert("RGB").resize((width, height))
    except Exception as exc:  # noqa: BLE001
        logger.debug("media3d spectrum panel failed %s/%s: %s", env.get("id"), shot_key, exc)
        return None


def _render_spectrum_panels(
    env: dict, width: int, height: int
) -> dict[str, "Image.Image"]:
    """Render all 9 spectrum cells. Best-effort; missing cells get placeholders."""
    out: dict[str, Image.Image] = {}
    for shot_key in _SPECTRUM_PANEL_ORDER:
        img = _media3d_spectrum_panel(env, shot_key, width, height)
        if img is None:
            img = Image.new("RGB", (width, height), (27, 34, 48))
        out[shot_key] = img
    return out


def _media3d_cardinal_panel(
    env: dict, facing: str, width: int, height: int
) -> "Image.Image | None":
    """One solid-lit labeled panel looking toward ``facing`` wall."""
    try:
        from pipeline.spatial.media3d.render import render_labeled_frame
    except Exception:  # noqa: BLE001
        return None

    grid = env.get("grid") or {}
    half_w = float(grid.get("width") or 8.0) * 0.5
    half_d = float(grid.get("depth") or 8.0) * 0.5
    inset_w = max(0.55, half_w - 0.55)
    inset_d = max(0.55, half_d - 0.55)
    f = (facing or "south").lower()
    # Eye on opposite wall, look toward facing wall / room center
    rim = {
        "north": (
            {"x": 0.0, "y": 1.55, "z": inset_d},
            {"x": 0.0, "y": 1.1, "z": -inset_d * 0.35},
        ),
        "south": (
            {"x": 0.0, "y": 1.55, "z": -inset_d},
            {"x": 0.0, "y": 1.1, "z": inset_d * 0.35},
        ),
        "east": (
            {"x": -inset_w, "y": 1.55, "z": 0.0},
            {"x": inset_w * 0.35, "y": 1.1, "z": 0.0},
        ),
        "west": (
            {"x": inset_w, "y": 1.55, "z": 0.0},
            {"x": -inset_w * 0.35, "y": 1.1, "z": 0.0},
        ),
    }
    eye, look = rim.get(f, rim["south"])
    walls = []
    for w in env.get("walls") or []:
        if not isinstance(w, dict):
            continue
        ww = dict(w)
        if not ww.get("design"):
            ww["design"] = ww.get("desc") or f"{ww.get('side', 'wall')} wall"
        walls.append(ww)
    scene3d = {
        "location_id": str(env.get("id") or "room"),
        "units": "m",
        "env": {
            "grid": env.get("grid") or {"width": 8.0, "depth": 8.0},
            "walls": walls,
            "structures": env.get("structures") or [],
            "buildings": env.get("buildings") or [],
            "paths": env.get("paths") or [],
            "floor_design": "",
        },
    }
    cam = {"eye": eye, "look": look, "fov_deg": 50}
    try:
        # Color previs for location conditioning (materials/layout readable);
        # labels help the model lock landmarks without Chromium.
        img = render_labeled_frame(
            scene3d, [], cam, width=width, height=height, conditioning=False
        )
        return img.convert("RGB").resize((width, height))
    except Exception as exc:  # noqa: BLE001
        logger.debug("media3d cardinal panel failed %s/%s: %s", env.get("id"), facing, exc)
        return None


def _render_cardinal_panels(
    env: dict,
    width: int,
    height: int,
    provider: object | None,
    anchor: dict | None = None,
) -> dict[str, "Image.Image"]:
    """Render the four cardinal views into PIL images. Best-effort per panel.

    Order: **native solid-lit** (primary) → packaged native capture → SVG → placeholder.
    ``anchor`` is accepted for API compatibility with sub-location callers; solid
    path uses room-centered cardinals (sub-specific seed should already be the env).
    """
    import io

    out: dict[str, Image.Image] = {}
    for facing in ("north", "east", "west", "south"):
        img: Image.Image | None = _media3d_cardinal_panel(env, facing, width, height)

        # Packaged native-kernel capture if the solid renderer failed.
        if img is None:
            try:
                from pipeline.graph.directional_bridge import cardinal_camera
                import tempfile

                if provider is None:
                    from pipeline.directional import DirectionalProvider
                    provider = DirectionalProvider()
                camera = cardinal_camera(env, facing, anchor)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    cap_path = tf.name
                provider.render_capture(  # type: ignore[attr-defined]
                    env, [], camera, cap_path,
                    opts={"width": width, "height": height},
                )
                with Image.open(cap_path) as cap:
                    img = cap.convert("RGB").resize((width, height))
                try:
                    Path(cap_path).unlink(missing_ok=True)
                except Exception:  # noqa: BLE001
                    pass
            except Exception as exc:  # noqa: BLE001 — fall through to SVG raster
                logger.debug("render_capture unavailable for %s/%s: %s", env.get("id"), facing, exc)
                img = None
        if img is None:
            try:
                import cairosvg
                from pipeline.graph.directional_bridge import cardinal_camera

                if provider is None:
                    from pipeline.directional import DirectionalProvider
                    provider = DirectionalProvider()
                camera = cardinal_camera(env, facing, anchor)
                res = provider.render_svg(env, [], camera)  # type: ignore[attr-defined]
                svg = res.get("svg") if isinstance(res, dict) else None
                if svg:
                    png_bytes = cairosvg.svg2png(
                        bytestring=svg.encode("utf-8"),
                        output_width=width, output_height=height,
                    )
                    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            except Exception as exc:  # noqa: BLE001 — fall through to placeholder
                logger.debug("render_svg raster unavailable for %s/%s: %s", env.get("id"), facing, exc)
                img = None
        if img is None:
            img = Image.new("RGB", (width, height), (27, 34, 48))
        out[facing] = img
    return out


# ── Prompt Builder ────────────────────────────────────────────────


_SPECTRUM_CONTINUITY_RULE = (
    "Generate each cell as a continuous view of the SAME interior location. "
    "Scale changes (wide/mid/close) and height changes (high/eye/low) only — "
    "architecture, materials, set dressing, landmarks, lighting, and time of day "
    "must remain locked across all nine cells. Do NOT invent different rooms."
)


def build_spectrum_grid_prompt(
    base_prompt: str,
    media_style: str = "",
    rough_grid_path: Path | str | None = None,
    *,
    location_id: str = "",
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
    prompt_density: str | None = None,
) -> str:
    """Assemble the 3×3 shot-spectrum photo-grid prompt (~4K structure target).

    ``prompt_density`` (or env): full | slim | skeleton_first — see
    :func:`location_prompt_density`. Slim/skeleton_first deliberately starve
    layout prose so the solid-lit previs can own placement.
    """
    density = (prompt_density or location_prompt_density()).strip().lower()
    if density not in {"full", "slim", "skeleton_first"}:
        density = "full"
    # Accepts either the resolved prefix text or a media_style slug; the
    # media-style prefix must LEAD the prompt on every image generation.
    style = resolve_media_style_prefix(None, media_style)
    # The assembler leads its flat prompt with the same prefix — drop it from
    # the embedded base so the style envelope appears exactly once, up front.
    base_prompt = strip_leading_media_style_prefix(base_prompt, style)

    # Always retain authored cardinal prose when present (identity anchors).
    # Slim/skeleton_first still omit the full base_prompt to avoid fighting
    # skeleton massing, but cardinal facing text must survive in the prompt.
    if density == "full":
        text_form = _location_text_form(
            location_id or "location",
            location_seed=location_seed,
            cardinal_views=cardinal_views,
            base_prompt=base_prompt,
        )
    else:
        text_form = _location_text_form(
            location_id or "location",
            location_seed=location_seed,
            cardinal_views=cardinal_views,
            base_prompt="",
        )

    if density == "full":
        panel_lines: list[str] = []
        for shot_key, (col, row) in _SPECTRUM_PANEL_ORDER.items():
            pos = _SS_POSITION_LABEL.get(shot_key, f"col{col}-row{row}")
            desc = _SS_PANEL_VIEW_DESC.get(shot_key, shot_key)
            panel_lines.append(
                f"{pos} panel ({shot_key}): {desc}."
            )
    else:
        # Short keys + orbit facings (cameras MUST rotate; not one static look)
        panel_lines = [
            "Cell labels (top→bottom high|eye|low, left→right wide|mid|close) with "
            "ORBITING camera facings — do NOT face all cells the same way: "
            "wide_high=NW, mid_high=N, close_high=NE, "
            "wide_eye=W, mid_eye=N hero, close_eye=E, "
            "wide_low=SW, mid_low=S, close_low=SE. "
            "Do not paint cell keys, shot ids, or any other label onto the cells."
        ]

    _ORBIT_ANGLE_RULE = (
        "CAMERA ANGLES: each cell uses a DIFFERENT compass facing (orbit ring). "
        "Columns change FOV/distance (wide|mid|close); rows change height "
        "(high|eye|low). Never render nine panels from a single static direction."
    )

    # skeleton_first without an attached rough grid degrades to slim.
    use_skeleton_first = density == "skeleton_first" and bool(rough_grid_path)
    use_slim = density in {"slim", "skeleton_first"} and not use_skeleton_first

    if use_skeleton_first:
        orbit_skel = location_previs_layout() == "orbit"
        if orbit_skel:
            skeleton_note = (
                "IMAGE-TO-IMAGE: upgrade the attached 3x3 SOLID-LIT ORBIT SKELETON into "
                "finished production design in the selected media style. The skeleton shows nine DIRECTION-FACING "
                "massing views (NW/N/NE · W/top/E · SW/S/SE) of the SAME location — "
                "it is the SPATIAL AUTHORITY for architecture, buildings, furniture "
                "masses, and landmark placement. The FINAL sheet is a SHOT SPECTRUM "
                "layout with cell keys wide_high…close_low: PRESERVE each cell's orbit "
                "camera facing from the matching skeleton position (do not collapse to "
                "one look direction). Apply scale as FOV/distance (wide|mid|close "
                "left→right) and height (high|eye|low top→bottom). Center skeleton "
                "birdseye → mid_eye north-facing hero at eye level using the same plan "
                "massing. Text only materials/domain."
            )
        else:
            skeleton_note = (
                "IMAGE-TO-IMAGE: upgrade the attached 3x3 SOLID-LIT SKELETON into "
                "finished production design in the selected media style. The skeleton is the SPATIAL AUTHORITY — "
                "copy furniture positions, wall spans, landmark placement, and each "
                "cell's orbiting camera facing + scale/height. Text only supplies "
                "materials and domain."
            )
        parts = [
            style,
            skeleton_note,
            f"Domain/materials (not layout): {base_prompt}",
            f"Compact id form: {text_form}",
            _SPECTRUM_CONTINUITY_RULE,
            _ORBIT_ANGLE_RULE,
            "",
            *panel_lines,
            "",
            (
                "CRITICAL spatial rules: do NOT invent a different room layout. "
                "Do NOT rearrange desks, doors, windows, buildings, or racks relative "
                "to the skeleton massing. Do NOT add new major furniture clusters. "
                "Upgrade surfaces only (materials, lighting, wear, set-dressing density "
                "on existing masses). Return a 3x3 SPECTRUM grid with bold separators "
                "and cell keys wide_high…close_low — each cell a distinct orbit angle. "
                "Empty of people. No yellow label glyphs or bottom text strip in final art."
            ),
        ]
        return "\n".join(parts)

    if use_slim or density == "slim":
        parts = [
            style,
            (
                f"Generate a SINGLE 3x3 GRID (nine equal cells, bold dark separators) "
                f"of this location. Target structure ~{_SS_PHOTO_CANVAS_W}x{_SS_PHOTO_CANVAS_H}."
            ),
            f"Domain/materials: {base_prompt}",
            f"ID form: {text_form}",
            _SPECTRUM_CONTINUITY_RULE,
            _ORBIT_ANGLE_RULE,
            "",
            "Grid: wide|mid|close × high|eye|low (left→right, top→bottom) with "
            "orbiting facings NW/N/NE · W/N/E · SW/S/SE.",
            *panel_lines,
            "",
            "Empty of people. No extra titles/watermarks beyond cell labels.",
            "All nine panels show the same location with consistent lighting and materials, "
            "viewed from rotating camera positions around the set.",
        ]
        if rough_grid_path:
            parts.append(
                "Attached skeleton is spatial ground truth — match massing, "
                "landmark positions, and per-cell camera facing; text is materials/domain only."
            )
        return "\n".join(parts)

    # full (legacy)
    parts = [
        style,
        (
            f"Generate a SINGLE 3x3 GRID image (nine equal cells) of this location. "
            f"Target structural layout ~{_SS_PHOTO_CANVAS_W}x{_SS_PHOTO_CANVAS_H} "
            f"with bold dark separator bars between cells. "
            f"Location definition (TEXT FORM — obey for every cell): {text_form}"
        ),
        "",
        f"Finished production design in the selected media style: {base_prompt}",
        _SPECTRUM_CONTINUITY_RULE,
        _ORBIT_ANGLE_RULE,
        "",
        "Grid layout is FIXED (columns = scale left→right wide|mid|close; "
        "rows = height top→bottom high|eye|low; each cell ORBITS a different facing):",
        "  wide_high (NW) | mid_high (N) | close_high (NE)",
        "  wide_eye (W)   | mid_eye (N)  | close_eye (E)",
        "  wide_low (SW)  | mid_low (S)  | close_low (SE)",
        "",
        *panel_lines,
        "",
        (
            "Do not swap cells. Do not merge cells into a collage without separators. "
            "Do not add a global title banner, watermark, captions, or signage beyond "
            "the nine small shot-key corner labels. Empty of people — environment only. "
            "Do not make every cell face the same wall."
        ),
        "",
    ]
    parts.append(
        "All nine panels show the same location with consistent lighting, "
        "time of day, materials, and architectural details, from rotating angles."
    )
    if rough_grid_path:
        parts.append(
            "A 3x3 shot-spectrum SKELETON is attached as the reference image. "
            "It is a SOLID-LIT 3D previs blockout (~2K stitched) of this exact room "
            "with orbiting wide/mid/close × high/eye/low cameras, bold separators, "
            "shot-key corner labels, yellow landmark labels, and a bottom text strip "
            "defining the location. Match the spatial layout, furniture massing, "
            "landmark positions, and camera facing of each cell — the skeleton defines "
            "geometry and angle; you upgrade materials using the selected media style with "
            "FULL set-dressing density. "
            "CRITICAL — RETURN a 3x3 grid that PRESERVES the skeleton structure: "
            "same nine cells, same positions, same bold separators, same rotating "
            "facings. Re-render only image content INSIDE each cell. The result "
            "is mechanically cut along those separators, so no landmark may cross a "
            "cell boundary. Do not paint yellow glyphs or the "
            "bottom text strip into final art."
        )
    return "\n".join(parts)


# Northstar bypass cell map (spatial inactive) — equal 3×3 tour sheet.
# Spectrum keys kept for frame/UI; semantics follow the plan's compass tour.
_SPATIAL_BYPASS_CELL_PROMPTS: tuple[str, ...] = (
    "top left: north view, wide angle",
    "top center: north view, close angle",
    "top right: west view, wide angle",
    "middle left: south view, wide angle",
    "middle center: south view, close angle",
    "middle right: east view, wide angle",
    "bottom left: east view, close angle",
    "bottom center: west view, close angle",
    "bottom right: top-down view, wide",
)

# 4K UHD 16:9 guide sheet (white field + 2px equal dividers).
# Northstar grid_guide.png: 21:9 canvas, 2×3 even cells (3 cols × 2 rows).
_GRID_GUIDE_W = 2520
_GRID_GUIDE_H = 1080
_GRID_GUIDE_COLS = 3
_GRID_GUIDE_ROWS = 2
_GRID_GUIDE_LINE_PX = 2
_GRID_GUIDE_BG = (255, 255, 255)
_GRID_GUIDE_LINE = (0, 0, 0)


def equal_grid_cell_boxes(
    width: int,
    height: int,
    *,
    cols: int = 3,
    rows: int = 3,
    line_px: int = 2,
) -> list[tuple[int, int, int, int, int, int]]:
    """Return ``(col, row, left, top, right, bottom)`` for equal cells + thin gutters.

    Internal dividers only (no outer border). Remainder pixels go to earlier
    columns/rows so the boxes tile the full canvas exactly.
    """
    line_px = max(1, int(line_px))
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    usable_w = max(cols, int(width) - (cols - 1) * line_px)
    usable_h = max(rows, int(height) - (rows - 1) * line_px)
    base_w, rem_w = divmod(usable_w, cols)
    base_h, rem_h = divmod(usable_h, rows)
    boxes: list[tuple[int, int, int, int, int, int]] = []
    y = 0
    for row in range(rows):
        cell_h = base_h + (1 if row < rem_h else 0)
        x = 0
        for col in range(cols):
            cell_w = base_w + (1 if col < rem_w else 0)
            boxes.append((col, row, x, y, x + cell_w, y + cell_h))
            x += cell_w + (line_px if col < cols - 1 else 0)
        y += cell_h + (line_px if row < rows - 1 else 0)
    return boxes


def ensure_location_grid_guide(
    project_dir: Path | str,
    *,
    width: int = _GRID_GUIDE_W,
    height: int = _GRID_GUIDE_H,
    cols: int = _GRID_GUIDE_COLS,
    rows: int = _GRID_GUIDE_ROWS,
    line_px: int = _GRID_GUIDE_LINE_PX,
    force: bool = False,
) -> Path:
    """Write/return ``locations/grid_guide.png`` — 4K 16:9 white + 2px grid lines.

    Second image_input on the spatial-off path so the model only paints inside
    cells and never moves the gutters (northstar mandates).
    """
    project_dir = Path(project_dir)
    out = project_dir / location_grid_guide_path()
    if out.is_file() and not force:
        try:
            with Image.open(out) as existing:
                if existing.size == (width, height):
                    return out
        except Exception:  # noqa: BLE001 - regenerate on any read failure
            pass
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), _GRID_GUIDE_BG)
    draw = ImageDraw.Draw(img)
    usable_w = width - (cols - 1) * line_px
    usable_h = height - (rows - 1) * line_px
    base_w, rem_w = divmod(usable_w, cols)
    base_h, rem_h = divmod(usable_h, rows)
    x = 0
    for col in range(cols - 1):
        cell_w = base_w + (1 if col < rem_w else 0)
        x += cell_w
        draw.rectangle([x, 0, x + line_px - 1, height - 1], fill=_GRID_GUIDE_LINE)
        x += line_px
    y = 0
    for row in range(rows - 1):
        cell_h = base_h + (1 if row < rem_h else 0)
        y += cell_h
        draw.rectangle([0, y, width - 1, y + line_px - 1], fill=_GRID_GUIDE_LINE)
        y += line_px
    img.save(out, format="PNG", optimize=True)
    logger.info(
        "location grid guide written %s (%sx%s line=%spx 2x3 21:9)",
        out,
        width,
        height,
        line_px,
    )
    return out


def extract_directional_location_variants(
    grid_path: Path, location_id: str
) -> dict[str, dict[str, str]]:
    """TAGGER — split + label a generated 2x2 directional location grid.

    This is the deterministic tagger for the directional integration:

    (a) split the generated 2x2 grid PNG into the four cardinal panels per
        :data:`_DIRECTION_PANEL_ORDER` (north=TL, east=TR, west=BL, south=BR),
        cropping inward to drop the title banner and the small directional labels;
    (b) save each crop as the canonical tagged artifact
        ``locations/variants/{location_id}_{north|east|west|south}.png``;
    (c) TAG each split with one deterministic mechanical record via
        :func:`observability.continuity_report.record_contact`
        (``CP_LOCATION_GRID_CUT`` / ``SRC_MECHANICAL``, carrying
        ``location_id``/``direction``/``variant``);
    (d) return a mapping ``{direction: {"path": <abs path str>, "tag": <variant filename>}}``
        so a downstream pass can resolve a split by ``(location_id, direction)``;
    (e) write the ``locations/variants/{location_id}.grid.json`` provenance
        sidecar recording the sha256 of the grid primary the cells were cut
        from (content-addressed freshness for the per-frame reader).

    The location grid includes labels and a title banner near the panel edges.
    We crop inward on all sides so the downstream frame pipeline gets clean
    direction-specific environmental refs instead of the full labeled grid.

    Fail-safe: the observability tag never raises into the run, but a record is
    still surfaced in the returned ``tag`` regardless of whether the report dir
    is configured (the tag is the canonical variant filename).
    """
    # Shared layout resolver, like every other cutter in this module. The
    # hand-rolled parent.parent this replaced only held for the LEGACY primary
    # path (locations/primary/<id>.png). Ensemble writes grids one level
    # shallower, at locations/<id>_grid.png, where parent.parent resolved to
    # the project root -- so cells landed in <project>/variants while the
    # reader looks in locations/variants (media.paths.location_variant_path)
    # and therefore never found them.
    variants_dir, contact_dir = _location_grid_project_layout(grid_path)
    variants_dir.mkdir(parents=True, exist_ok=True)

    out: dict[str, dict[str, str]] = {}
    with Image.open(grid_path) as grid:
        width, height = grid.size
        # DETERMINISTIC cut on the canonical stitched geometry. We control the
        # input skeleton's layout (bold separators + canonical cell positions) and
        # instruct nano-banana to PRESERVE it, so each cell box is computed from
        # _cell_box() and then RATIO-SCALED by the returned image's actual size
        # (nano-banana may return a different absolute resolution but the same
        # proportional 2x2). A small inner inset drops the baked cardinal label
        # chip + tolerates minor model drift at the separator seams.
        sx = width / _GRID_CANVAS_W
        sy = height / _GRID_CANVAS_H
        inset_x = round(_GRID_LABEL_BAND_PX * sx)
        inset_y = round(_GRID_LABEL_BAND_PX * sy)

        for direction, (col, row) in _DIRECTION_PANEL_ORDER.items():
            l, t, r, b = _cell_box(col, row)
            left = round(l * sx) + inset_x
            top = round(t * sy) + inset_y
            right = round(r * sx) - inset_x
            bottom = round(b * sy) - inset_y
            # Guard against a degenerate inset on a tiny image.
            if right <= left or bottom <= top:
                left, top, right, bottom = round(l * sx), round(t * sy), round(r * sx), round(b * sy)

            crop = grid.crop((left, top, right, bottom))
            # Canonical cardinal-variant filename (shared writer/reader contract).
            out_path = variants_dir / Path(location_variant_path(location_id, direction)).name
            crop.save(out_path)

            tag = out_path.name
            try:
                from observability.continuity_report import (
                    CP_LOCATION_GRID_CUT,
                    SRC_MECHANICAL,
                    record_contact,
                )

                record_contact(
                    CP_LOCATION_GRID_CUT,
                    source=SRC_MECHANICAL,
                    report_dir=contact_dir,
                    location_id=str(location_id),
                    direction=direction,
                    variant=tag,
                )
            except Exception:  # noqa: BLE001 - observability never breaks the run
                pass

            out[direction] = {"path": str(out_path), "tag": tag}

    # PROVENANCE sidecar — content-address the cut (shared helper).
    _write_grid_provenance(
        grid_path=grid_path,
        location_id=location_id,
        variants_dir=variants_dir,
        out=out,
        grid_mode="cardinal_2x2",
    )
    return _finalize_location_variant_cuts(grid_path, location_id, out, publish_six_dir=False)


# ── Panel Descriptor ──────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class PanelDesc:
    """One panel in the 2x2 directional grid."""

    direction: str       # e.g. "NORTH"
    position: str        # e.g. "Top-left"
    view_desc: str       # e.g. "front-facing wide establishing shot"
    label_corner: str    # e.g. "bottom-right inner corner"


# ── Preset Templates ─────────────────────────────────────────────

PRESET_TEMPLATES: dict[str, list[PanelDesc]] = {
    "exterior": [
        PanelDesc(
            direction="NORTH",
            position="Top-left",
            view_desc="front-facing wide establishing shot",
            label_corner="bottom-right inner corner",
        ),
        PanelDesc(
            direction="EAST",
            position="Top-right",
            view_desc="right-side wide shot",
            label_corner="bottom-left inner corner",
        ),
        PanelDesc(
            direction="WEST",
            position="Bottom-left",
            view_desc="left-side wide shot",
            label_corner="top-right inner corner",
        ),
        PanelDesc(
            direction="SOUTH",
            position="Bottom-right",
            view_desc="rear/back wide shot",
            label_corner="top-left inner corner",
        ),
    ],
    "interior": [
        PanelDesc(
            direction="NORTH",
            position="Top-left",
            view_desc="interior view looking toward the north wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="bottom-right inner corner",
        ),
        PanelDesc(
            direction="EAST",
            position="Top-right",
            view_desc="interior view looking toward the east wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="bottom-left inner corner",
        ),
        PanelDesc(
            direction="WEST",
            position="Bottom-left",
            view_desc="interior view looking toward the west wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="top-right inner corner",
        ),
        PanelDesc(
            direction="SOUTH",
            position="Bottom-right",
            view_desc="interior view looking toward the south wall — full room visible, showing furnishings, architectural details, and ambient lighting from this vantage point",
            label_corner="top-left inner corner",
        ),
    ],
}

_DIRECTIONAL_CONTINUITY_RULE = (
    "Generate each direction as a continuous view of the same location. "
    "Apply spatial logic and consistency from the neighboring directions: "
    "left and right relationships must line up across NORTH, EAST, WEST, and SOUTH, "
    "so each panel reads as the same place from a different camera-facing angle. "
    "Keep environment, structure, materials, scale, lighting, and major landmarks consistent."
)

# Fixed panel layout shared by the preset templates and the floorplan-derived
# panels: which cardinal sits where in the 2x2 grid and where its label goes.
_PANEL_LAYOUT: dict[str, tuple[str, str]] = {
    # direction -> (position, label_corner)
    "NORTH": ("Top-left", "bottom-right inner corner"),
    "EAST": ("Top-right", "bottom-left inner corner"),
    "WEST": ("Bottom-left", "top-right inner corner"),
    "SOUTH": ("Bottom-right", "top-left inner corner"),
}


# ── Floorplan → per-cardinal panels ───────────────────────────────


_CARDINAL_VIEW_KEYS: dict[str, str] = {
    "NORTH": "northfacing",
    "EAST": "eastfacing",
    "WEST": "westfacing",
    "SOUTH": "southfacing",
}


def panels_from_cardinal_views(cardinal_views: dict | None) -> list[PanelDesc] | None:
    """Per-cardinal panels from the location's SEMANTIC view text.

    ``cardinal_views`` carries the LLM-authored ``northfacing`` /
    ``southfacing`` / ``eastfacing`` / ``westfacing`` descriptions from the
    location record — the prompt-driven panel source ("what is visible when
    the camera faces that way"). This is the ONLY panel source in
    scene-construction bypass mode (no floorplan exists); in full mode it is
    the fallback when floorplan-derived panels are unavailable.

    Returns None when no cardinal carries usable text (caller falls back to
    the generic preset). A cardinal missing its text gets a direction-generic
    line so the 2x2 grid always renders all four views. Never raises.
    """
    if not isinstance(cardinal_views, dict):
        return None
    texts: dict[str, str] = {}
    for direction, key in _CARDINAL_VIEW_KEYS.items():
        value = str(cardinal_views.get(key) or "").strip()
        if value:
            texts[direction] = value
    if not texts:
        return None
    panels: list[PanelDesc] = []
    for direction, (position, label_corner) in _PANEL_LAYOUT.items():
        view = texts.get(direction)
        if view:
            desc = (
                f"view looking toward the {direction.lower()} — {view}. "
                "Render exactly what this direction's description establishes"
            )
        else:
            desc = (
                f"view looking toward the {direction.lower()} — the same "
                "location continued from the neighboring panels, consistent "
                "in structure, materials, scale, and lighting"
            )
        panels.append(PanelDesc(
            direction=direction,
            position=position,
            view_desc=desc,
            label_corner=label_corner,
        ))
    return panels


def _guide_layout(guide_path: Path | None) -> tuple[int, int, int]:
    """Pixel size and gutter width of the written ``grid_guide.png``."""
    if guide_path is not None and guide_path.is_file():
        try:
            with Image.open(guide_path) as img:
                rgb = img.convert("RGB")
                width, height = rgb.size
                pixels = rgb.load()
                line_px = _GRID_GUIDE_LINE_PX
                run = 0
                seen_field = False
                for x in range(width):
                    dark = pixels[x, 0][0] < 32 and pixels[x, 0][1] < 32 and pixels[x, 0][2] < 32
                    if dark:
                        if seen_field:
                            run += 1
                    elif run:
                        line_px = max(1, run)
                        break
                    else:
                        seen_field = True
                return width, height, line_px
        except Exception:  # noqa: BLE001 - fall back to the canonical guide
            pass
    return _GRID_GUIDE_W, _GRID_GUIDE_H, _GRID_GUIDE_LINE_PX


def _cell_boxes_from_guide(
    guide_path: Path | None,
    target_w: int,
    target_h: int,
) -> list[tuple[int, int, int, int, int, int]]:
    """Scale the created guide's 3×2 boxes onto the generated sheet."""
    guide_w, guide_h, line_px = _guide_layout(guide_path)
    source = equal_grid_cell_boxes(
        guide_w,
        guide_h,
        cols=_GRID_GUIDE_COLS,
        rows=_GRID_GUIDE_ROWS,
        line_px=line_px,
    )
    scale_x = target_w / float(guide_w)
    scale_y = target_h / float(guide_h)
    boxes: list[tuple[int, int, int, int, int, int]] = []
    for col, row, left, top, right, bottom in source:
        boxes.append(
            (
                col,
                row,
                max(0, min(target_w, int(round(left * scale_x)))),
                max(0, min(target_h, int(round(top * scale_y)))),
                max(0, min(target_w, int(round(right * scale_x)))),
                max(0, min(target_h, int(round(bottom * scale_y)))),
            )
        )
    return boxes


def extract_equal_2x3_location_variants(
    grid_path: Path,
    location_id: str,
    *,
    line_px: int = _GRID_GUIDE_LINE_PX,
    grid_role: str = "",
    cell_keys: list[str] | tuple[str, ...] | None = None,
    guide_path: Path | None = None,
) -> dict[str, dict[str, str]]:
    """Split a 21:9 / 2×3 even-celled tour grid (northstar product path).

    Cell keys default to Story Atom six-dir slices: NW/N/NE / SW/S/SE
    (row-major). Pass ``cell_keys`` (rad_000… / orb_000…) to cut the same
    geometry onto degree-view names.
    Cell boxes come from the created ``grid_guide.png`` (same gutters the
    model was told not to move), scaled onto the generated sheet.
    """
    variants_dir, contact_dir = _location_grid_project_layout(grid_path)
    variants_dir.mkdir(parents=True, exist_ok=True)
    if cell_keys:
        key_by_pos = {
            (spec.column, spec.row): str(key)
            for spec, key in zip(SPATIAL_TOUR_SPECS, cell_keys)
            if str(key).strip()
        }
    else:
        key_by_pos = {
            (spec.column, spec.row): spec.key for spec in SPATIAL_TOUR_SPECS
        }
    role = str(grid_role or "").strip().lower()
    # Authored degree-cell IDs are already canonical (for example orb_000).
    # The exterior_ prefix belongs only to the legacy implicit six-direction
    # keys; never rewrite explicit Story Atom IDs while mechanically cutting.
    key_prefix = "exterior_" if role == "exterior" and not cell_keys else ""
    out: dict[str, dict[str, str]] = {}
    resolved_guide = guide_path
    if resolved_guide is None:
        candidate = grid_path.parent / Path(location_grid_guide_path()).name
        if candidate.is_file():
            resolved_guide = candidate
    with Image.open(grid_path) as grid:
        width, height = grid.size
        boxes = _cell_boxes_from_guide(resolved_guide, width, height)
        if not boxes:
            scaled_line = max(1, round(line_px * (width / float(_GRID_GUIDE_W))))
            boxes = equal_grid_cell_boxes(
                width, height, cols=3, rows=2, line_px=scaled_line
            )
        for col, row, left, top, right, bottom in boxes:
            base_key = key_by_pos.get((col, row))
            if not base_key:
                continue
            shot_key = f"{key_prefix}{base_key}"
            inset = max(0, min(2, (right - left) // 32, (bottom - top) // 32))
            crop = grid.crop(
                (left + inset, top + inset, right - inset, bottom - inset)
            )
            out_path = variants_dir / Path(location_variant_path(location_id, shot_key)).name
            crop.save(out_path)
            tag = out_path.name
            try:
                from observability.continuity_report import (
                    CP_LOCATION_GRID_CUT,
                    SRC_MECHANICAL,
                    record_contact,
                )

                record_contact(
                    CP_LOCATION_GRID_CUT,
                    source=SRC_MECHANICAL,
                    report_dir=contact_dir,
                    location_id=str(location_id),
                    direction=shot_key,
                    shot_key=shot_key,
                    grid_mode=SPATIAL_TOUR_2X3,
                    cut_geometry="equal_2x3_guide_21x9",
                    grid_role=role or None,
                    variant=tag,
                )
            except Exception:  # noqa: BLE001
                pass
            out[shot_key] = {"path": str(out_path), "tag": tag}

    _write_grid_provenance(
        grid_path=grid_path,
        location_id=location_id,
        variants_dir=variants_dir,
        out=out,
        grid_mode=SPATIAL_TOUR_2X3,
        cut_geometry="equal_2x3",
        grid_role=role,
    )
    # Cells are already six-dir keys; still glass-tag, no spectrum aliasing.
    return _finalize_location_variant_cuts(
        grid_path, location_id, out, publish_six_dir=False
    )


def extract_equal_3x3_location_variants(
    grid_path: Path,
    location_id: str,
    *,
    line_px: int = _GRID_GUIDE_LINE_PX,
    grid_role: str = "",
) -> dict[str, dict[str, str]]:
    """Split a legacy 3×3 sheet with equal cells + thin gutters.

    Maps cells to spectrum keys by column/row so Studio/frame lookup stays stable.
    Exterior dual grids prefix keys (``exterior_wide_high``) so they do not
    clobber the interior canonical spectrum cells used by the frame pipeline.
    """
    variants_dir, contact_dir = _location_grid_project_layout(grid_path)
    variants_dir.mkdir(parents=True, exist_ok=True)
    key_by_pos = {pos: key for key, pos in _SPECTRUM_PANEL_ORDER.items()}
    role = str(grid_role or "").strip().lower()
    # Interior (or legacy single) owns unprefixed spectrum keys.
    key_prefix = "exterior_" if role == "exterior" else ""
    out: dict[str, dict[str, str]] = {}
    with Image.open(grid_path) as grid:
        width, height = grid.size
        # Scale line width with canvas vs 4K guide so gutters track the guide.
        # Legacy 16:9 3×3 guide geometry (product path is 21:9 2×3).
        spectrum_w, spectrum_h = 3840, 2160
        scaled_line = max(1, round(line_px * (width / float(spectrum_w))))
        boxes = equal_grid_cell_boxes(
            width, height, cols=3, rows=3, line_px=scaled_line
        )
        for col, row, left, top, right, bottom in boxes:
            base_key = key_by_pos.get((col, row))
            if not base_key:
                continue
            shot_key = f"{key_prefix}{base_key}"
            # Small inset keeps residual gutter pixels out of the cell crop.
            inset = max(0, min(2, (right - left) // 32, (bottom - top) // 32))
            crop = grid.crop(
                (left + inset, top + inset, right - inset, bottom - inset)
            )
            out_path = variants_dir / Path(location_variant_path(location_id, shot_key)).name
            crop.save(out_path)
            tag = out_path.name
            try:
                from observability.continuity_report import (
                    CP_LOCATION_GRID_CUT,
                    SRC_MECHANICAL,
                    record_contact,
                )

                record_contact(
                    CP_LOCATION_GRID_CUT,
                    source=SRC_MECHANICAL,
                    report_dir=contact_dir,
                    location_id=str(location_id),
                    direction=shot_key,
                    shot_key=shot_key,
                    grid_mode="shot_spectrum_3x3",
                    cut_geometry="equal_3x3_guide",
                    grid_role=role or None,
                    variant=tag,
                )
            except Exception:  # noqa: BLE001
                pass
            out[shot_key] = {"path": str(out_path), "tag": tag}

    _write_grid_provenance(
        grid_path=grid_path,
        location_id=location_id,
        variants_dir=variants_dir,
        out=out,
        grid_mode="shot_spectrum_3x3",
        grid_role=role,
    )
    # Legacy spectrum path: publish six-dir aliases for frame.camera_facing_direction.
    return _finalize_location_variant_cuts(
        grid_path, location_id, out, publish_six_dir=(role != "exterior")
    )


def build_spatial_tour_grid_prompt(
    *,
    base_prompt: str,
    media_style: str = "",
    location_id: str = "",
    location_seed: dict | None = None,
    cardinal_views: dict | None = None,
) -> str:
    """Northstar spatial-active prompt (Morpheuswire.io.md): 21:9 / 2×3 tour."""
    # Accepts either the resolved prefix text or a media_style slug; the
    # media-style prefix must LEAD the prompt on every image generation.
    style = resolve_media_style_prefix(None, media_style)
    # The assembler leads its flat prompt with the same prefix — drop it from
    # the embedded base so the style envelope appears exactly once, up front.
    base_prompt = strip_leading_media_style_prefix(base_prompt, style)
    # Structure from Morpheuswire.io.md location_reference_handler
    # ``is spatial active? → yes`` preset prompt, led by the style prefix.
    authored_views = _location_text_form(
        location_id or "location",
        location_seed=location_seed,
        cardinal_views=cardinal_views,
        base_prompt="",
    )
    return (
        f"{style} generate a grid image touring a single location. "
        "The grid cells must be coherent view of the same location, the cardinal "
        "directions are to be inferred to create grounding, assume topleft cell is "
        "north and then cycle getting different angles per cell of the same "
        "environment. Grid is to generate the view by these following descriptions: "
        "[top left: north view: wide angle], [top center: south view], "
        "[top right: west view], [bottom left: east view], "
        "[bottom center: birds eye view], [bottom right: establishing wide view] "
        f"The location is {base_prompt.strip()} "
        f"Authored cardinal view anchors: {authored_views}. "
        "[Mandates: never label cells, never change grid guidelines or move them, "
        "only generate inside the grid cells, northern views left should match what "
        "is seen in west, west view left must match what is seen in south, northern "
        "view right must match what is seen in east identity, southern view left "
        "must also match eastern identity.] "
        "If a white grid-guide or previs grid is attached, preserve its 21:9 2x3 "
        "even cell layout exactly; only generate image content inside the "
        "cells. Empty of people."
    )


def build_spatial_bypass_grid_prompt(
    *,
    base_prompt: str,
    template_type: str = "exterior",
    media_style: str = "",
    location_id: str = "",
    location_seed: dict | None = None,
) -> str:
    """Photo-tour prompt when SpatialLang/Media3D is inactive (product default).

    Morpheuswire.io.md location_reference_handler → ``is spatial active? no``:
    **21:9 / 2×3 even cells**, six Story Atom view slices (NW/N/NE/SW/S/SE),
    base still + ``grid_guide.png`` as image_input.
    """
    # Accepts either the resolved prefix text or a media_style slug; the
    # media-style prefix must LEAD the prompt on every image generation.
    style = resolve_media_style_prefix(None, media_style)
    # The assembler leads its flat prompt with the same prefix — drop it from
    # the embedded base so the style envelope appears exactly once, up front.
    base_prompt = strip_leading_media_style_prefix(base_prompt, style)
    seed = location_seed if isinstance(location_seed, dict) else {}
    name = str(seed.get("name") or location_id or "location").strip()
    tt = str(template_type or "").strip().lower()
    view_kind = "interior" if tt.startswith("int") else "exterior"
    # Northstar six-dir cell order (row-major 2×3) — interior and exterior
    # product prompts share the same topology-guide cell mandate; wording
    # differs only in space_kind ("interior" / "exterior of this location").
    cells = (
        "[top left image cell:get northwest angle wide shot]: "
        "[top middle cell: get northern angle wide shot]:"
        "[get north eastern angle wide shot] ::: "
        "[top right: get southwest angle wide shot], "
        "[bottom left cell: get southern angle wide shot], "
        "[bottom center cell: get south view: close angle], "
        "[bottom right: get southeast view, wide angle]"
    )
    # Verbatim continuity / topology mandates from Morpheuswire.io.md.
    degree_cells = seed.get("degree_cells") if isinstance(seed.get("degree_cells"), list) else []
    if degree_cells:
        mandates = (
            "[Mandates: segment the six cells with the existing grid guidelines, "
            "paint a small corner label on each cell using its degree key "
            "(rad_000 / orb_000 …), never change grid guidelines or move them, "
            "only generate inside the grid cells, the environment must share lighting "
            "sources and shadows consistently through the environment, the purpose of "
            "this image is to craft a topology guide for all areas of this environment "
            "for study and reference. This is a single image in a single state of time "
            "at the same location.]"
        )
    else:
        mandates = (
            "[Mandates: never label cells, never change grid guidelines or move them, "
            "only generate inside the grid cells, the environment must share lighting "
            "sources and shadows consistently through the environment, the purpose of "
            "this image is to craft a topology guide for all areas of this environment "
            "for study and reference. This is a single image in a single state of time "
            "at the same location.]"
        )
    if degree_cells:
        cell_bits: list[str] = []
        slots = (
            "top left",
            "top middle",
            "top right",
            "bottom left",
            "bottom center",
            "bottom right",
        )
        for index, item in enumerate(degree_cells[:6]):
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "").strip()
            prose = str(item.get("prose") or "").strip()
            slot = slots[index]
            label = key.replace("_", " ")
            cell_bits.append(
                f"[{slot} image cell: {label}"
                + (f" — {prose}" if prose else "")
                + "]"
            )
        if cell_bits:
            cells = ", ".join(cell_bits)
    seed_view = str(
        seed.get(view_kind)
        or seed.get(f"{view_kind}_description")
        or seed.get("description")
        or ""
    ).strip()
    # Prefer graph-slice prose from the caller (main_location + sub_location views).
    graph_slice = base_prompt.strip() or name
    if seed_view and seed_view not in graph_slice:
        graph_slice = f"{graph_slice} {view_kind} visual: {seed_view}."
    space_phrase = (
        "a tour of the interior of this location"
        if view_kind == "interior"
        else "a tour of the exterior of this location"
    )
    return (
        f"{style} get a image grid showing {space_phrase} in that image style. "
        f"grid cells should be {cells}, "
        f"The location is {graph_slice} "
        f"{mandates} "
        "If a white grid-guide image is attached, it is the FIXED layout template: "
        "preserve its 21:9 aspect and even 2x3 (3 columns × 2 rows) cell positions "
        "exactly; only generate image content inside the cells. Empty of people."
    )


def build_grid_prompt(
    base_prompt: str,
    template_type: str = "exterior",
    media_style: str = "",
    floorplan: dict | None = None,
    rough_grid_path: Path | str | None = None,
    cardinal_views: dict | None = None,
    *,
    location_id: str = "",
    location_seed: dict | None = None,
    grid_mode: str | None = None,
) -> str:
    """
    Assemble the location grid prompt (spectrum 3×3 or cardinal 2×2).

    When mode is ``shot_spectrum_3x3``, builds the nine-cell shot spectrum
    prompt. Otherwise builds the legacy 2×2 N/E/W/S directional prompt.

    Raises:
        ValueError: If *template_type* is not a registered preset AND no
            floorplan-derived panels are available (cardinal mode only).
    """
    mode = grid_mode or location_grid_mode(template_type)
    if mode == SPATIAL_TOUR_2X3:
        return build_spatial_tour_grid_prompt(
            base_prompt=base_prompt,
            media_style=media_style,
            location_id=location_id,
            location_seed=location_seed,
            cardinal_views=cardinal_views,
        )
    if mode == "shot_spectrum_3x3":
        return build_spectrum_grid_prompt(
            base_prompt,
            media_style=media_style,
            rough_grid_path=rough_grid_path,
            location_id=location_id,
            location_seed=location_seed,
            cardinal_views=cardinal_views,
            prompt_density=location_prompt_density(),
        )

    panels = panels_from_floorplan(floorplan)
    if panels is None:
        panels = panels_from_cardinal_views(cardinal_views)
    if panels is None:
        # Unknown/legacy template tags use a neutral interior layout. Geometry
        # still comes from the construct env whenever one is available.
        preset_key = template_type if template_type in PRESET_TEMPLATES else "interior"
        panels = PRESET_TEMPLATES.get(preset_key)
    if panels is None:
        available = ", ".join(sorted(PRESET_TEMPLATES))
        raise ValueError(
            f"Unknown location grid template '{template_type}'. "
            f"Available: {available}"
        )

    panel_lines: list[str] = []
    for p in panels:
        panel_lines.append(
            f"{p.position} panel: {p.direction} view — {p.view_desc}. "
            f"Label '{p.direction}' at {p.label_corner}."
        )

    # Accepts either the resolved prefix text or a media_style slug; the
    # media-style prefix must LEAD the prompt on every image generation.
    style = resolve_media_style_prefix(None, media_style)
    # The assembler leads its flat prompt with the same prefix — drop it from
    # the embedded base so the style envelope appears exactly once, up front.
    base_prompt = strip_leading_media_style_prefix(base_prompt, style)
    parts = [
        style,
        f"Generate a 2x2 grid image showing four directional views of {base_prompt}.",
        _DIRECTIONAL_CONTINUITY_RULE,
        "",
        *panel_lines,
        "",
        (
            "Directional label layout is fixed and must be followed exactly: "
            "NORTH = top-left panel, label in the bottom-right inner corner; "
            "EAST = top-right panel, label in the bottom-left inner corner; "
            "WEST = bottom-left panel, label in the top-right inner corner; "
            "SOUTH = bottom-right panel, label in the top-left inner corner. "
            "Do not swap panel positions or move the labels. Do not add a "
            "global title, location name, watermark, captions, signage, or any "
            "extra text beyond the four small directional labels."
        ),
        "",
    ]
    parts.append(
        "All four panels show the same location with consistent lighting, "
        "time of day, and architectural details."
    )
    if rough_grid_path:
        parts.append(
            "A directional 2x2 grid SKELETON is attached as the reference image. "
            "It is a SOLID-LIT 3D previs blockout of this exact room (not empty boxes): "
            "four cells laid out NORTH=top-left, EAST=top-right, WEST=bottom-left, "
            "SOUTH=bottom-right, separated by BOLD dark separator bars, each cell "
            "carrying a small N/E/W/S corner label. Yellow labels name landmarks "
            "(workstations, tables, racks, doors, windows). Match the spatial layout, "
            "wall-to-wall relationships, furniture massing, and landmark positions of "
            "each cell — the skeleton defines geometry; you upgrade materials using "
            "the selected media style with FULL set-dressing density "
            "(surfaces, props, lighting, materials). Do not invent a different room "
            "layout. Do not simplify away labeled structures. "
            "CRITICAL — you MUST RETURN a 2x2 grid that PRESERVES the skeleton's "
            "exact structure: the same four cells in the same positions, the same "
            "BOLD separator bars between and around the cells at the same locations, "
            "and the same N/E/W/S corner labels. Re-render only the image "
            "content INSIDE each cell. The returned grid is mechanically cut along "
            "those separator bars, so no subject or landmark may cross a boundary. "
            "Do not paint the yellow label glyphs into "
            "the final art. Do not merge, reflow, rotate, or resize the cells."
        )

    return "\n".join(parts)


# ── Handler ───────────────────────────────────────────────────────


class LocationGridHandler(BaseHandler):
    """Generate a Northstar location tour via the nano-banana chain."""

    handler_name = "location_grid"

    async def generate(self, inp: LocationGridInput) -> LocationGridOutput:
        t0 = time.monotonic()
        route = MODEL_ROUTES[self.handler_name]
        spec = RESOLUTION_SPECS[self.handler_name]
        model = route.primary  # reported on pre-chain failures
        grid_mode = location_grid_mode(getattr(inp, "template_type", "") or "")

        # ── Output path ───────────────────────────────────────
        out_dir = inp.output_dir / "locations"
        out_dir.mkdir(parents=True, exist_ok=True)
        grid_role = str(getattr(inp, "grid_role", "") or "").strip().lower()
        if grid_role not in {"exterior", "interior", ""}:
            grid_role = ""
        # Dual tour sheets: locations/{id}_exterior_grid.png | _interior_grid.png
        # Legacy single composite: locations/{id}_grid.png
        output_path = (
            inp.output_dir
            / location_photo_grid_path(
                inp.location_id,
                view_class=grid_role,
                suffix=f".{inp.output_format}",
            )
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # ── 3D previs conditioning (solid-lit media3d) ─────────
        # Spatial tour: six-cell 21:9 skeleton. Spectrum: 9-cell ~2K stitched
        # skeleton + location text strip.
        # Cardinal: 4-cell directional skeleton. Env from floorplan/seed.
        rough_grid_path: Path | None = None
        prompt_floorplan = inp.floorplan or inp.root_floorplan
        location_seed = getattr(inp, "location_seed", None)
        if not isinstance(location_seed, dict):
            location_seed = None

        construct_env = inp.construct_env if isinstance(inp.construct_env, dict) else None
        # Spatial optional: when previs is off, never build Media3D rough skeletons
        # (northstar location_reference_handler "is spatial active? → no").
        spatial_previs = location_previs_enabled()
        if not spatial_previs:
            construct_env = None
            rough_grid_path = None
        elif construct_env is not None:
            rough_grid_path = render_rough_floorplan_grid(
                None,
                inp.location_id,
                out_dir.parent,
                env=construct_env,
                location_seed=location_seed,
                cardinal_views=inp.cardinal_views,
                base_prompt=inp.prompt,
                grid_mode=grid_mode,
            )
        elif prompt_floorplan is not None and inp.root_floorplan and inp.sub_anchor is not None:
            # SUB-LOCATION: parent env + sub seed overlay for structures text
            try:
                from pipeline.graph.directional_bridge import build_env_from_floorplan
                from pipeline.graph.schema_support import Floorplan

                sub_env = build_env_from_floorplan(
                    Floorplan(**inp.root_floorplan), inp.location_id
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("sub-env build skipped for %s: %s", inp.location_id, exc)
                sub_env = None
            # Prefer multi-structure seed for solid detail when available
            seed_env = _env_from_location_seed(
                inp.location_id,
                floorplan=inp.root_floorplan,
                location_seed=location_seed,
                cardinal_views=inp.cardinal_views,
            )
            rough_grid_path = render_rough_floorplan_grid(
                None,
                inp.location_id,
                out_dir.parent,
                anchor=inp.sub_anchor,
                env=seed_env or sub_env,
                location_seed=location_seed,
                cardinal_views=inp.cardinal_views,
                base_prompt=inp.prompt,
                grid_mode=grid_mode,
            )
        elif spatial_previs:
            # Root or free-standing location: solid-lit rough only when spatial on
            rough_grid_path = render_rough_floorplan_grid(
                inp.floorplan if isinstance(inp.floorplan, dict) else None,
                inp.location_id,
                out_dir.parent,
                location_seed=location_seed,
                cardinal_views=inp.cardinal_views,
                base_prompt=inp.prompt,
                grid_mode=grid_mode,
            )

        # ── Assemble grid prompt from template / floorplan ────
        try:
            if spatial_previs:
                grid_prompt = build_grid_prompt(
                    base_prompt=inp.prompt,
                    template_type=inp.template_type,
                    media_style=inp.media_style,
                    floorplan=prompt_floorplan,
                    rough_grid_path=rough_grid_path,
                    cardinal_views=inp.cardinal_views,
                    location_id=inp.location_id,
                    location_seed=location_seed,
                    grid_mode=grid_mode,
                )
            else:
                grid_prompt = build_spatial_bypass_grid_prompt(
                    base_prompt=inp.prompt,
                    template_type=inp.template_type,
                    media_style=inp.media_style,
                    location_id=inp.location_id,
                    location_seed=location_seed,
                )
        except ValueError as exc:
            return LocationGridOutput(
                success=False,
                location_id=inp.location_id,
                error=str(exc),
                elapsed_s=time.monotonic() - t0,
            )

        logger.debug(
            "Location grid prompt for %s [%s]:\n%s",
            inp.location_id,
            inp.template_type,
            grid_prompt,
        )

        # ── Build prediction input — nano-banana chain (frame-style knobs) ──
        # Same input shape as the frame chain: literal "1K" resolution +
        # 16:9 (matching the stitched skeleton canvas). Per-model parameter
        # adaptation happens inside _run_model_chain.
        # Northstar: product + spatial tour grids are always 21:9 / 2×3.
        use_tour_aspect = grid_mode == SPATIAL_TOUR_2X3
        pred_input: dict = {
            "prompt": grid_prompt,
            "aspect_ratio": "21:9" if use_tour_aspect else (spec.aspect_ratio or "16:9"),
            "resolution": spec.resolution,           # "1K"
            "output_format": inp.output_format,
        }
        if inp.seed is not None:
            pred_input["seed"] = inp.seed

        # Conditioning images (nano-banana image_input list), send order:
        #   * spatial on  → Media3D rough skeleton (+ optional base)
        #   * spatial off → location base still, then locations/grid_guide.png
        #     (4K 16:9 white + 2px equal 3×3 lines) — plan image_input order
        condition_paths: list[Path] = []
        if getattr(inp, "base_image", None) is not None:
            base_image = Path(inp.base_image)
            if not base_image.is_file():
                return LocationGridOutput(
                    success=False,
                    location_id=inp.location_id,
                    error=(
                        "missing location parent still; refused to generate a "
                        "tour from prose alone"
                    ),
                    elapsed_s=time.monotonic() - t0,
                )
            condition_paths.append(base_image)
        else:
            base_image = None
        if spatial_previs and rough_grid_path is not None and rough_grid_path.exists():
            condition_paths.append(Path(rough_grid_path))
        guide_path: Path | None = None
        if not spatial_previs:
            try:
                guide_path = ensure_location_grid_guide(inp.output_dir)
            except Exception as exc:  # noqa: BLE001 - guide is additive
                logger.warning("grid_guide generation failed for %s: %s", inp.location_id, exc)
                guide_path = None
            if guide_path is not None and guide_path.is_file() and guide_path not in condition_paths:
                condition_paths.append(guide_path)
        if condition_paths:
            try:
                image_uris = await self.upload_many(condition_paths)
                if image_uris:
                    pred_input["image_input"] = image_uris
                    logger.info(
                        "Location grid %s conditioned on %s (spatial_previs=%s)",
                        inp.location_id,
                        [p.name for p in condition_paths],
                        spatial_previs,
                    )
            except Exception as exc:  # noqa: BLE001 — parent still is required
                if base_image is not None:
                    logger.warning(
                        "location parent still upload failed for %s — refusing prose tour",
                        inp.location_id,
                        exc_info=True,
                    )
                    return LocationGridOutput(
                        success=False,
                        location_id=inp.location_id,
                        error=f"location parent still upload failed: {exc}",
                        elapsed_s=time.monotonic() - t0,
                    )
                logger.warning(
                    "location grid conditioning upload skipped for %s: %s",
                    inp.location_id, exc,
                )

        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            asset_id=inp.location_id,
        )
        generation_metadata = {
            "asset_kind": "location_grid",
            "generation_stage": "base",
            "location_id": inp.location_id,
            "template_type": inp.template_type,
            "grid_mode": grid_mode,
            "output_asset_path": str(output_path.relative_to(inp.output_dir)),
            "media_style": inp.media_style,
        }

        # ── Call Replicate (nano-banana-2-lite -> nano-banana-pro) ──
        # _run_model_chain adapts the input per model and records the cost
        # row for whichever chain member succeeds.
        ledger_assets: list[dict] = []
        if rough_grid_path is not None and rough_grid_path.exists() and pred_input.get("image_input"):
            ledger_assets.append({
                "position": 1,
                "label": rough_grid_path.stem,
                "kind": "floorplan_grid",
                "source": str(rough_grid_path),
            })
        try:
            with generation_ledger(
                input_assets=ledger_assets,
                prompt_text=grid_prompt,
                output_asset_path=str(output_path.relative_to(inp.output_dir)),
            ):
                prediction, model = await self._run_model_chain(
                    self.handler_name,
                    pred_input,
                    extra_headers=request_headers,
                    generation_metadata=generation_metadata,
                )
        except Exception as exc:
            return LocationGridOutput(
                success=False,
                location_id=inp.location_id,
                error=str(exc),
                elapsed_s=time.monotonic() - t0,
            )

        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "Generation failed")
            logs = prediction.get("logs", "") or ""
            detail = prediction.get("error_detail")
            if not isinstance(detail, dict):
                detail = classify_replicate_error(error_msg, logs)
            # Carry the directional skeleton into the rescue so the xAI fallback
            # still anchors each cardinal panel to the intended geometry (the
            # nominal path conditions on this same rough grid). Without it the
            # rescue degrades to text-only and loses cardinal alignment.
            rescue_refs = (
                [rough_grid_path]
                if rough_grid_path is not None and rough_grid_path.exists()
                else []
            )
            xai_rescue = await self._try_xai_image_rescue(
                pred_input,
                reference_paths=rescue_refs,
                output_path=output_path,
                error_detail=detail,
                sensitive_context=inp.sensitive_context,
                extra_headers=request_headers,
            )
            if xai_rescue:
                prediction, model = xai_rescue
            else:
                return LocationGridOutput(
                    success=False,
                    location_id=inp.location_id,
                    model_used=model,
                    error=error_msg,
                    error_detail=detail,
                    elapsed_s=time.monotonic() - t0,
                )

        # Cost accounting: the Replicate chain records inside _run_model_chain;
        # the xAI rescue (local_output_path set) records via _track_xai_image_cost.

        local_output_path = prediction.get("local_output_path")
        if local_output_path:
            output_path = Path(local_output_path)
        else:
            output_url = self.extract_output_url(prediction)
            if not output_url:
                return LocationGridOutput(
                    success=False,
                    location_id=inp.location_id,
                    model_used=model,
                    error="No output URL in prediction response",
                    elapsed_s=time.monotonic() - t0,
                )

            # ── Download result ───────────────────────────────────
            await self.download_output(output_url, output_path)
        # Northstar: product grids are 21:9 / 2×3 even cells (grid_guide gutters).
        # Spatial-on may use the same even 2×3 layout after the model returns.
        if grid_mode == SPATIAL_TOUR_2X3:
            degree_keys = [
                str(item.get("key") or "").strip()
                for item in (
                    (location_seed or {}).get("degree_cells")
                    if isinstance((location_seed or {}).get("degree_cells"), list)
                    else []
                )
                if isinstance(item, dict) and str(item.get("key") or "").strip()
            ]
            variants = extract_equal_2x3_location_variants(
                output_path,
                inp.location_id,
                grid_role=grid_role,
                cell_keys=degree_keys or None,
                guide_path=guide_path,
            )
        elif not spatial_previs:
            # Legacy spectrum path only when env forces shot_spectrum_3x3.
            variants = extract_equal_3x3_location_variants(
                output_path,
                inp.location_id,
                grid_role=grid_role,
            )
        else:
            variants = extract_location_variants(
                output_path, inp.location_id, grid_mode=grid_mode
            )
        variant_paths = {
            key: Path(str(info.get("path")))
            for key, info in variants.items()
            if isinstance(info, dict) and info.get("path")
        }
        provenance_path = (
            output_path.parent.parent
            / "variants"
            / Path(location_grid_provenance_path(inp.location_id)).name
        )
        # Prefer role-specific provenance when dual grids are written.
        if grid_role in {"exterior", "interior"}:
            role_prov = (
                output_path.parent.parent
                / "variants"
                / f"{inp.location_id}_{grid_role}.grid.json"
            )
            if role_prov.exists():
                provenance_path = role_prov
        # Keep a legacy single-grid alias when interior dual sheet lands so older
        # readers still resolve locations/{id}_grid.png.
        if grid_role == "interior" and output_path.is_file():
            legacy = out_dir / f"{inp.location_id}_grid.{inp.output_format}"
            try:
                if legacy.resolve() != output_path.resolve():
                    import shutil

                    shutil.copy2(output_path, legacy)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "legacy grid alias copy failed for %s", inp.location_id, exc_info=True
                )
        logger.info(
            "Location grid generated for %s mode=%s template=%s role=%s via %s at %s resolution=%s rough=%s",
            inp.location_id,
            grid_mode,
            inp.template_type,
            grid_role or "legacy",
            model,
            spec.aspect_ratio,
            spec.resolution,
            bool(rough_grid_path and Path(rough_grid_path).exists()),
        )

        return LocationGridOutput(
            success=True,
            location_id=inp.location_id,
            image_path=output_path,
            model_used=model,
            resolution=spec.resolution or "",
            grid_mode=grid_mode,
            grid_role=grid_role,
            rough_grid_path=rough_grid_path,
            variant_paths=variant_paths,
            provenance_path=provenance_path if provenance_path.exists() else None,
            elapsed_s=time.monotonic() - t0,
        )

    def _make_error_output(
        self, inp: LocationGridInput, exc: Exception,
    ) -> LocationGridOutput:
        """Return a typed error output for batch failure isolation."""
        return LocationGridOutput(
            success=False,
            location_id=getattr(inp, "location_id", ""),
            error=f"{type(exc).__name__}: {exc}",
        )
