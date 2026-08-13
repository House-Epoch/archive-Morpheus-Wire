"""An authored shot caption must not out-vote the cast reference image.

Frames do not get a character's look from text — `_frame_reference_images`
attaches the canonical cast plates and the renderer conditions on those. But the
authored `image_prompt` is sent verbatim as "Shot: ...", and Story Atom writes
narrative that mentions appearance in passing: on Phycho Cheer,
frame_beat_scene_003_01 says "her loose waves catching the pool light".

So after an identity edit that frame receives a correct reference image and a
caption contradicting it. One frame in fifty, failing silently, and it looks
exactly like the edit not working.
"""

from __future__ import annotations

from types import SimpleNamespace

from pipeline.storyatom.frame_prompt import assemble_storyatom_shot_prompt

STALE_SHOT = (
    "A slow push-in on Julie Rivera on the rooftop deck, her loose waves "
    "catching the pool light."
)


def _frame(image_prompt: str) -> SimpleNamespace:
    return SimpleNamespace(
        frame_id="frame_1",
        image_prompt=image_prompt,
        source_event_id="",
        source_frame_id="",
        beat_id="beat_1",
        scene_id="scene_1",
        authored_camera=None,
        cast_blocking=[],
        prop_blocking=[],
        visible_entity_ids=["cast_julie"],
        atmosphere="",
        time_of_day_note="",
        annotations=[],
    )


def test_the_references_are_declared_to_win_on_appearance() -> None:
    prompt = assemble_storyatom_shot_prompt(_frame(STALE_SHOT))

    assert "reference images are the only identity" in prompt
    assert "do not describe" in prompt


def test_the_authored_shot_is_still_sent() -> None:
    """The caption carries action and framing nothing else does."""
    prompt = assemble_storyatom_shot_prompt(_frame(STALE_SHOT))

    assert "push-in" in prompt
    assert "pool light" in prompt


def test_a_frame_with_no_shot_text_gets_no_clause() -> None:
    """Nothing to subordinate means nothing to say about it."""
    prompt = assemble_storyatom_shot_prompt(_frame(""))

    assert "reference images are the only identity" not in prompt


def test_the_clause_follows_the_shot_it_qualifies() -> None:
    prompt = assemble_storyatom_shot_prompt(_frame(STALE_SHOT))

    assert prompt.index("pool light") < prompt.index("reference images are the only identity")
