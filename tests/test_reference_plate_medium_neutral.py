"""The identity cascade must not describe a rendering medium of its own.

Two defects, both found while chasing "media style is not applying to cast
reference images". Neither drops the style prefix, which is why neither was
caught by the leading-prefix guard in `test_media_style_leads_every_render`:

1. The three plates of one cascade asked for three different lightings —
   base "soft even lighting" (a softbox), state "flat even lighting" (an
   illustration term), age none at all. Each plate is img2img-conditioned on
   the one above it, so the cascade was arguing with itself about medium on
   every cast, for every non-live style.

2. `resolve_media_style_prefix` returned an unrecognised slug verbatim, so
   `media_style="anime"` produced the one-word prefix "anime" — which LEADS
   the prompt, and therefore satisfies every guard, while carrying almost
   none of the styling force of a real table entry.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.media_style import (
    DEFAULT_MEDIA_STYLE,
    MEDIA_STYLE_PREFIX,
    resolve_media_style_prefix,
)


@pytest.fixture
def cast_prompt():
    """Assemble any plate of the cascade without standing up a pipeline."""
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    style = resolve_media_style_prefix(None, "new_digital_anime")
    runtime._style = lambda: ("new_digital_anime", style)  # type: ignore[method-assign]
    runtime._graph = lambda: SimpleNamespace(  # type: ignore[method-assign]
        world=SimpleNamespace(era="", advancements="", species_records=[])
    )

    cast = SimpleNamespace(
        cast_id="cast_mara",
        name="Mara",
        genotype={"gender": "female"},
        phenotype={"hair": "dark, shoulder-length"},
        species="",
    )
    age = SimpleNamespace(
        label="adult",
        years="28",
        age_id="age_adult",
        source_age_id="age_adult",
        physiological={},
    )
    state = SimpleNamespace(
        state_id="state_day",
        label="day",
        age_id="age_adult",
        wardrobe={"coat": "black silk"},
        appearance_delta="",
        description="",
        trigger="",
    )

    def _prompt(kind: str) -> str:
        return runtime._cast_prompt(cast, state, kind=kind, age=age)

    return _prompt


# --- the cascade agrees with itself about lighting -------------------------

_PLATE_LIGHTING = "even lighting"


@pytest.mark.parametrize("kind", ["base", "age", "state"])
def test_every_plate_in_the_cascade_asks_for_the_same_lighting(kind, cast_prompt):
    assert _PLATE_LIGHTING in cast_prompt(kind)


@pytest.mark.parametrize("kind", ["base", "age", "state"])
def test_no_plate_qualifies_the_lighting_with_a_medium(kind, cast_prompt):
    # "soft" is a softbox; "flat" is cel illustration. The medium is the
    # style prefix's job, and only the style prefix's job.
    prompt = cast_prompt(kind).lower()
    assert "soft even lighting" not in prompt
    assert "flat even lighting" not in prompt


# --- an unknown slug never becomes the style envelope ----------------------


def test_a_known_slug_resolves_to_its_table_entry():
    assert resolve_media_style_prefix(None, "western_comic") == (
        MEDIA_STYLE_PREFIX["western_comic"].strip()
    )


@pytest.mark.parametrize(
    "slug",
    ["anime", "comic", "new-digital-anime", "NewDigitalAnime", "live_clear_v2"],
)
def test_a_slug_shaped_unknown_falls_back_instead_of_becoming_the_prefix(slug):
    resolved = resolve_media_style_prefix(None, slug)

    assert resolved == MEDIA_STYLE_PREFIX[DEFAULT_MEDIA_STYLE].strip()
    assert resolved != slug


def test_prefix_prose_passed_as_the_slug_is_still_honoured():
    # Callers legitimately hold either form; prose must survive untouched.
    prose = "anime modern, a polished 2D digital illustration aesthetic."
    assert resolve_media_style_prefix(None, prose) == prose


def test_the_explicit_onboarding_prefix_still_outranks_everything():
    assert resolve_media_style_prefix("my bespoke house look.", "anime") == (
        "my bespoke house look."
    )


@pytest.mark.parametrize("value", [None, "", "   ", 0, {}])
def test_a_missing_or_non_string_style_degrades_to_the_default(value):
    assert resolve_media_style_prefix(None, value) == (
        MEDIA_STYLE_PREFIX[DEFAULT_MEDIA_STYLE].strip()
    )


def test_every_table_key_is_slug_shaped_and_every_value_is_not():
    # The fallback above discriminates on shape, so the table must keep the
    # two forms distinguishable or a real style could be mistaken for prose.
    for slug, prefix in MEDIA_STYLE_PREFIX.items():
        assert not any(ch.isspace() for ch in slug)
        assert any(ch.isspace() for ch in prefix.strip())
