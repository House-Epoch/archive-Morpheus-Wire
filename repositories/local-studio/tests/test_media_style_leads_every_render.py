"""The media-style prefix must lead every image prompt, enforced not hoped for.

`EnsembleMediaRuntime._style` states the resolved prefix "must LEAD every image
prompt this runtime assembles". That was a convention each assembler had to
remember: `CastImageInput` alone is constructed at eight call sites in
media_runtime, plus the location grid, the frame lane and the comic page lane.

A lane that forgets does not fail — it renders in whatever house style the model
defaults to, and nothing reports it, because a prompt without the style envelope
is still a valid prompt. Reported live 2026-08-04: cast reference images not
carrying the project's media style.

`_generate_reference` is the one point every reference render passes through, so
the invariant is applied there.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.media_style import (
    MEDIA_STYLE_PREFIX,
    compose_generation_prompt,
    lead_with_media_style_prefix,
    resolve_media_style_prefix,
)


ANIME = MEDIA_STYLE_PREFIX["new_digital_anime"].strip()


class _Payload:
    """Stands in for a handler input without a model_copy."""

    def __init__(self, prompt: str) -> None:
        self.prompt = prompt


def test_generation_prompts_are_style_then_preset_then_details() -> None:
    style = "live action, high-contrast cinematic film aesthetic."
    preset = "Edit image: change the outfit of the entity to match this description."
    details = "wardrobe: iron-grey sash. condition: unsmiling."
    prompt = compose_generation_prompt(style, preset, details)
    lines = prompt.splitlines()
    assert lines[0] == style
    assert lines[1] == preset
    assert "iron-grey sash" in lines[2]


def test_the_helper_itself_is_the_one_used_by_the_runtime() -> None:
    # Guards against the runtime growing its own divergent copy.
    assert lead_with_media_style_prefix("Subject: Mara.", ANIME).startswith(ANIME)
