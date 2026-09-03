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


