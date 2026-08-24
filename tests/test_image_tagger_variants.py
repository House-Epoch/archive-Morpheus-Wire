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


def _write_graph(project_dir: Path, payload: dict) -> None:
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.json").write_text(json.dumps(payload), encoding="utf-8")


def test_variant_and_sublocation_dirs_are_watched() -> None:
    assert TAGGED_DIRS.get("cast/variants") == "cast_variant"
    assert TAGGED_DIRS.get("props/variants") == "prop_variant"
    # Location stills stay unlabeled; wrap cells already carry bearing keys.
    assert "locations/primary" not in TAGGED_DIRS
    assert "locations/variants" not in TAGGED_DIRS


def test_cast_prop_variants_and_sublocations_get_tagged(tmp_path: Path) -> None:
    _write_graph(
        tmp_path,
        {
            "cast": {
                "cast_001_jules": {
                    "name": "Jules",
                    "age_variants": {
                        "default": {"states": {"wet": {"state_tag": "wet"}}},
                        "teenage": {"states": {"wounded": {"state_tag": "wounded"}}},
                    },
                }
            },
            "props": {
                "prop_001": {
                    "name": "Briefcase",
                    "state_variants": {"open": {"state_tag": "open", "name": "Lid Open"}},
                }
            },
            "sublocations": {
                "loc_001_kitchen": {"name": "Tenement Kitchen"},
            },
        },
    )

    cast_default = tmp_path / "cast" / "variants" / "cast_001_jules_wet.png"
    cast_aged = tmp_path / "cast" / "variants" / "cast_001_jules_teenage_wounded.png"
    prop_variant = tmp_path / "props" / "variants" / "prop_001_open.png"
    subloc = tmp_path / "locations" / "primary" / "loc_001_kitchen.png"
    for p in (cast_default, cast_aged, prop_variant, subloc):
        _png(p)

    count, tagged = tag_all_project_images(tmp_path)

    assert count == 3
    for p in (cast_default, cast_aged, prop_variant):
        assert str(p) in tagged
        assert is_tagged(p, tmp_path)
    assert str(subloc) not in tagged
    assert not is_tagged(subloc, tmp_path)

    assert resolve_label(cast_default, "cast_variant", tmp_path) == "Jules — Wet"
    assert resolve_label(cast_aged, "cast_variant", tmp_path) == "Jules — Teenage Wounded"
    assert resolve_label(prop_variant, "prop_variant", tmp_path) == "Briefcase — Lid Open"
    assert resolve_label(subloc, "location", tmp_path) == "Tenement Kitchen"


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


def test_graph_v5_cast_name_and_state_name_labels(tmp_path: Path) -> None:
    """Graph-v5 identity overlays use cast.name and state.name (not machine ids)."""
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "cast": [
                    {
                        "cast_id": "cast_mara",
                        "name": "Mara Voss",
                        "states": [
                            {
                                "state_id": "state_base",
                                "name": "Field Uniform",
                                "label": "Field Uniform",
                                "reference_artifact_ids": ["cast/composites/cast_mara_ref.png"],
                            },
                            {
                                "state_id": "state_wounded",
                                "name": "Wounded Scout",
                                "label": "Wounded Scout",
                                "reference_artifact_ids": [
                                    "cast/variants/cast_mara_state_wounded.png"
                                ],
                            },
                        ],
                    }
                ],
                "ages": [],
                "props": [
                    {
                        "prop_id": "prop_lantern",
                        "name": "Storm Lantern",
                        "states": [
                            {
                                "state_id": "base",
                                "reference_artifact_ids": ["props/generated/prop_lantern.png"],
                            }
                        ],
                    }
                ],
                "locations": [
                    {
                        "location_id": "loc_observatory",
                        "name": "High Observatory",
                        "spatial": {
                            "grid_artifact_ids": ["locations/primary/loc_observatory.png"]
                        },
                        "camera_views": [],
                    }
                ],
                "sublocations": [],
            }
        ),
        encoding="utf-8",
    )

    composite = tmp_path / "cast" / "composites" / "cast_mara_ref.png"
    variant = tmp_path / "cast" / "variants" / "cast_mara_state_wounded.png"
    prop = tmp_path / "props" / "generated" / "prop_lantern.png"
    location = tmp_path / "locations" / "primary" / "loc_observatory.png"
    for path in (composite, variant, prop, location):
        _png(path)

    count, tagged = tag_all_project_images(tmp_path)
    assert count == 3
    assert str(composite) in tagged
    assert str(variant) in tagged
    assert str(prop) in tagged
    assert str(location) not in tagged

    assert resolve_label(composite, "cast", tmp_path) == "Mara Voss"
    assert resolve_label(variant, "cast_variant", tmp_path) == "Mara Voss — Wounded Scout"
    assert resolve_label(prop, "prop", tmp_path) == "Storm Lantern"
    assert resolve_label(location, "location", tmp_path) == "High Observatory"
