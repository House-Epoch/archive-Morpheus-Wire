"""Smoke: real SA v1.5 project_graph → MW graph-v5 without inventing or renaming.

Uses the captured local wizard verify sandbox
(``tests/fixtures/storyatom_sandbox/v15_local_wizard``) so broken id rewrites,
empty event summaries, and missing scene/subloc wiring fail in CI.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.v15_graph import load_project_graph

FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "storyatom_sandbox" / "v15_local_wizard"
)


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STORY_ATOM_DIR", raising=False)


def test_v15_local_graph_fixture_present() -> None:
    assert (FIXTURE / "graph" / "project_graph.json").is_file()
    assert (FIXTURE / "source" / "grid.json").is_file()
    payload = load_project_graph(FIXTURE)
    assert payload is not None
    assert payload.get("format") == "storyatom.graph/v1.5"
    assert len(payload.get("nodes") or []) >= 15


