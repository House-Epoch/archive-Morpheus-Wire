"""Media-style taxonomy: northstar styles present with consistent prefix voice."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from pipeline.graph.prompt_assembler.core import KINETIC_STYLE_HINT, MEDIA_STYLE_PREFIX
from pipeline.handlers.models import LIVE_ACTION_STYLES, is_live_action

REPO_ROOT = Path(__file__).resolve().parents[1]

ORIGINAL_SLUGS = (
    "new_digital_anime",
    "live_retro_grain",
    "chiaroscuro_live",
    "chiaroscuro_3d",
    "chiaroscuro_anime",
    "black_ink_anime",
    "live_soft_light",
    "live_clear",
)
NEW_SLUGS = ("claymation", "2d_animation", "western_comic")


def _media_style_display() -> dict[str, str]:
    spec = importlib.util.spec_from_file_location(
        "create_project_styles_test", REPO_ROOT / "scripts" / "create_project.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.MEDIA_STYLE_DISPLAY


def test_all_original_slugs_survive() -> None:
    assert set(ORIGINAL_SLUGS) <= set(MEDIA_STYLE_PREFIX)


@pytest.mark.parametrize("slug", NEW_SLUGS)
def test_new_slugs_have_prefixes_in_house_voice(slug: str) -> None:
    prefix = MEDIA_STYLE_PREFIX[slug]
    # Same envelope contract as the existing entries: medium tag first,
    # comma-separated aesthetic description, trailing space for verbatim
    # concatenation, and no scene-content lighting/mood directives.
    assert prefix.endswith(" ")
    assert ", " in prefix
    for banned in ("moonlight", "spotlight", "sunset", "crimson"):
        assert banned not in prefix.lower()


@pytest.mark.parametrize("slug", NEW_SLUGS)
def test_new_slugs_have_kinetic_motion_hints(slug: str) -> None:
    assert KINETIC_STYLE_HINT[slug].startswith("Motion physics: ")


def test_display_names_cover_the_full_prefix_taxonomy() -> None:
    display = _media_style_display()
    assert set(display) == set(MEDIA_STYLE_PREFIX)
    assert display["claymation"] == "Claymation"
    assert display["2d_animation"] == "2d Animation"
    assert display["western_comic"] == "Western Comic"


@pytest.mark.parametrize("slug", NEW_SLUGS)
def test_new_slugs_do_not_trigger_live_action_upscaling(slug: str) -> None:
    assert slug not in LIVE_ACTION_STYLES
    assert not is_live_action(slug)
