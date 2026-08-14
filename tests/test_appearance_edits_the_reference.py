"""An appearance change edits the reference image; it does not redraw it.

"Change her hair" means: edit the reference, then let the edited reference edit
every frame she is in. The execute guidance said the opposite — "regenerate_
reference after appearance-field updates" — which is the one case where a redraw
is wrong.

A redraw builds the identity plate from text and discards the established
likeness, so it is a different person wearing the same description, and every
frame conditioned on it drifts. It also redraws the full-body identity plate,
which on Phycho Cheer both providers rejected with SAFETY_FILTER — so following
that guidance produced no image at all.
"""

from __future__ import annotations

from pathlib import Path

from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusIntent


class _Spy:
    api_key = "spy"

    def __init__(self) -> None:
        self.prompt = ""

    def generate_with_action_plan(self, *, prompt, **kwargs):
        self.prompt = prompt
        return "no actions"

    def generate_text(self, **kwargs):
        return "stitched"


def _execute_prompt(tmp_path: Path) -> str:
    agent = MorpheusAgent(
        api_key="k", project_root=tmp_path, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    spy = _Spy()
    agent.client = spy
    agent._run_execute_tier(
        effective_prompt="change her hair",
        intent=MorpheusIntent(
            intent="execute", reasoning="t", execute_task="hair", task_steps=[]
        ),
        full_system_prompt="sys",
        cache_key="",
        from_approved_plan=True,
    )
    return spy.prompt


def test_the_appearance_path_names_the_image_edit(tmp_path: Path) -> None:
    prompt = _execute_prompt(tmp_path)

    assert "reference_edit_prompt" in prompt
    assert "EDITS the existing reference image" in prompt


def test_a_redraw_is_marked_as_the_exception(tmp_path: Path) -> None:
    prompt = _execute_prompt(tmp_path)

    assert "regenerate_reference=true ONLY when" in prompt


def test_the_old_steer_toward_redrawing_is_gone(tmp_path: Path) -> None:
    """This exact sentence sent the appearance change down the redraw path."""
    prompt = _execute_prompt(tmp_path)

    assert "regenerate_reference after appearance-field updates" not in prompt


def test_the_propagation_is_still_one_call(tmp_path: Path) -> None:
    prompt = _execute_prompt(tmp_path)

    assert "update_entity_reference_and_propagate ONCE" in prompt
    assert "do not hand-chain" in prompt
