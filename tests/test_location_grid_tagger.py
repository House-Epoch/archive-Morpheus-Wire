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
    extract_directional_location_variants,
)

# Distinct solid color per cardinal so we can prove each crop comes from the
# correct quadrant of the grid (north=TL, east=TR, west=BL, south=BR).
_QUADRANT_COLOR: dict[str, tuple[int, int, int]] = {
    "north": (200, 30, 30),    # top-left
    "east": (30, 200, 30),     # top-right
    "west": (30, 30, 200),     # bottom-left
    "south": (200, 200, 30),   # bottom-right
}


def _make_sample_grid(grid_path: Path, width: int = 1024, height: int = 576) -> None:
    """Write a 2x2 sample grid PNG with a distinct solid color per quadrant."""
    grid_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), (0, 0, 0))
    half_w, half_h = width // 2, height // 2
    for direction, (col, row) in _DIRECTION_PANEL_ORDER.items():
        left, top = col * half_w, row * half_h
        quad = Image.new("RGB", (half_w, half_h), _QUADRANT_COLOR[direction])
        img.paste(quad, (left, top))
    img.save(grid_path)


def test_tagger_splits_labels_and_tags(tmp_path: Path, monkeypatch) -> None:
    # Gate observability ON so we can read back the mechanical tag records.
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    # Canonical layout: grid lives at locations/<id>_grid.png, variants go to
    # the sibling locations/variants/ dir (grid_path.parent.parent / "variants").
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
        assert crop_path.parent == grid_path.parent.parent / "variants"
        assert crop_path.exists() and crop_path.stat().st_size > 0

    # (a) each crop came from the correct quadrant: its center pixel matches the
    # quadrant color we painted (proves north=TL, east=TR, west=BL, south=BR and
    # that the inward crop stayed inside the quadrant, not on a banner edge).
    for direction, rec in result.items():
        with Image.open(Path(rec["path"])) as crop:
            cx, cy = crop.size[0] // 2, crop.size[1] // 2
            center = crop.convert("RGB").getpixel((cx, cy))
            assert center == _QUADRANT_COLOR[direction], (
                f"{direction} crop center {center} != {_QUADRANT_COLOR[direction]}"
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
