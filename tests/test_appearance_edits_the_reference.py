"""Appearance guidance never claims a graph tool rendered paid media.

Graph edits make media stale by hash. Reference and dependent-frame renders are
separate spend-gated work and the execute prompt must say so explicitly.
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


def test_the_appearance_path_names_the_spend_gated_stage(tmp_path: Path) -> None:
    prompt = _execute_prompt(tmp_path)

    assert "spend-gated references run" in prompt
    assert "separately authorized stage runs" in prompt


def test_graph_tools_are_not_described_as_media_renderers(tmp_path: Path) -> None:
    prompt = _execute_prompt(tmp_path)

    assert "does NOT regenerate them" in prompt
    assert "never claim it refreshed a plate or propagated frames" in prompt


def test_the_old_steer_toward_redrawing_is_gone(tmp_path: Path) -> None:
    """This exact sentence sent the appearance change down the redraw path."""
    prompt = _execute_prompt(tmp_path)

    assert "regenerate_reference after appearance-field updates" not in prompt


def test_the_false_one_call_propagation_claim_is_gone(tmp_path: Path) -> None:
    prompt = _execute_prompt(tmp_path)

    assert "update_entity_reference_and_propagate ONCE" not in prompt
    assert "refreshes the reference image" not in prompt
