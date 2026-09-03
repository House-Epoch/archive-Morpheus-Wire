"""A refused tool is a redirection, not a dead end.

Withholding plan_preview/plan_commit stopped the wrong call but did not produce
the right one. Live on Phycho Cheer: the agent resolved `cast_julie`, hit the
block, and answered "plan_preview and plan_commit weren't offered this turn, so
the blunt platinum bob change remains unapplied" — treating a refusal as the
end of the road.

`on_no_actions` does not cover this: actions WERE returned, they were just all
refused. So the turn retries once, naming the tool to use instead.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusIntent


class _Client:
    api_key = "test-key"

    def __init__(self, scripts):
        self._scripts = list(scripts)
        self.prompts: list[str] = []
        self.stitch_calls = 0

    def generate_with_action_plan(self, *, prompt, tool_executor, **kwargs):
        self.prompts.append(prompt)
        for name, args in (self._scripts.pop(0) if self._scripts else []):
            try:
                tool_executor(name, args)
            except Exception:  # noqa: BLE001 - agent records and re-raises
                pass
        return "transcript"

    def generate_text(self, **kwargs):
        self.stitch_calls += 1
        return "Reported."


def _agent(tmp_path: Path, client) -> MorpheusAgent:
    agent = MorpheusAgent(
        api_key="k", project_root=tmp_path, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    agent.client = client
    return agent


def _run(agent):
    return agent._run_execute_tier(
        effective_prompt="change her hair",
        intent=MorpheusIntent(intent="execute", reasoning="t", execute_task="hair", task_steps=[]),
        full_system_prompt="sys",
        cache_key="",
        from_approved_plan=True,
    )


def test_a_blocked_call_triggers_one_retry(tmp_path: Path) -> None:
    client = _Client([[("plan_commit", "{}")], []])
    _run(_agent(tmp_path, client))

    assert len(client.prompts) == 2, "the turn must try again after a refusal"
    assert "RETRY" in client.prompts[1]
    assert "update_graph_node" in client.prompts[1]


def test_the_retry_names_the_tool_that_was_refused(tmp_path: Path) -> None:
    client = _Client([[("plan_preview", "{}")], []])
    _run(_agent(tmp_path, client))

    assert "plan_preview" in client.prompts[1]


def test_a_research_only_turn_is_retried(tmp_path: Path) -> None:
    """Reading and then narrating the write is not doing the write.

    Live on Phycho Cheer the whole turn was one resolve_reference followed by
    "The update is ready to write into cast_julie's phenotype via
    update_graph_node" — right tool, right node id, never called. Neither guard
    caught it: `on_no_actions` needs zero actions, and nothing was blocked.
    """
    client = _Client([[("resolve_reference", '{"text":"Julie Rivera","kind":"cast"}')], []])
    _run(_agent(tmp_path, client))

    assert len(client.prompts) == 2, "a turn that wrote nothing must try again"
    assert "RETRY" in client.prompts[1]
    assert "No write tool was called, so nothing changed" in client.prompts[1]


def test_no_retry_when_nothing_was_blocked(tmp_path: Path) -> None:
    """An ordinary failing edit must not be retried — that is the receipt gate's
    job, and retrying a genuine rejection just spends the turn twice."""
    client = _Client([[("update_graph_node", '{"node_type":"cast","node_id":"x","updates":{}}')]])
    _run(_agent(tmp_path, client))

    assert len(client.prompts) == 1


