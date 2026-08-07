"""Authored state prose must not out-vote an edited identity field.

The state plate appended `State description: {description}` verbatim. That
description is narrative — "her loose waves catching the pool light" — and it
embeds physical facts as sentences. When an agent edit changes hair, structured
fields follow it and the prose cannot: substituting a phrase inside multi-fact
narrative is brittle and wrong, and re-authoring it through Story Atom is worse
because the vendor never receives the inject and can regenerate the same text.

So the prompt asserted two hairstyles and let the renderer pick. The prose stays
— it carries situation the structured fields do not — but it is demoted.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.media_style import resolve_media_style_prefix

STALE_PROSE = "Julie at the party, her loose waves catching the pool light."


@pytest.fixture
def state_prompt():
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime._style = lambda: (  # type: ignore[method-assign]
        "new_digital_anime",
        resolve_media_style_prefix(None, "new_digital_anime"),
    )
    runtime._graph = lambda: SimpleNamespace(  # type: ignore[method-assign]
        world=SimpleNamespace(era="", advancements="", species_records=[])
    )

    cast = SimpleNamespace(
        cast_id="cast_julie",
        name="Julie Rivera",
        genotype={"gender": "female"},
        phenotype={"hair": "blunt platinum bob, chin-length"},
        species="",
    )
    age = SimpleNamespace(
        label="grad", years="22", age_id="age_julie_grad",
        source_age_id="age_julie_grad",
        physiological={"hair": "blunt platinum bob, chin-length"},
    )

    def _build(description: str) -> str:
        state = SimpleNamespace(
            state_id="state_julie_grad_party", label="party",
            age_id="age_julie_grad", wardrobe={"top": "cheer uniform"},
            appearance_delta="", description=description, trigger="",
        )
        return runtime._cast_prompt(cast, state, kind="state", age=age)

    return _build


def test_the_prose_is_marked_situational(state_prompt) -> None:
    prompt = state_prompt(STALE_PROSE)

    assert "State description (situational):" in prompt
    # It must still be present — it carries scene context nothing else does.
    assert "pool light" in prompt


def test_identity_is_declared_to_win_on_physical_traits(state_prompt) -> None:
    prompt = state_prompt(STALE_PROSE)

    assert "the references win" in prompt
    assert "hair" in prompt.split("the references win")[0].rsplit("conflicts", 1)[-1]


def test_the_edited_hair_is_what_the_plate_asks_for(state_prompt) -> None:
    """The whole point: the edit reaches the prompt that draws the pixels."""
    prompt = state_prompt(STALE_PROSE)

    assert "blunt platinum bob" in prompt


def test_no_subordination_clause_without_prose(state_prompt) -> None:
    """A state with no description needs no warning about it."""
    prompt = state_prompt("")

    assert "the references win" not in prompt
    assert "State description" not in prompt
