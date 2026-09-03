"""The media-style prefix must lead every image-generation prompt.

Regression tests for the bug where several image lanes dropped the prefix
entirely or injected the raw media_style slug (e.g. the literal text
``live_clear``) instead of the prefix prose.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path
from types import SimpleNamespace

from pipeline.handlers.location_grid import (
    build_grid_prompt,
    build_spatial_bypass_grid_prompt,
    build_spatial_tour_grid_prompt,
    build_spectrum_grid_prompt,
)
from pipeline.handlers.cast_image import _media_style_led_prompt
from pipeline.handlers.models import CastImageInput
from pipeline.media_style import (
    MEDIA_STYLE_PREFIX,
    lead_with_media_style_prefix,
    resolve_media_style_prefix,
)
from pipeline.storyatom.frame_prompt import assemble_storyatom_shot_prompt

ROOT = Path(__file__).resolve().parents[1]
ANIME = MEDIA_STYLE_PREFIX["new_digital_anime"].strip()
LIVE_CLEAR = MEDIA_STYLE_PREFIX["live_clear"].strip()
CUSTOM = "hand-painted watercolor storybook aesthetic."


# ── resolver ─────────────────────────────────────────────────────────


def test_onboarding_prefix_wins_over_slug() -> None:
    assert resolve_media_style_prefix(CUSTOM, "new_digital_anime") == CUSTOM


def test_slug_resolves_through_table() -> None:
    assert resolve_media_style_prefix("", "new_digital_anime") == ANIME
    assert resolve_media_style_prefix(None, None) == LIVE_CLEAR


def test_prefix_prose_passes_through_unchanged() -> None:
    # Callers holding resolved prefix text (not a slug) get it back verbatim.
    assert resolve_media_style_prefix(None, ANIME) == ANIME


# ── location grid builders ───────────────────────────────────────────


def test_spatial_bypass_grid_prompt_leads_with_prefix() -> None:
    prompt = build_spatial_bypass_grid_prompt(
        base_prompt="a dockside warehouse", media_style="new_digital_anime"
    )
    assert prompt.startswith(ANIME)
    assert "live_clear" not in prompt
    assert "the approved project style" not in prompt


def test_spatial_tour_grid_prompt_leads_with_prefix() -> None:
    prompt = build_spatial_tour_grid_prompt(
        base_prompt="a dockside warehouse", media_style=ANIME
    )
    assert prompt.startswith(ANIME)


def test_default_grid_mode_routes_to_2x3_tour_with_prefix() -> None:
    # interior/exterior template types force the product 2x3 six-view tour.
    prompt = build_grid_prompt(
        "a dockside warehouse",
        template_type="interior",
        media_style="new_digital_anime",
    )
    assert prompt.startswith(ANIME)
    assert "2x3" in prompt


def test_cardinal_grid_prompt_leads_with_prefix() -> None:
    prompt = build_grid_prompt(
        "a dockside warehouse",
        template_type="interior",
        media_style="new_digital_anime",
        grid_mode="cardinal_2x2",
    )
    assert prompt.startswith(ANIME)


def test_spectrum_grid_prompt_leads_with_prefix_in_all_densities() -> None:
    for density in ("full", "slim"):
        prompt = build_spectrum_grid_prompt(
            "a dockside warehouse",
            media_style="new_digital_anime",
            prompt_density=density,
        )
        assert prompt.startswith(ANIME), density


def test_grid_builders_fall_back_to_live_clear_when_style_missing() -> None:
    prompt = build_spatial_bypass_grid_prompt(base_prompt="a warehouse")
    assert prompt.startswith(LIVE_CLEAR)


def test_grid_builders_do_not_duplicate_style_led_base_prompt() -> None:
    # assemble_location_prompt leads its flat prompt with the same prefix the
    # grid wrapper leads with — the envelope must appear exactly once.
    styled_base = f"{ANIME} Cinematic wide establishing shot. Dock."
    for builder in (
        lambda: build_spatial_tour_grid_prompt(base_prompt=styled_base, media_style=ANIME),
        lambda: build_spatial_bypass_grid_prompt(base_prompt=styled_base, media_style=ANIME),
        lambda: build_grid_prompt(styled_base, template_type="interior", media_style=ANIME, grid_mode="cardinal_2x2"),
        lambda: build_spectrum_grid_prompt(styled_base, media_style=ANIME, prompt_density="full"),
    ):
        prompt = builder()
        assert prompt.startswith(ANIME)
        assert prompt.lower().count(ANIME.lower()) == 1, prompt[:300]


# ── graph prompt assembler ───────────────────────────────────────────


# ── ensemble media runtime ───────────────────────────────────────────


def _stub_cast() -> SimpleNamespace:
    return SimpleNamespace(
        cast_id="cast_ada", name="Ada", genotype={}, phenotype={}, species="", states=[]
    )


# ── story atom frame prompt ──────────────────────────────────────────


def test_storyatom_shot_prompt_carries_prefix_after_hidden_instruction() -> None:
    frame = SimpleNamespace(image_prompt="Ada boards the tram.")
    prompt = assemble_storyatom_shot_prompt(frame, media_style_prefix=ANIME)
    lines = prompt.splitlines()
    # Product shape: media style, then preset, then details.
    assert lines[0] == ANIME
    assert lines[1].startswith("[")


# ── shared R templates ───────────────────────────────────────────────


# ── graph_generate_assets state-variant edit prompts ─────────────────


# ── uploaded references ──────────────────────────────────────────────
#
# An operator drop is the one case where the prompt is an EDIT of a supplied
# image rather than a fresh render, and it is the case the prefix wiring kept
# getting wrong: the edit preamble was written ahead of the style, so the
# prefix did not lead at all and the runtime backstop prepended a second copy.
# The cases below cover BOTH failure directions — a missing envelope and a
# doubled one — for cast and prop alike.


def _storm_state() -> SimpleNamespace:
    return SimpleNamespace(
        wardrobe={"top": "rain coat"},
        label="storm",
        state_id="state_storm",
        age_id="age_adult",
        appearance_delta="soaked through, mud to the hem",
        description="fleeing the flooded quarter",
        trigger="after the levee breaks",
    )


# ── handler-level backstop ───────────────────────────────────────────
#
# The lead used to be enforced only in EnsembleMediaRuntime, which covers its
# own call sites and nothing else. The sidecar and agent lanes build their own
# CastImageInput and went to the provider with no envelope at all.


def _cast_input(**kwargs) -> CastImageInput:
    payload = dict(
        cast_id="cast_ada",
        prompt="Ada stands in the rain.",
        media_style="",
        output_dir=Path("."),
    )
    payload.update(kwargs)
    return CastImageInput(**payload)


def test_handler_leads_a_prompt_that_reached_it_without_the_style() -> None:
    assert _media_style_led_prompt(
        _cast_input(media_style="new_digital_anime")
    ).startswith(ANIME)


def test_handler_leaves_an_already_led_prompt_exactly_alone() -> None:
    led = f"{ANIME} Ada stands in the rain."
    assert _media_style_led_prompt(
        _cast_input(media_style="new_digital_anime", prompt=led)
    ) == led


def test_handler_prefers_the_resolved_prefix_over_the_slug_table() -> None:
    # The runtime stamps the prefix it led with. Resolving from the slug
    # instead would read the onboarding prefix as missing and stack a second,
    # different envelope on the same prompt.
    prompt = f"{CUSTOM} Ada stands in the rain."
    assert _media_style_led_prompt(
        _cast_input(
            media_style="new_digital_anime", media_style_prefix=CUSTOM, prompt=prompt
        )
    ) == prompt


def test_handler_leaves_a_style_less_payload_alone() -> None:
    # Leading with the live_clear fallback would stamp "live action, modern
    # digital photography" onto an anime project — worse than no envelope.
    assert _media_style_led_prompt(_cast_input()) == "Ada stands in the rain."


# ── graph assembler: uploaded identity ───────────────────────────────
#
# assemble_cast_identity_prompt had no upload awareness at all, so agent-side
# regeneration rebuilt the cast from genotype/phenotype prose and posted
# `reference_images: []` — the operator's drop was silently discarded and the
# render came back as a different person.


def _assembler_cast_graph(**cast_fields):
    fields = dict(
        cast_id="cast_ada",
        name="Ada",
        display_name="Ada",
        identity=SimpleNamespace(
            **{
                field: ""
                for field in (
                    "age_descriptor", "gender", "ethnicity", "head", "eyes", "hair",
                    "face", "skin", "build", "stature", "upperbody", "lowerbody",
                    "physical_description", "species",
                )
            }
        ),
        species="human",
        age="",
        age_variants={},
        composite_path="",
        composite_status="",
    )
    fields.update(cast_fields)
    cast = SimpleNamespace(**fields)
    return SimpleNamespace(
        cast={"cast_ada": cast},
        project=SimpleNamespace(
            media_style="new_digital_anime",
            media_style_prefix="",
            creative_freedom="balanced",
        ),
        world=SimpleNamespace(era="", advancements="", species_records=[]),
        cast_prompt_nodes={},
    )


