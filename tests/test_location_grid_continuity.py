"""Location-grid continuity: rotate-in-place framing, directional anchors,
gpt-image-2 routing, and the env model override.

Covers the continuity fix proven out in scripts/experiments/location_grid_lab.py:
the four cardinal cells are framed as ONE camera rotating in a fixed spot, each
cell is pinned by a per-cardinal directional anchor, and explicit protections keep
the cells describing one coherent place. Also covers pointing the grid at
openai/gpt-image-2 as an alternative generator.
"""

from __future__ import annotations

import pytest

from pipeline.handlers.base import (
    _gpt_image_aspect_ratio,
    _gpt_image_quality,
    adapt_input_for_model,
)
from pipeline.handlers.location_grid import (
    LOCATION_GRID_MODEL_ENV,
    build_grid_prompt,
    directional_anchors_from_views,
    resolve_location_grid_model,
)


# ── rotate-in-place framing + continuity protections ────────────────────────


def test_default_prompt_is_rotate_in_place_with_protections() -> None:
    p = build_grid_prompt("a hilltop monastery", "exterior")
    # rotate-in-place mental model (one camera spinning in place)
    assert "ONE camera standing in a single fixed spot" in p
    assert "Whatever lies to the LEFT in the NORTH view is the WEST view" in p
    # the three named protections
    assert "Shared corners" in p
    assert "One light, one moment" in p
    assert "One footprint" in p
    # the four cardinals are all present and labelled
    for d in ("NORTH", "EAST", "WEST", "SOUTH"):
        assert f"looking {d}:" in p
        assert f"Label '{d}'" in p


# ── directional anchors: explicit override ──────────────────────────────────


def test_explicit_directional_anchors_drive_each_cardinal() -> None:
    anchors = {
        "north": "a tall sandstone watchtower over the gate",
        "east": "a caravan of striped tents and tethered camels",
        "south": "open rolling dunes to the horizon",
        "west": "a stone well ringed by date palms",
    }
    p = build_grid_prompt("a desert trading outpost", "exterior", directional_anchors=anchors)
    assert "looking NORTH: a tall sandstone watchtower over the gate" in p
    assert "looking EAST: a caravan of striped tents and tethered camels" in p
    assert "looking SOUTH: open rolling dunes to the horizon" in p
    assert "looking WEST: a stone well ringed by date palms" in p


def test_anchor_keys_are_case_insensitive_and_skip_blanks() -> None:
    # Upper-case keys + a blank value: the blank cardinal falls back to preset text.
    anchors = {"NORTH": "a great oak", "East": "", "south": "  ", "west": "a creek"}
    p = build_grid_prompt("a clearing", "exterior", directional_anchors=anchors)
    assert "looking NORTH: a great oak" in p
    assert "looking WEST: a creek" in p
    # EAST/SOUTH blanks fall back to the rotate-in-place preset phrasing.
    assert "looking EAST: wide view looking east across the location" in p
    assert "looking SOUTH: wide view looking south across the location" in p


def test_explicit_anchor_overrides_floorplan_panel() -> None:
    fp = {
        "grid_width": 8.0,
        "grid_depth": 6.0,
        "walls": [
            {"side": "north", "desc": "stained-glass window wall", "openings": []},
            {"side": "south", "desc": "stone fireplace", "openings": []},
            {"side": "east", "desc": "bookshelves", "openings": []},
            {"side": "west", "desc": "portrait wall", "openings": []},
        ],
        "objects": [],
    }
    # Explicit north anchor beats the floorplan's north wall text; the unspecified
    # cardinals still come from the floorplan.
    p = build_grid_prompt(
        "the great hall", "interior", floorplan=fp,
        directional_anchors={"north": "a roaring hearth under crossed swords"},
    )
    assert "looking NORTH: a roaring hearth under crossed swords" in p
    assert "stained-glass window wall" not in p  # floorplan north overridden
    assert "bookshelves" in p  # east still from the floorplan


# ── directional_anchors_from_views (the "building power" hook) ───────────────


def test_directional_anchors_from_views_dict() -> None:
    loc = {
        "northfacing": "the raised throne and dais",
        "eastfacing": "tall stained-glass windows",
        "westfacing": "",  # unauthored -> skipped
        "southfacing": "the great arched doors",
    }
    out = directional_anchors_from_views(loc)
    assert out == {
        "north": "the raised throne and dais",
        "east": "tall stained-glass windows",
        "south": "the great arched doors",
    }


def test_directional_anchors_from_views_object_like() -> None:
    class _Loc:
        northfacing = "a cliff edge"
        eastfacing = ""
        southfacing = "a forest treeline"
        westfacing = "the river bend"

    out = directional_anchors_from_views(_Loc())
    assert out == {"north": "a cliff edge", "south": "a forest treeline", "west": "the river bend"}
    assert directional_anchors_from_views(None) == {}


def test_anchors_from_views_round_trip_into_prompt() -> None:
    loc = {"northfacing": "a watchtower", "southfacing": "the dunes"}
    anchors = directional_anchors_from_views(loc)
    p = build_grid_prompt("an outpost", "exterior", directional_anchors=anchors)
    assert "looking NORTH: a watchtower" in p
    assert "looking SOUTH: the dunes" in p


# ── gpt-image-2 routing ─────────────────────────────────────────────────────


def test_gpt_image_aspect_ratio_snaps_to_supported_set() -> None:
    assert _gpt_image_aspect_ratio("16:9") == "3:2"
    assert _gpt_image_aspect_ratio("21:9") == "3:2"
    assert _gpt_image_aspect_ratio("9:16") == "2:3"
    assert _gpt_image_aspect_ratio("1:1") == "1:1"
    assert _gpt_image_aspect_ratio("") == "1:1"


def test_gpt_image_quality_from_resolution() -> None:
    assert _gpt_image_quality("2K") == "high"
    assert _gpt_image_quality("4K") == "high"
    assert _gpt_image_quality("1K") == "medium"
    assert _gpt_image_quality("") == "high"


def test_adapt_input_for_gpt_image_2_translates_nano_payload() -> None:
    nano = {
        "prompt": "grid",
        "aspect_ratio": "16:9",
        "resolution": "2K",
        "output_format": "png",
        "safety_filter_level": "block_only_high",
        "image_input": ["data:image/png;base64,AAAA"],
        "seed": 42,
    }
    out = adapt_input_for_model("openai/gpt-image-2", nano)
    # image_input -> input_images; 16:9 -> 3:2; quality injected.
    assert out["input_images"] == ["data:image/png;base64,AAAA"]
    assert "image_input" not in out
    assert out["aspect_ratio"] == "3:2"
    assert out["quality"] == "high"
    assert out["output_format"] == "png"
    # gpt-image-2 has no seed / resolution / safety_filter_level.
    assert "seed" not in out
    assert "resolution" not in out
    assert "safety_filter_level" not in out


def test_adapt_input_jpg_normalized_to_jpeg_for_gpt_image() -> None:
    out = adapt_input_for_model("openai/gpt-image-2", {"prompt": "x", "output_format": "jpg"})
    assert out["output_format"] == "jpeg"


def test_nano_pro_adaptation_unaffected_by_gpt_branch() -> None:
    nano = {"prompt": "x", "aspect_ratio": "16:9", "resolution": "2K", "image_input": ["u"], "seed": 7}
    out = adapt_input_for_model("google/nano-banana-pro", nano)
    assert out["image_input"] == ["u"]
    assert out["seed"] == 7
    assert out["resolution"] == "2K"
    assert out["safety_filter_level"] == "block_only_high"


# ── env model override ──────────────────────────────────────────────────────


def test_resolve_grid_model_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(LOCATION_GRID_MODEL_ENV, raising=False)
    assert resolve_location_grid_model("google/nano-banana-pro") == "google/nano-banana-pro"
    monkeypatch.setenv(LOCATION_GRID_MODEL_ENV, "openai/gpt-image-2")
    assert resolve_location_grid_model("google/nano-banana-pro") == "openai/gpt-image-2"
    # blank/whitespace override falls back to the default.
    monkeypatch.setenv(LOCATION_GRID_MODEL_ENV, "   ")
    assert resolve_location_grid_model("google/nano-banana-pro") == "google/nano-banana-pro"
