"""Authored state prose must not out-vote an edited identity field.

State `description` / `cause` are narrative — "her loose waves catching the
pool light", "runs to the flower shop". They embed physical facts and
locations. The R-REF-CAST preset is a studio plate: wardrobe + surface only.
Situation stays off the prompt so it cannot draw a second hairstyle or a set.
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


def test_the_prose_does_not_stage_a_scene(state_prompt) -> None:
    prompt = state_prompt(STALE_PROSE)

    assert "State description (situational):" not in prompt
    assert "pool light" not in prompt
    assert "cheer uniform" in prompt


def test_identity_is_declared_on_the_subject_line(state_prompt) -> None:
    prompt = state_prompt(STALE_PROSE)

    assert "blunt platinum bob" in prompt
    assert "not a location" in prompt.lower()


def test_the_edited_hair_is_what_the_plate_asks_for(state_prompt) -> None:
    """The whole point: the edit reaches the prompt that draws the pixels."""
    prompt = state_prompt(STALE_PROSE)

    assert "blunt platinum bob" in prompt


def test_no_subordination_clause_without_prose(state_prompt) -> None:
    """A state with no description needs no warning about it."""
    prompt = state_prompt("")

    assert "the references win" not in prompt
    assert "State description" not in prompt
