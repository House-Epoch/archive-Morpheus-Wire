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
    assert "describing it is not doing it" in client.prompts[1]


def test_no_retry_when_nothing_was_blocked(tmp_path: Path) -> None:
    """An ordinary failing edit must not be retried — that is the receipt gate's
    job, and retrying a genuine rejection just spends the turn twice."""
    client = _Client([[("update_graph_node", '{"node_type":"cast","node_id":"x","updates":{}}')]])
    _run(_agent(tmp_path, client))

    assert len(client.prompts) == 1


def test_no_retry_when_the_edit_already_committed(tmp_path: Path) -> None:
    """A blocked call alongside a successful write needs no second pass."""
    import json

    from pipeline.ensemble.spec import PIPELINE_ENGINE

    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "p",
                    "pipeline_engine": PIPELINE_ENGINE,
                    "gates": [
                        {"name": n, "status": "approved", "revision": 1}
                        for n in ("outline", "entity", "references", "script", "timeline", "video")
                    ],
                },
                "cast": [],
                "locations": [{"location_id": "loc_rig", "name": "Anvil Nine"}],
                "props": [], "scenes": [], "beats": [], "frames": [],
                "dialogue": [], "dirty": [], "injects": [],
            }
        ),
        encoding="utf-8",
    )

    class _Mixed(_Client):
        def generate_with_action_plan(self, *, prompt, tool_executor, **kwargs):
            self.prompts.append(prompt)
            try:
                tool_executor("plan_commit", "{}")
            except Exception:  # noqa: BLE001
                pass
            tool_executor(
                "update_graph_node",
                json.dumps({"node_type": "location", "node_id": "loc_rig",
                            "updates": {"name": "Deepwater Sixteen"}}),
            )
            return "transcript"

    client = _Mixed([])
    _run(_agent(project, client))

    assert len(client.prompts) == 1, "a committed write means the turn is done"
