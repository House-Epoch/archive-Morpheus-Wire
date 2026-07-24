"""Location grid dissection publishes six-dir tagged PNGs for frame facing."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from media.image_tagger import is_tagged
from pipeline.handlers.location_grid import (
    SIX_DIR_FROM_SPECTRUM,
    SIX_DIR_KEYS,
    _finalize_location_variant_cuts,
)


def _png(path: Path, color: str = "teal") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (128, 72), color).save(path, "PNG")


def test_finalize_publishes_six_dir_aliases_and_tags(tmp_path: Path) -> None:
    project = tmp_path
    (project / "graph").mkdir(parents=True)
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "locations": [
                    {"location_id": "loc_pier", "name": "Fog Pier"},
                ],
                "sublocations": [],
            }
        ),
        encoding="utf-8",
    )
    variants = project / "locations" / "variants"
    variants.mkdir(parents=True)
    primary = project / "locations" / "primary" / "loc_pier.png"
    _png(primary, "gray")

    out: dict[str, dict[str, str]] = {}
    for spectrum_key in set(SIX_DIR_FROM_SPECTRUM.values()):
        path = variants / f"loc_pier_{spectrum_key}.png"
        _png(path, "navy")
        out[spectrum_key] = {"path": str(path), "tag": path.name}

    finalized = _finalize_location_variant_cuts(
        primary, "loc_pier", out, publish_six_dir=True
    )

    for six_dir in SIX_DIR_KEYS:
        assert six_dir in finalized
        cell = Path(finalized[six_dir]["path"])
        assert cell.is_file()
        assert is_tagged(cell, project)
