"""
Location Grid Handler — Generate 2x2 directional location reference images.

Model: google/nano-banana-pro (direct, NO fallback chain per spec).
Aspect: 16:9 | Resolution: 2K (2048x1152 equivalent).
Grid: 2x2 — NORTH (front), EAST (right), WEST (left), SOUTH (back).
Input: Location definition + preset template.
Output: Single composite grid image.

@AI_STATUS:COMPLETE
@AI_DEPENDS: handlers/base.py:BaseHandler,adapt_input_for_model
@AI_DEPENDS: handlers/models.py:LocationGridInput,LocationGridOutput
@AI_WARN: Cell extraction assumes the generated image is a uniform grid.
@AI_REASONING: No fallback chain — user spec says "direct to pro".
    We call nano-banana-pro directly via _replicate_predict instead
    of _run_model_chain. Tenacity retry still handles transient HTTP
    errors (429/500/503) at the call level.
    Template system injects directional panel descriptions into the
    prompt so the model generates a consistent 2x2 grid.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from media.paths import location_variant_path

from .base import BaseHandler, _replicate_cost_shape, adapt_input_for_model, classify_replicate_error
from .models import (
    MODEL_ROUTES,
    RESOLUTION_SPECS,
    LocationGridInput,
    LocationGridOutput,
)

logger = logging.getLogger("pipeline.handlers.location_grid")

_DIRECTION_PANEL_ORDER: dict[str, tuple[int, int]] = {
    "north": (0, 0),
    "east": (1, 0),
    "west": (0, 1),
    "south": (1, 1),
}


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
        so a downstream pass can resolve a split by ``(location_id, direction)``.

    The location grid includes labels and a title banner near the panel edges.
    We crop inward on all sides so the downstream frame pipeline gets clean
    direction-specific environmental refs instead of the full labeled grid.

    Fail-safe: the observability tag never raises into the run, but a record is
    still surfaced in the returned ``tag`` regardless of whether the report dir
    is configured (the tag is the canonical variant filename).
    """
    variants_dir = grid_path.parent.parent / "variants"
    variants_dir.mkdir(parents=True, exist_ok=True)

    out: dict[str, dict[str, str]] = {}
    with Image.open(grid_path) as grid:
        width, height = grid.size
        half_w = width // 2
        half_h = height // 2
        pad_x = max(40, int(half_w * 0.16))
        pad_y = max(40, int(half_h * 0.18))
        top_row_extra = max(pad_y, int(half_h * 0.24))

        for direction, (col, row) in _DIRECTION_PANEL_ORDER.items():
            left = col * half_w
            top = row * half_h
            right = left + half_w
            bottom = top + half_h

            inner_left = left + pad_x
            inner_right = right - pad_x
            inner_top = top + (top_row_extra if row == 0 else pad_y)
            inner_bottom = bottom - pad_y

            crop = grid.crop((inner_left, inner_top, inner_right, inner_bottom))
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
                    location_id=str(location_id),
                    direction=direction,
                    variant=tag,
                )
            except Exception:  # noqa: BLE001 - observability never breaks the run
                pass

            out[direction] = {"path": str(out_path), "tag": tag}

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


def render_rough_floorplan_grid(
    floorplan: dict | None,
    location_id: str,
    output_dir: Path,
    provider: object | None = None,
) -> Path | None:
    """Render a rough 2x2 directional grid PNG from the floorplan via the engine.

    Builds the deterministic directional ``env`` from the floorplan (shared with
    :func:`pipeline.graph.directional_bridge.build_env_from_floorplan`), solves a
    global camera looking toward each cardinal wall, and renders each view. It
    prefers the engine's 3D capture (puppeteer + three), falling back to the pure
    SVG schematic rasterized via cairosvg, and finally a flat placeholder panel.
    The four views are composited NORTH/EAST over WEST/SOUTH and written to
    ``{output_dir}/locations/rough_location_{location_id}_grid.png``.

    Returns the PNG path, or None when no floorplan is authored or rendering is
    unavailable — the caller then conditions on text alone (legacy behaviour).
    Fully fail-safe: any rendering error returns None and never breaks the run.
    """
    if not isinstance(floorplan, dict) or not (floorplan.get("walls") or floorplan.get("objects")):
        return None
    try:
        from pipeline.graph.directional_bridge import build_env_from_floorplan, cardinal_camera
        from pipeline.graph.schema_support import Floorplan

        env = build_env_from_floorplan(Floorplan(**floorplan), location_id)
        if not env:
            return None

        locations_dir = Path(output_dir) / "locations"
        locations_dir.mkdir(parents=True, exist_ok=True)
        out_path = locations_dir / f"rough_location_{location_id}_grid.png"

        panel_w, panel_h = 384, 256
        panels = _render_cardinal_panels(env, panel_w, panel_h, provider)
        if not panels:
            return None

        grid = Image.new("RGB", (panel_w * 2, panel_h * 2), (14, 17, 22))
        positions = {
            "north": (0, 0),
            "east": (panel_w, 0),
            "west": (0, panel_h),
            "south": (panel_w, panel_h),
        }
        for facing, img in panels.items():
            grid.paste(img, positions[facing])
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
) -> dict[str, "Image.Image"]:
    """Render the four cardinal views into PIL images. Best-effort per panel."""
    import io

    from pipeline.graph.directional_bridge import cardinal_camera

    if provider is None:
        from pipeline.directional import DirectionalProvider
        provider = DirectionalProvider()

    out: dict[str, Image.Image] = {}
    for facing in ("north", "east", "west", "south"):
        camera = cardinal_camera(env, facing)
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
            "A rough directional layout reference image is attached: it is a "
            "blocked-out 3D/top-down schematic of this exact room showing the "
            "wall positions, openings, and key landmark placement for each "
            "cardinal view. Match the spatial layout, wall-to-wall relationships, "
            "and landmark positions of that reference in the corresponding panels "
            "(it defines the geometry, not the final art style)."
        )

    return "\n".join(parts)


# ── Handler ───────────────────────────────────────────────────────


class LocationGridHandler(BaseHandler):
    """Generate 2x2 directional grid via nano-banana-pro (16:9, 2K)."""

    handler_name = "location_grid"

    async def generate(self, inp: LocationGridInput) -> LocationGridOutput:
        t0 = time.monotonic()
        route = MODEL_ROUTES[self.handler_name]
        spec = RESOLUTION_SPECS[self.handler_name]
        model = route.primary  # google/nano-banana-pro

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
        if inp.floorplan:
            rough_grid_path = render_rough_floorplan_grid(
                inp.floorplan, inp.location_id, out_dir.parent,
            )

        # ── Assemble grid prompt from template / floorplan ────
        try:
            grid_prompt = build_grid_prompt(
                base_prompt=inp.prompt,
                template_type=inp.template_type,
                media_style=inp.media_style,
                floorplan=inp.floorplan,
                rough_grid_path=rough_grid_path,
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

        # ── Build prediction input — direct to Pro, no chain ──
        pred_input: dict = {
            "prompt": grid_prompt,
            "aspect_ratio": spec.aspect_ratio,      # "16:9"
            "resolution": spec.resolution,           # "2K"
            "output_format": inp.output_format,
            "safety_filter_level": "block_only_high",
        }
        if inp.seed is not None:
            pred_input["seed"] = inp.seed

        # Pass the rough directional grid as a CONDITIONING reference image so the
        # model anchors each cardinal panel to the intended geometry. nano-banana
        # consumes conditioning via `image_input` (a list of image URIs). Best
        # effort: an upload failure degrades gracefully to text-only conditioning.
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
        try:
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
            xai_rescue = await self._try_xai_image_rescue(
                pred_input,
                reference_paths=[],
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
            "Location grid generated for %s [%s] at %s %s",
            inp.location_id,
            inp.template_type,
            spec.aspect_ratio,
            spec.resolution,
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
