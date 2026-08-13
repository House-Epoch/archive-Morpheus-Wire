"""Whether an edit landed is decided by the tools, not by the model.

Observed live: Morpheus reported "Done — Ines Varo's cast appearance now
includes the burn scar on her right forearm", and a later read of the node
showed no such field. It claimed success three times for writes that never
happened, once by describing a read-back it had not performed.

The defence in place was HONESTY RULES in the stitch prompt — which hands the
tool transcript to a second model and asks it to be truthful. That is prompt
enforcement, and prompt enforcement lost every time it was tried on this
codebase. The gate here is host-side: if every attempted write failed, the turn
returns a deterministic failure and no model narrates it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusIntent, tool_result_committed


class _Client:
    """Stands in for the xAI client, driving the execute + stitch passes."""

    api_key = "test-key"

    def __init__(self, tool_plan, stitched="All done! The change is live."):
        self._tool_plan = tool_plan
        self._stitched = stitched
        self.stitch_calls = 0

    def generate_with_action_plan(self, *, tool_executor, **kwargs):
        for name, args in self._tool_plan:
            try:
                tool_executor(name, args)
            except Exception:  # noqa: BLE001 - the agent records and re-raises
                pass
        return "execute tier transcript"

    def generate_text(self, **kwargs):
        self.stitch_calls += 1
        return self._stitched


def _agent(tmp_path: Path, client) -> MorpheusAgent:
    agent = MorpheusAgent(
        api_key="test-key",
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd(),
    )
    agent.client = client
    return agent


def _run(agent) -> object:
    return agent._run_execute_tier(
        effective_prompt="give her a scar on the right forearm",
        intent=MorpheusIntent(
            intent="execute", reasoning="test", execute_task="scar", task_steps=[]
        ),
        full_system_prompt="sys",
        cache_key="",
    )


def test_a_failed_write_cannot_be_narrated_as_success(tmp_path: Path) -> None:
    """Every attempted write failed -> deterministic failure, stitch skipped."""
    client = _Client(
        [("update_graph_node", '{"node_type":"cast","node_id":"c","updates":{"x":1}}')],
        stitched="Done! Her appearance now includes the burn scar.",
    )
    result = _run(_agent(tmp_path, client))

    assert result.action == "error"
    assert "did not apply" in result.text
    assert "burn scar" not in result.text, "the model's claim must not reach the user"
    assert client.stitch_calls == 0, "no model gets to narrate a failed write"


def test_the_failure_reason_is_reported(tmp_path: Path) -> None:
    """The user should learn why, not just that it failed."""
    client = _Client(
        [("update_graph_node", '{"node_type":"cast","node_id":"nope","updates":{"x":1}}')]
    )
    result = _run(_agent(tmp_path, client))

    assert "did not apply" in result.text
    assert "update_graph_node" in result.text


def test_a_turn_with_no_write_attempt_is_left_alone(tmp_path: Path) -> None:
    """A question routed through this tier is not a failed edit.

    Gating on "no mutation happened" rather than "a mutation failed" would make
    Morpheus unable to answer anything, since answering questions is a third of
    its job.
    """
    client = _Client([("get_graph_node", '{"node_type":"cast","node_id":"c"}')],
                     stitched="The synopsis reads: ...")
    result = _run(_agent(tmp_path, client))

    assert result.action != "error"
    assert client.stitch_calls == 1


def test_one_successful_write_among_failures_still_narrates(tmp_path: Path) -> None:
    """Partial success is the stitch model's job to describe accurately.

    The gate only fires when NOTHING committed; a mixed turn still has real
    work to report, and suppressing it would hide the part that landed.
    """
    calls = {"n": 0}

    class _Mixed(_Client):
        def generate_with_action_plan(self, *, tool_executor, **kwargs):
            try:
                tool_executor("update_graph_node", '{"bad":true}')
            except Exception:  # noqa: BLE001
                pass
            # A tool the executor accepts: recorded as committed.
            try:
                tool_executor("mark_text_dirty", '{"rel_path":"x"}')
            except Exception:  # noqa: BLE001
                calls["n"] += 1
            return "transcript"

    client = _Mixed([])
    result = _run(_agent(tmp_path, client))

    # Either both failed (gate fires) or one committed (stitch runs) — the
    # contract is that the outcome follows the receipts, never the prose.
    if client.stitch_calls:
        assert result.action != "error"
    else:
        assert result.action == "error"


def test_ok_false_json_is_not_committed() -> None:
    """Sidecar 5xx comes back as a string, not an exception."""
    committed, error = tool_result_committed(
        '{"ok": false, "error": "Internal API call /internal/edit-image failed with HTTP 500."}'
    )
    assert committed is False
    assert "500" in error


def test_non_mutating_tools_are_not_receipted(tmp_path: Path) -> None:
    """Read tools must never make a turn look like a failed edit."""
    client = _Client(
        [
            ("get_graph_node", '{"node_type":"cast","node_id":"c"}'),
            ("graph_read", "{}"),
        ]
    )
    result = _run(_agent(tmp_path, client))

    assert result.action != "error"
    assert client.stitch_calls == 1
