"""A comma must not cost the user their edit.

The approval pattern joined an affirmative to its follow-on with `\\s+`, so
"yes do it" approved a pending plan and "yes, do it" did not. An unmatched
approval is not a harmless no-op: the turn falls through to intent
classification with no pending task and the model invents one. Live on Phycho
Cheer, "yes, do it" after a hair-change plan came back proposing video
generation across all 50 frames.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.llm.morpheus_agent import (
    _APPROVAL_RE,
    _DECLINE_RE,
    MorpheusAgent,
)

APPROVALS = [
    "yes",
    "yes do it",
    "yes, do it",  # the phrasing that was silently dropped
    "yes, please do it",
    "yes - do it",
    "yeah, go ahead",
    "yep, proceed",
    "ok",
    "okay",
    "sure",
    "do it",
    "do it please",
    "go ahead",
    "approve",
    "confirmed",
    "sounds good",
    "looks good",
    "lgtm",
    "apply it",
    "yes!",
    "Yes, do it.",
]


@pytest.mark.parametrize("text", APPROVALS)
def test_natural_approvals_are_recognised(text: str) -> None:
    assert _APPROVAL_RE.match(text), f"{text!r} should approve the pending plan"


# An approval carries no new instruction. Anything that does is a
# reinstruction, and must not be replayed as "the user said yes".
NOT_APPROVALS = [
    "yes, but make it red",
    "yes, change her hair to red instead",
    "no",
    "nope",
    "cancel",
    "don't",
    "actually, use a different location",
    "why did you pick that?",
    "do it for scene 3 only",
]


@pytest.mark.parametrize("text", NOT_APPROVALS)
def test_new_instruction_is_not_an_approval(text: str) -> None:
    assert not _APPROVAL_RE.match(text), f"{text!r} must not read as a bare approval"


@pytest.mark.parametrize("text", ["no", "nope", "nah", "cancel", "stop", "never mind"])
def test_declines_still_decline(text: str) -> None:
    """Widening approval must not swallow the decline path."""
    assert _DECLINE_RE.match(text)
    assert not _APPROVAL_RE.match(text)


def test_approval_with_no_pending_plan_does_not_invent_one(tmp_path: Path) -> None:
    """A bare "yes" with nothing on the table must ask, not propose.

    This is the guard for the 50-frame video proposal: previously an approval
    that resolved to no plan fell through to intent classification, which was
    free to produce an entirely new — and costly — task.
    """

    class _Client:
        api_key = "test-key"

        def __init__(self) -> None:
            self.calls = 0

        def generate_with_action_plan(self, **kwargs):  # pragma: no cover - must not run
            self.calls += 1
            raise AssertionError("a bare approval must not reach the model")

        def generate_text(self, **kwargs):  # pragma: no cover - must not run
            self.calls += 1
            raise AssertionError("a bare approval must not reach the model")

    agent = MorpheusAgent(
        api_key="k", project_root=tmp_path, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    client = _Client()
    agent.client = client

    result = agent.run(
        "yes, do it", system_prompt="", mode="suggest", conversation_history=[]
    )

    assert client.calls == 0
    assert result.action == "pending"
    assert "pending plan" in result.text.lower()
