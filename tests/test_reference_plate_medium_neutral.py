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

from pipeline.media_style import (
    DEFAULT_MEDIA_STYLE,
    MEDIA_STYLE_PREFIX,
    resolve_media_style_prefix,
)


# --- the cascade agrees with itself about lighting -------------------------

_PLATE_LIGHTING = "even lighting"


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
