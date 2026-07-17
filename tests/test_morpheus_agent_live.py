"""Live, end-to-end exercise of the Morpheus chat agent against the real xAI
(grok) API.

Unlike ``test_morpheus_agent_tools.py`` (which drives the tool executor
directly, with no model in the loop), this test instantiates a real
``MorpheusAgent`` bound to a seeded project sandbox and asks it a natural-
language question. It confirms the agent can reach the new
``find_frames_with_cast`` presence-resolution tool conversationally and report
the frames a character appears in.

It is **opt-in** so it never runs in the normal suite or in CI without a live
key. Enable it with::

    RUN_LIVE_MORPHEUS_TESTS=1 XAI_API_KEY=... \
    pytest tests/test_morpheus_agent_live.py -v

The seeded smoke graph places ``cast_nova`` in frames ``f_001`` and ``f_002``,
so a correct presence answer must surface those frames (or "two" of them).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pipeline.graph.store import GraphStore
from pipeline.llm.morpheus_agent import MorpheusAgent
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph

_RUN_LIVE = os.getenv("RUN_LIVE_MORPHEUS_TESTS") == "1"
_HAVE_KEY = bool(os.getenv("XAI_API_KEY"))

pytestmark = [
    pytest.mark.live,
    pytest.mark.network,
    pytest.mark.skipif(
        not (_RUN_LIVE and _HAVE_KEY),
        reason="set RUN_LIVE_MORPHEUS_TESTS=1 and XAI_API_KEY to run the live Morpheus agent test",
    ),
]


def _seed_graph(project_dir: Path) -> None:
    graph = build_live_smoke_graph(project_dir)
    GraphStore(project_dir).save(graph)


def test_live_agent_resolves_cast_presence(tmp_path: Path, monkeypatch) -> None:
    # Keep the live run from scheduling remote graph snapshot syncs.
    import persistence.runtime as persistence_runtime
    import web.workspace_graph as workspace_graph

    monkeypatch.setattr(persistence_runtime, "schedule_graph_snapshot_sync", lambda *a, **k: None)
    monkeypatch.setattr(workspace_graph, "schedule_graph_persistence", lambda *a, **k: None)
    monkeypatch.setattr(workspace_graph, "sync_graph_snapshot_to_local", lambda *a, **k: None)

    _seed_graph(tmp_path)

    agent = MorpheusAgent(
        api_key=os.environ["XAI_API_KEY"],
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    result = agent.run(
        "Which frames does Nova (cast_nova) appear in? List the exact frame ids.",
        system_prompt="Mode: read-only inspection. Answer using the project graph tools.",
        mode="suggest",
        cache_key=f"{tmp_path.name}-live-presence",
        max_tool_turns=8,
        conversation_history=[],
    )

    print("\nLIVE MORPHEUS RESPONSE:\n", result.text)
    assert result.intent != "error", result.text
    assert result.text.strip()
    lowered = result.text.lower()
    # A correct presence answer surfaces Nova's two frames.
    assert ("f_001" in lowered and "f_002" in lowered) or "two" in lowered, result.text


def test_live_agent_locates_action_for_unfocused_question(tmp_path: Path, monkeypatch) -> None:
    import persistence.runtime as persistence_runtime
    import web.workspace_graph as workspace_graph

    monkeypatch.setattr(persistence_runtime, "schedule_graph_snapshot_sync", lambda *a, **k: None)
    monkeypatch.setattr(workspace_graph, "schedule_graph_persistence", lambda *a, **k: None)
    monkeypatch.setattr(workspace_graph, "sync_graph_snapshot_to_local", lambda *a, **k: None)

    _seed_graph(tmp_path)

    agent = MorpheusAgent(
        api_key=os.environ["XAI_API_KEY"],
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    # Nothing focused: the agent must locate the action via search_frames. The
    # pager warning is referenced across f_001/f_002, with f_002 the direct hit.
    result = agent.run(
        "Which frames involve the pager warning?",
        system_prompt="Mode: read-only inspection. Answer using the project graph tools.",
        mode="suggest",
        cache_key=f"{tmp_path.name}-live-search",
        max_tool_turns=8,
        conversation_history=[],
    )

    print("\nLIVE MORPHEUS RESPONSE (search):\n", result.text)
    assert result.intent != "error", result.text
    assert "f_002" in result.text.lower(), result.text
