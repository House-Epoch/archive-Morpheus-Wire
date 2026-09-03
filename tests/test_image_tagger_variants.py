"""Reference state variants and sublocations must be tagged like base refs."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from media.image_tagger import (
    TAGGED_DIRS,
    is_tagged,
    resolve_label,
    tag_all_project_images,
)


def _png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (256, 256), (40, 40, 40)).save(path, "PNG")


def test_variant_and_sublocation_dirs_are_watched() -> None:
    assert TAGGED_DIRS.get("cast/variants") == "cast_variant"
    assert TAGGED_DIRS.get("props/variants") == "prop_variant"
    # Location stills stay unlabeled; wrap cells already carry bearing keys.
    assert "locations/primary" not in TAGGED_DIRS
    assert "locations/variants" not in TAGGED_DIRS


def test_variant_label_fallback_without_graph(tmp_path: Path) -> None:
    # No narrative graph on disk — labels must still resolve from base profiles.
    (tmp_path / "cast").mkdir(parents=True, exist_ok=True)
    (tmp_path / "cast" / "cast_001_jules.json").write_text(
        json.dumps({"name": "Jules"}), encoding="utf-8"
    )
    (tmp_path / "props").mkdir(parents=True, exist_ok=True)
    (tmp_path / "props" / "prop_001.json").write_text(
        json.dumps({"name": "Briefcase"}), encoding="utf-8"
    )

    cast_variant = tmp_path / "cast" / "variants" / "cast_001_jules_wet.png"
    prop_variant = tmp_path / "props" / "variants" / "prop_001_open.png"

    assert resolve_label(cast_variant, "cast_variant", tmp_path) == "Jules — Wet"
    assert resolve_label(prop_variant, "prop_variant", tmp_path) == "Briefcase — Open"


