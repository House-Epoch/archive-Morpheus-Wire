"""
Location Grid Handler — Generate 2x2 directional location reference images.

Model: openai/gpt-image-2 (direct, NO fallback chain per spec).
Aspect: 3:2 | Quality: high.
Grid: 2x2 — NORTH (front), EAST (right), WEST (left), SOUTH (back).
Input: Location definition + preset template.
Output: Single composite grid image.

@AI_STATUS:COMPLETE
@AI_DEPENDS: handlers/base.py:BaseHandler,adapt_input_for_model
@AI_DEPENDS: handlers/models.py:LocationGridInput,LocationGridOutput
@AI_WARN: Cell extraction assumes the generated image is a uniform grid.
@AI_REASONING: No fallback chain — user spec says "direct to gpt-image-2".
    We call openai/gpt-image-2 directly via _replicate_predict instead
    of _run_model_chain. Tenacity retry still handles transient HTTP
    errors (429/500/503) at the call level.
    Template system injects directional panel descriptions into the
    prompt so the model generates a consistent 2x2 grid.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from media.paths import location_grid_provenance_path, location_variant_path

from .base import BaseHandler, _replicate_cost_shape, adapt_input_for_model, classify_replicate_error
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
    "north": (0, 0),
    "east": (1, 0),
    "west": (0, 1),
    "south": (1, 1),
}

# ── Canonical stitched-grid geometry ──────────────────────────────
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
    variants_dir = grid_path.parent.parent / "variants"
    variants_dir.mkdir(parents=True, exist_ok=True)
    # Project logs dir for default-on contact logging: the grid lives at
    # <project>/locations/primary/<id>.png, so logs is two levels up + /logs.
    contact_dir = grid_path.parent.parent.parent / "logs"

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

    # PROVENANCE sidecar — content-address the cut. Records the sha256 of the
    # exact grid primary these four cells were carved from so the reader
    # (ReferenceImageCollector._resolve_location) can detect a primary that was
    # replaced OUTSIDE this cutter (e.g. an agent tool overwriting it with a
    # flat, non-grid image) and refuse to serve the stale cells or quarter the
    # unverified primary. Fail-safe: a sidecar write error never breaks the cut.
    try:
        from .reference_pack import _sha256

        digest = _sha256(grid_path)
        if digest:
            sidecar = variants_dir / Path(location_grid_provenance_path(location_id)).name
            sidecar.write_text(
                json.dumps(
                    {
                        "location_id": str(location_id),
                        "grid_primary": grid_path.name,
                        "grid_sha256": digest,
                        "cut_at": datetime.now(timezone.utc).isoformat(),
                        "cells": sorted(info["tag"] for info in out.values()),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
    except Exception:  # noqa: BLE001 - provenance is additive; never break the cut
        logger.warning("grid provenance sidecar write failed for %s", location_id, exc_info=True)

    return out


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


def render_rough_floorplan_grid(
    floorplan: dict | None,
    location_id: str,
    output_dir: Path,
    provider: object | None = None,
    *,
    anchor: dict | None = None,
    env: dict | None = None,
) -> Path | None:
    """Stitch the engine's four cardinal renders into the 2x2 skeleton for nano-banana.

    Builds the deterministic directional ``env`` from the floorplan (shared with
    :func:`pipeline.graph.directional_bridge.build_env_from_floorplan`), solves the
    wall-elevation camera for each cardinal wall, and renders each view. It prefers
    the engine's 3D capture (puppeteer + three), falling back to the pure SVG
    schematic rasterized via cairosvg, and finally a flat placeholder panel. The
    four views are stitched onto the canonical high-res canvas (``_GRID_CANVAS_W`` x
    ``_GRID_CANVAS_H``) in canonical panel order (NORTH=TL, EAST=TR, WEST=BL,
    SOUTH=BR) with BOLD separator bands + N/E/W/S labels, then written to
    ``{output_dir}/locations/rough_location_{location_id}_grid.png``. This labeled
    skeleton is the conditioning image_input for the strict cell-preserving prompt,
    and its known geometry is what makes downstream dissection deterministic.

    ``env`` lets a caller pass a prebuilt directional env (e.g. a SUB-location reusing
    its root's floorplan); ``anchor`` positions the cardinal cameras at the
    sub-location's spot within that env. Absent → room-centered root grid from
    ``floorplan``.

    Returns the PNG path, or None when no geometry is available or rendering fails —
    the caller then conditions on text alone (legacy behaviour). Fully fail-safe.
    """
    try:
        from pipeline.graph.directional_bridge import build_env_from_floorplan
        from pipeline.graph.schema_support import Floorplan

        if env is None:
            if not isinstance(floorplan, dict) or not (
                floorplan.get("walls") or floorplan.get("objects")
            ):
                return None
            env = build_env_from_floorplan(Floorplan(**floorplan), location_id)
        if not env:
            return None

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
                "location_grid_cut", source="engine",
                location_id=str(location_id), rough_grid=out_path.name,
                panels=sorted(panels.keys()),
            )
        except Exception:  # noqa: BLE001 — observability never breaks the run
            pass
        return out_path
    except Exception as exc:  # noqa: BLE001 — additive + fail-safe; never break generation
        logger.warning("rough floorplan grid render skipped for %s: %s", location_id, exc)
        return None


def _render_cardinal_panels(
    env: dict,
    width: int,
    height: int,
    provider: object | None,
    anchor: dict | None = None,
) -> dict[str, "Image.Image"]:
    """Render the four cardinal views into PIL images. Best-effort per panel.

    ``anchor`` (normalized ``{x, z}`` in -1..1, parent-room coords) positions the
    cardinal cameras at a SUB-location's authored spot within the root env — the
    camera keeps the wall-elevation retreat but is laterally anchored to the sub,
    so a sublocation's grid is its own directional view of the shared room. Absent
    → behaves as the room-centered root grid.
    """
    import io

    from pipeline.graph.directional_bridge import cardinal_camera

    if provider is None:
        from pipeline.directional import DirectionalProvider
        provider = DirectionalProvider()

    out: dict[str, Image.Image] = {}
    for facing in ("north", "east", "west", "south"):
        camera = cardinal_camera(env, facing, anchor)
        img: Image.Image | None = None
        # 1) Preferred: engine 3D capture (puppeteer + three) straight to PNG.
        try:
            import tempfile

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
        # 2) Fallback: pure SVG schematic rasterized via cairosvg.
        if img is None:
            try:
                import cairosvg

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
        # 3) Last resort: flat labeled placeholder so the panel still exists.
        if img is None:
            img = Image.new("RGB", (width, height), (27, 34, 48))
        out[facing] = img
    return out


# ── Prompt Builder ────────────────────────────────────────────────


def build_grid_prompt(
    base_prompt: str,
    template_type: str = "exterior",
    media_style: str = "",
    floorplan: dict | None = None,
    rough_grid_path: Path | str | None = None,
    cardinal_views: dict | None = None,
) -> str:
    """
    Assemble the full 2x2 grid prompt from a base location description
    and a preset template.

    Layout::

        ┌──────────┬──────────┐
        │  NORTH   │  EAST    │
        ├──────────┼──────────┤
        │  WEST    │  SOUTH   │
        └──────────┴──────────┘

    When ``floorplan`` (JSON ``Floorplan.model_dump()``) is supplied and yields
    usable per-cardinal panels, those derived panels are used instead of the
    generic preset template, so each panel renders the intended cardinal wall
    (desc + openings + landmarks). When ``rough_grid_path`` is given a line is
    added telling the model the attached reference image is a rough top-down/
    directional layout to match. Both are additive: absent → legacy behaviour.

    Raises:
        ValueError: If *template_type* is not a registered preset AND no
            floorplan-derived panels are available.
    """
    panels = panels_from_floorplan(floorplan)
    if panels is None:
        panels = panels_from_cardinal_views(cardinal_views)
    if panels is None:
        panels = PRESET_TEMPLATES.get(template_type)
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

    parts = [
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
    if media_style:
        parts.append(media_style)
    parts.append(
        "All four panels show the same location with consistent lighting, "
        "time of day, and architectural details."
    )
    if rough_grid_path:
        parts.append(
            "A directional 2x2 grid SKELETON is attached as the reference image. "
            "It is a blocked-out 3D schematic of this exact room: four cells laid "
            "out NORTH=top-left, EAST=top-right, WEST=bottom-left, SOUTH=bottom-right, "
            "separated by BOLD dark separator bars, each cell carrying a small "
            "N/E/W/S corner label. Match the spatial layout, wall-to-wall "
            "relationships, and landmark positions of each cell (the skeleton "
            "defines the geometry, not the final art style). "
            "CRITICAL — you MUST RETURN a 2x2 grid that PRESERVES the skeleton's "
            "exact structure: the same four cells in the same positions, the same "
            "BOLD separator bars between and around the cells at the same locations, "
            "and the same N/E/W/S corner labels. Re-render only the photographic "
            "content INSIDE each cell. Do not merge, reflow, rotate, or resize the "
            "cells, and do not remove or move the separators or labels — the four "
            "panels are mechanically cut back out along those separator boundaries."
        )

    return "\n".join(parts)


# ── Handler ───────────────────────────────────────────────────────


class LocationGridHandler(BaseHandler):
    """Generate 2x2 directional grid via openai/gpt-image-2 (3:2, high)."""

    handler_name = "location_grid"

    async def generate(self, inp: LocationGridInput) -> LocationGridOutput:
        t0 = time.monotonic()
        route = MODEL_ROUTES[self.handler_name]
        spec = RESOLUTION_SPECS[self.handler_name]
        model = route.primary  # openai/gpt-image-2

        # ── Output path ───────────────────────────────────────
        out_dir = inp.output_dir / "locations"
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = out_dir / f"{inp.location_id}_grid.{inp.output_format}"

        # ── Floorplan conditioning (STEP 2) ───────────────────
        # When the location authored a top-down floorplan (carried as JSON), render
        # a rough directional grid from the engine and derive per-cardinal panel
        # text from the matching walls. Additive + fail-safe: a missing floorplan
        # or a failed render leaves rough_grid_path=None and falls back to the
        # generic preset template path.
        rough_grid_path: Path | None = None
        from pipeline.graph.directional import scene_construction_bypassed

        if scene_construction_bypassed():
            # The 3D layer is bypassed (extracted to a microservice): ignore
            # any floorplan that reached this request — the location image is
            # generated purely from the semantic per-cardinal descriptions
            # (no rough-grid previs render, no img2img conditioning).
            prompt_floorplan = None
        else:
            # The floorplan used for per-cardinal panel TEXT: a sub-location
            # borrows the parent root's walls/openings/landmarks for its
            # directional descriptions.
            prompt_floorplan = inp.floorplan or inp.root_floorplan
        if prompt_floorplan is not None and inp.root_floorplan and inp.sub_anchor is not None:
            # SUB-LOCATION (first-class): build the directional env from the parent
            # root floorplan and position the cardinal cameras at the sub's
            # authored {x, z} spot within that room.
            try:
                from pipeline.graph.directional_bridge import build_env_from_floorplan
                from pipeline.graph.schema_support import Floorplan

                sub_env = build_env_from_floorplan(
                    Floorplan(**inp.root_floorplan), inp.location_id
                )
            except Exception as exc:  # noqa: BLE001 — fall back to text-only conditioning
                logger.warning("sub-env build skipped for %s: %s", inp.location_id, exc)
                sub_env = None
            if sub_env:
                rough_grid_path = render_rough_floorplan_grid(
                    None, inp.location_id, out_dir.parent,
                    anchor=inp.sub_anchor, env=sub_env,
                )
        elif prompt_floorplan is not None and inp.floorplan:
            rough_grid_path = render_rough_floorplan_grid(
                inp.floorplan, inp.location_id, out_dir.parent,
            )

        # ── Assemble grid prompt from template / floorplan ────
        try:
            grid_prompt = build_grid_prompt(
                base_prompt=inp.prompt,
                template_type=inp.template_type,
                media_style=inp.media_style,
                floorplan=prompt_floorplan,
                rough_grid_path=rough_grid_path,
                cardinal_views=inp.cardinal_views,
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

        # ── Build prediction input — direct to gpt-image-2, no chain ──
        # gpt-image-2 takes a quality tier (not a 1K/2K resolution) and a
        # `moderation` knob instead of safety_filter_level; "low" mirrors the
        # permissive "block_only_high" posture the grid used before.
        # adapt_input_for_model drops anything gpt-image-2 won't accept (seed)
        # and renames image_input -> input_images.
        pred_input: dict = {
            "prompt": grid_prompt,
            "aspect_ratio": spec.aspect_ratio,      # "3:2"
            "quality": spec.quality,                 # "high"
            "output_format": inp.output_format,
            "moderation": "low",
        }
        if inp.seed is not None:
            pred_input["seed"] = inp.seed

        # Pass the rough directional grid as a CONDITIONING reference image so the
        # model anchors each cardinal panel to the intended geometry. We stage it
        # under `image_input`; adapt_input_for_model renames it to gpt-image-2's
        # `input_images` (a list of image URIs). Best effort: an upload failure
        # degrades gracefully to text-only conditioning.
        if rough_grid_path is not None and rough_grid_path.exists():
            try:
                image_uris = await self.upload_many([rough_grid_path])
                if image_uris:
                    pred_input["image_input"] = image_uris
                    logger.info(
                        "Location grid %s conditioned on rough floorplan grid %s",
                        inp.location_id, rough_grid_path.name,
                    )
            except Exception as exc:  # noqa: BLE001 — conditioning is additive
                logger.warning(
                    "rough grid conditioning upload skipped for %s: %s",
                    inp.location_id, exc,
                )

        adapted = adapt_input_for_model(model, pred_input)
        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            asset_id=inp.location_id,
        )

        # ── Call Replicate ────────────────────────────────────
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
                prediction = await self._replicate_predict_with_safety_retries(
                    model,
                    adapted,
                    extra_headers=request_headers,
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

        if not prediction.get("local_output_path"):
            multiplier, kind = _replicate_cost_shape(model, adapted)
            self._track_replicate_cost(
                model=model,
                prediction=prediction,
                extra_headers=request_headers,
                per_call_multiplier=multiplier,
                request_kind=kind,
                billing_input=adapted,
                generation_metadata={
                    "asset_kind": "location_grid",
                    "generation_stage": "base",
                    "location_id": inp.location_id,
                    "template_type": inp.template_type,
                    "output_asset_path": str(output_path.relative_to(inp.output_dir)),
                    "media_style": inp.media_style,
                },
            )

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
        extract_directional_location_variants(output_path, inp.location_id)
        logger.info(
            "Location grid generated for %s [%s] at %s quality=%s",
            inp.location_id,
            inp.template_type,
            spec.aspect_ratio,
            spec.quality,
        )

        return LocationGridOutput(
            success=True,
            location_id=inp.location_id,
            image_path=output_path,
            model_used=model,
            resolution=spec.resolution or "",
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
