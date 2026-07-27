"""STEP 3 — TAGGER: split + label the generated 2x2 directional location grid.

Proves :func:`pipeline.handlers.location_grid.extract_directional_location_variants`
is the deterministic tagger:

(a) splits a 2x2 grid PNG into the four cardinal panels per the canonical
    layout (north=TL, east=TR, west=BL, south=BR), cropping inward;
(b) saves each as ``locations/variants/{location_id}_{direction}.png``;
(c) emits one mechanical continuity-report record per split
    (``CP_LOCATION_GRID_CUT`` / ``SRC_MECHANICAL``);
(d) returns ``{direction: {"path", "tag"}}`` so downstream can resolve a split
    by ``(location_id, direction)``.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from observability.continuity_report import (
    CP_LOCATION_GRID_CUT,
    SRC_MECHANICAL,
    read_records,
)
from pipeline.handlers.location_grid import (
    _DIRECTION_PANEL_ORDER,
    _GRID_CANVAS_H,
    _GRID_CANVAS_W,
    _GRID_LABEL_BAND_PX,
    _GRID_SEP_COLOR,
    _SPATIAL_TOUR_CANVAS_H,
    _SPATIAL_TOUR_CANVAS_W,
    _SPATIAL_TOUR_PANEL_ORDER,
    _SPATIAL_TOUR_SEP,
    _cell_box,
    extract_directional_location_variants,
    extract_spatial_tour_location_variants,
)

# Distinct solid color per cardinal so we can prove each crop comes from the
# correct quadrant of the grid (north=TL, east=TR, west=BL, south=BR).
_QUADRANT_COLOR: dict[str, tuple[int, int, int]] = {
    "north": (200, 30, 30),    # top-left
    "east": (30, 200, 30),     # top-right
    "west": (30, 30, 200),     # bottom-left
    "south": (200, 200, 30),   # bottom-right
}

# A loud sentinel painted INTO the label-band inset of every cell. The
# deterministic dissection insets this band out, so it must never appear in any
# cut cell's center pixel — proving the cut lands inside the cell, not on the
# label chip / separator seam.
_LABEL_BAND_COLOR: tuple[int, int, int] = (255, 0, 255)


def _make_sample_grid(
    grid_path: Path,
    width: int = _GRID_CANVAS_W,
    height: int = _GRID_CANVAS_H,
) -> None:
    """Write a sample grid PNG on the canonical stitched layout.

    Paints each cardinal cell at its :func:`_cell_box` position on a
    ``_GRID_CANVAS_W`` x ``_GRID_CANVAS_H`` canvas, leaving the inter-cell /
    border gaps as the separator color (exactly how ``render_rough_floorplan_grid``
    builds the skeleton). A loud label-band sentinel is painted into the inset
    band of every cell so the test can prove deterministic dissection insets it
    out. The fixture is ratio-scalable: callers may pass any (width, height) and
    the cells stay proportional, mirroring how nano-banana may return a different
    absolute resolution of the same 2x2.
    """
    grid_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), _GRID_SEP_COLOR)
    sx = width / _GRID_CANVAS_W
    sy = height / _GRID_CANVAS_H
    band_x = round(_GRID_LABEL_BAND_PX * sx)
    band_y = round(_GRID_LABEL_BAND_PX * sy)
    for direction, (col, row) in _DIRECTION_PANEL_ORDER.items():
        l, t, r, b = _cell_box(col, row)
        left, top = round(l * sx), round(t * sy)
        right, bottom = round(r * sx), round(b * sy)
        # Whole cell painted as the label-band sentinel first...
        img.paste(
            Image.new("RGB", (right - left, bottom - top), _LABEL_BAND_COLOR),
            (left, top),
        )
        # ...then the interior (inside the inset band) painted the cell color, so
        # the band sentinel survives only in the inset region the cutter drops.
        inner_l, inner_t = left + band_x, top + band_y
        inner_r, inner_b = right - band_x, bottom - band_y
        if inner_r > inner_l and inner_b > inner_t:
            img.paste(
                Image.new("RGB", (inner_r - inner_l, inner_b - inner_t), _QUADRANT_COLOR[direction]),
                (inner_l, inner_t),
            )
    img.save(grid_path)


def test_tagger_splits_labels_and_tags(tmp_path: Path, monkeypatch) -> None:
    # Gate observability ON so we can read back the mechanical tag records.
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    # Canonical layout: grid lives at locations/<id>_grid.png, variants go to
    # the canonical locations/variants/ dir.
    grid_path = tmp_path / "locations" / "loc_hall_grid.png"
    _make_sample_grid(grid_path)

    location_id = "loc_hall"
    result = extract_directional_location_variants(grid_path, location_id)

    # (d) mapping shape: every cardinal resolves to {path, tag}.
    assert set(result) == {"north", "east", "west", "south"}
    for direction, rec in result.items():
        assert set(rec) == {"path", "tag"}
        # (b) canonical artifact name + on-disk existence.
        assert rec["tag"] == f"{location_id}_{direction}.png"
        crop_path = Path(rec["path"])
        assert crop_path.name == rec["tag"]
        assert crop_path.parent == grid_path.parent / "variants"
        assert crop_path.exists() and crop_path.stat().st_size > 0

    # (a) each crop came from the correct quadrant AND was cut on the deterministic
    # separator geometry: its center pixel matches the cell color (proves north=TL,
    # east=TR, west=BL, south=BR), and the label-band sentinel painted into the
    # inset band never leaks into the cut cell (proves the label-band inset was
    # applied — the cut stayed inside the cell, off the separator seam / label chip).
    for direction, rec in result.items():
        with Image.open(Path(rec["path"])) as crop:
            rgb = crop.convert("RGB")
            cx, cy = rgb.size[0] // 2, rgb.size[1] // 2
            center = rgb.getpixel((cx, cy))
            assert center == _QUADRANT_COLOR[direction], (
                f"{direction} crop center {center} != {_QUADRANT_COLOR[direction]}"
            )
            # No separator-colored or label-band sentinel pixel survives anywhere
            # in the cut cell.
            sampled = {
                rgb.getpixel((x, y))
                for x in (0, cx, rgb.size[0] - 1)
                for y in (0, cy, rgb.size[1] - 1)
            }
            assert _LABEL_BAND_COLOR not in sampled, (
                f"{direction} crop leaked the label-band sentinel {sampled}"
            )
            assert _GRID_SEP_COLOR not in sampled, (
                f"{direction} crop leaked the separator band {sampled}"
            )

    # (c) exactly 4 mechanical tag records, one per cardinal split.
    records = read_records(report_dir)
    grid_cuts = [
        r for r in records
        if r.get("contact_point") == CP_LOCATION_GRID_CUT
        and r.get("source") == SRC_MECHANICAL
        and r.get("payload", {}).get("variant", "").startswith(location_id)
    ]
    assert len(grid_cuts) == 4
    tagged_dirs = {r["payload"]["direction"] for r in grid_cuts}
    assert tagged_dirs == {"north", "east", "west", "south"}
    for r in grid_cuts:
        assert r["payload"]["location_id"] == location_id
        assert r["payload"]["variant"] == f"{location_id}_{r['payload']['direction']}.png"


def test_tagger_failsafe_when_observability_unset(tmp_path: Path, monkeypatch) -> None:
    # With the report dir unset, tagging is a no-op but splitting still succeeds
    # and the {path, tag} mapping is still returned (additive + fail-safe).
    monkeypatch.delenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", raising=False)
    grid_path = tmp_path / "locations" / "loc_yard_grid.png"
    _make_sample_grid(grid_path)

    result = extract_directional_location_variants(grid_path, "loc_yard")
    assert set(result) == {"north", "east", "west", "south"}
    for direction, rec in result.items():
        assert rec["tag"] == f"loc_yard_{direction}.png"
        assert Path(rec["path"]).exists()


def test_spatial_tour_tagger_splits_northstar_2x3(tmp_path: Path) -> None:
    # Six-dir panel vocabulary, matching _SPATIAL_TOUR_PANEL_ORDER: the top row
    # is northwest / north / northeast and the bottom southwest / south /
    # southeast. This test carried the pre-rename names (north_wide, birds_eye,
    # establishing_wide, west, east) and so KeyError'd before asserting
    # anything -- which is why the writer's matching drift went unnoticed.
    colors = {
        "northwest": (220, 40, 40),
        "north": (220, 140, 40),
        "northeast": (220, 220, 40),
        "southwest": (40, 220, 40),
        "south": (40, 180, 220),
        "southeast": (80, 40, 220),
    }
    grid_path = tmp_path / "locations" / "loc_tour_grid.png"
    grid_path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (_SPATIAL_TOUR_CANVAS_W, _SPATIAL_TOUR_CANVAS_H), _GRID_SEP_COLOR)
    usable_w = _SPATIAL_TOUR_CANVAS_W - _SPATIAL_TOUR_SEP * 4
    usable_h = _SPATIAL_TOUR_CANVAS_H - _SPATIAL_TOUR_SEP * 3
    cell_w, cell_h = usable_w // 3, usable_h // 2
    for key, (col, row) in _SPATIAL_TOUR_PANEL_ORDER.items():
        left = _SPATIAL_TOUR_SEP + col * (cell_w + _SPATIAL_TOUR_SEP)
        top = _SPATIAL_TOUR_SEP + row * (cell_h + _SPATIAL_TOUR_SEP)
        image.paste(Image.new("RGB", (cell_w, cell_h), colors[key]), (left, top))
    image.save(grid_path)

    result = extract_spatial_tour_location_variants(grid_path, "loc_tour")

    assert set(result) == set(colors)
    for key, record in result.items():
        with Image.open(Path(record["path"])) as crop:
            # Cells are glass-tagged after cutting, so they come back RGBA.
            # Compare in RGB like the cardinal geometry test does.
            rgb = crop.convert("RGB")
            assert rgb.getpixel((rgb.width // 2, rgb.height // 2)) == colors[key], (
                f"{key} centre pixel is not its panel colour -- the 2x3 cut "
                "landed on the wrong cell"
            )


def test_dissection_is_deterministic_on_cell_box_geometry(tmp_path: Path) -> None:
    """STEP 3 — paint a full-resolution 1536x864 grid and assert each cell is cut
    on the canonical ``_cell_box`` geometry: the separator/label band is excluded
    and the cut size matches the geometry minus the label-band inset on each edge.

    This pins the deterministic cut to the constants the WRITER uses, so writer
    and reader can never desync (a regression in either side surfaces here).
    """
    grid_path = tmp_path / "locations" / "loc_grid_geo_grid.png"
    _make_sample_grid(grid_path, width=_GRID_CANVAS_W, height=_GRID_CANVAS_H)

    result = extract_directional_location_variants(grid_path, "loc_grid_geo")
    assert set(result) == {"north", "east", "west", "south"}

    # At full canvas resolution sx=sy=1, so the cut box is exactly
    # (l+band, t+band, r-band, b-band): width/height = cell - 2*band.
    for direction, (col, row) in _DIRECTION_PANEL_ORDER.items():
        l, t, r, b = _cell_box(col, row)
        expected_w = (r - l) - 2 * _GRID_LABEL_BAND_PX
        expected_h = (b - t) - 2 * _GRID_LABEL_BAND_PX
        with Image.open(Path(result[direction]["path"])) as crop:
            assert crop.size == (expected_w, expected_h), (
                f"{direction} cut {crop.size} != cell minus label band "
                f"{(expected_w, expected_h)}"
            )
            rgb = crop.convert("RGB")
            # Every sampled pixel is the cell color: no separator, no label band.
            corners = {
                rgb.getpixel((x, y))
                for x in (0, rgb.size[0] // 2, rgb.size[0] - 1)
                for y in (0, rgb.size[1] // 2, rgb.size[1] - 1)
            }
            assert corners == {_QUADRANT_COLOR[direction]}, (
                f"{direction} cut included non-cell pixels {corners}"
            )


def test_dissection_ratio_scales_to_returned_resolution(tmp_path: Path) -> None:
    """The model may return a DIFFERENT absolute resolution of the same 2x2; the
    cut ratio-scales by the returned image size and still lands inside each cell
    (proves sx/sy scaling, not a hardcoded 1536x864 assumption)."""
    # Half-resolution returned grid (still 16:9, same proportional layout).
    grid_path = tmp_path / "locations" / "loc_half_grid.png"
    _make_sample_grid(grid_path, width=_GRID_CANVAS_W // 2, height=_GRID_CANVAS_H // 2)

    result = extract_directional_location_variants(grid_path, "loc_half")
    assert set(result) == {"north", "east", "west", "south"}
    for direction, rec in result.items():
        with Image.open(Path(rec["path"])) as crop:
            rgb = crop.convert("RGB")
            cx, cy = rgb.size[0] // 2, rgb.size[1] // 2
            assert rgb.getpixel((cx, cy)) == _QUADRANT_COLOR[direction]
