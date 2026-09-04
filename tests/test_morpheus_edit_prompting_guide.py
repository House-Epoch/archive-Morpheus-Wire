"""Morpheus carries an edit-prompting guide for the image-edit lane.

Edit prompts were left to the model's taste: "fix the face", keyword lists,
negatives. The image lane (Nano Banana via Replicate) wants the opposite: a
verb and a target by position, the concrete difference from the original,
an explicit list of what stays, the references named by role, and positive
wording. The guide lives next to m_core.md and rides the system prompt.
"""
from __future__ import annotations

from pipeline.llm.morpheus_agent import (
    MORPHEUS_CORE_PROMPT_PATH,
    MORPHEUS_EDIT_PROMPTING_PATH,
    MorpheusAgent,
)


def test_the_edit_prompting_guide_exists_and_covers_the_shape() -> None:
    text = MORPHEUS_EDIT_PROMPTING_PATH.read_text(encoding="utf-8")
    for needle in (
        "THE SHAPE OF AN EDIT PROMPT",
        "The difference",
        "What stays",
        "References by role",
        "Positive framing only",
        "Image 1 is the frame to edit",
        "keep everything else",
        "DO NOT",
    ):
        assert needle.lower() in text.lower(), needle
    # It teaches the model's own vocabulary, not a keyword soup.
    assert "depth of field (f/1.8)" in text
    assert "google/nano-banana-pro" in text


def test_the_guide_rides_the_system_prompt_after_the_core_contract() -> None:
    agent = MorpheusAgent.__new__(MorpheusAgent)
    composed = MorpheusAgent._compose_system_prompt(agent, "tooling prompt")
    core = MORPHEUS_CORE_PROMPT_PATH.read_text(encoding="utf-8").strip()
    guide = MORPHEUS_EDIT_PROMPTING_PATH.read_text(encoding="utf-8").strip()
    assert core in composed
    assert guide in composed
    assert composed.index(core) < composed.index(guide)
