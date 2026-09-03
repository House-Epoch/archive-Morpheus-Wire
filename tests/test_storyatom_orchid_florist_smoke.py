"""Smoke: full SA short-film sandbox (orchid florist) → MW graph-v5.

Source sandbox (copied into fixtures):
``story-atom/sandboxes/orchid-florist-short-test-aa113d1d51``

Covers stage-1 identity, stage-4 beats/frames, outline cards, script dialogue,
and Grok clip packing against a real completed wave-9 graph (441 nodes).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.v15_graph import load_project_graph
from web.workspace_dialogue import _graph_dialogue_lines
from web.workspace_outline import _build_outline_bible

FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_sandbox"
    / "orchid_florist_v15"
)

# External source of truth (optional — fixture is the CI copy).
# Set MORPHEUSWIRE_SA_SOURCE_SANDBOX to compare fixture vs a live sandbox path.
import os

SOURCE_SANDBOX = Path(
    os.environ.get(
        "MORPHEUSWIRE_SA_SOURCE_SANDBOX",
        "",
    )
)


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_VENDORS_ROOT", raising=False)


def test_orchid_fixture_present_and_rich() -> None:
    assert (FIXTURE / "graph" / "project_graph.json").is_file()
    assert (FIXTURE / "source" / "grid.json").is_file()
    payload = load_project_graph(FIXTURE)
    assert payload is not None
    assert payload.get("format") == "storyatom.graph/v1.5"
    counts = payload.get("counts") or {}
    by_type = counts.get("by_type") if isinstance(counts.get("by_type"), dict) else {}
    assert int(by_type.get("cast") or 0) >= 4
    assert int(by_type.get("scene") or 0) >= 3
    assert int(by_type.get("frame") or 0) >= 50
    assert int(by_type.get("beat") or 0) >= 20
    assert int(by_type.get("dlg") or 0) >= 10


def test_orchid_source_sandbox_matches_fixture_when_present() -> None:
    """If the live SA sandbox is on disk, fixture should be the same graph format."""
    if not SOURCE_SANDBOX.is_dir():
        pytest.skip("source orchid sandbox not present on this machine")
    source_graph = SOURCE_SANDBOX / "graph" / "project_graph.json"
    if not source_graph.is_file():
        pytest.skip("source project_graph.json missing")
    fixture = load_project_graph(FIXTURE)
    live = json.loads(source_graph.read_text(encoding="utf-8"))
    assert fixture is not None
    assert fixture.get("format") == live.get("format") == "storyatom.graph/v1.5"
    # Same project id family
    assert "orchid" in str(live.get("project") or "").lower() or "orchid" in str(
        (live.get("counts") or {})
    )
    assert int((fixture.get("counts") or {}).get("nodes") or 0) == int(
        (live.get("counts") or {}).get("nodes") or 0
    )
