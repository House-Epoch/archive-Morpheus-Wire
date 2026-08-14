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

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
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


def _runtime(style_slug: str = "new_digital_anime") -> EnsembleMediaRuntime:
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    prefix = resolve_media_style_prefix(None, style_slug)
    runtime._style = lambda: (style_slug, prefix)  # type: ignore[method-assign]
    return runtime


def test_generation_prompts_are_style_then_preset_then_details() -> None:
    style = "live action, high-contrast cinematic film aesthetic."
    preset = "Edit image: change the outfit of the entity to match this description."
    details = "wardrobe: iron-grey sash. condition: unsmiling."
    prompt = compose_generation_prompt(style, preset, details)
    lines = prompt.splitlines()
    assert lines[0] == style
    assert lines[1] == preset
    assert "iron-grey sash" in lines[2]


def test_a_prompt_that_dropped_the_style_gets_it_back() -> None:
    runtime = _runtime()
    payload = _Payload("Subject: Mara — full body, neutral pose.")

    out = runtime._with_media_style_lead(payload)

    assert out.prompt.startswith(ANIME)
    assert "Subject: Mara" in out.prompt


def test_a_prompt_that_already_leads_is_left_exactly_alone() -> None:
    runtime = _runtime()
    original = f"{ANIME} Subject: Mara — full body."
    payload = _Payload(original)

    out = runtime._with_media_style_lead(payload)

    # Same object, not merely equal text: the assemblers that do it right must
    # not be rewritten or double-prefixed.
    assert out is payload
    assert out.prompt == original


def test_applying_twice_does_not_stack_the_envelope() -> None:
    runtime = _runtime()
    once = runtime._with_media_style_lead(_Payload("Subject: Mara."))
    twice = runtime._with_media_style_lead(once)

    assert twice.prompt.count(ANIME) == 1


def test_a_pydantic_style_payload_is_copied_not_mutated() -> None:
    class _Model:
        def __init__(self, prompt: str) -> None:
            self.prompt = prompt

        def model_copy(self, *, update: dict) -> "_Model":
            return _Model(update.get("prompt", self.prompt))

    runtime = _runtime()
    payload = _Model("Subject: Mara.")
    out = runtime._with_media_style_lead(payload)

    assert out is not payload
    assert payload.prompt == "Subject: Mara."
    assert out.prompt.startswith(ANIME)


@pytest.mark.parametrize("prompt", ["", "   ", None])
def test_an_empty_or_missing_prompt_is_left_alone(prompt) -> None:
    runtime = _runtime()
    payload = _Payload(prompt) if prompt is not None else SimpleNamespace()

    out = runtime._with_media_style_lead(payload)

    assert out is payload


def test_every_declared_style_can_lead_a_prompt() -> None:
    # A style whose prefix failed to resolve would silently render house style.
    for slug in MEDIA_STYLE_PREFIX:
        runtime = _runtime(slug)
        out = runtime._with_media_style_lead(_Payload("Subject: Mara."))
        assert out.prompt.startswith(MEDIA_STYLE_PREFIX[slug].strip())


def test_the_match_is_case_insensitive() -> None:
    runtime = _runtime()
    payload = _Payload(f"{ANIME.upper()} Subject: Mara.")

    out = runtime._with_media_style_lead(payload)

    assert out is payload


def test_the_helper_itself_is_the_one_used_by_the_runtime() -> None:
    # Guards against the runtime growing its own divergent copy.
    assert lead_with_media_style_prefix("Subject: Mara.", ANIME).startswith(ANIME)
