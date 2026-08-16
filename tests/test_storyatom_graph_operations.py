from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.media.workflow import WorkflowReport
from pipeline.storyatom import graph_operations
from pipeline.storyatom.packages.execute import execute_packages


class _FakeStoryAtom:
    ready = True

    def extras(self):
        return [{"cid": "xtr_clerk"}]

    def crowds(self):
        return [{"cid": "crd_market"}]

    def props(self):
        return [{"cid": "prop_ledger"}]

    def locations(self):
        return [{"cid": "loc_harbour"}]

    def sublocations(self):
        return [{"cid": "subloc_harbour_office"}]


def _write_handoff(project: Path, package: dict) -> None:
    graph = project / "story_atom" / "sa" / "graph"
    graph.mkdir(parents=True)
    (graph / "generation_packages.json").write_text(
        json.dumps(
            {
                "format": "storyatom.generation_packages.v1",
                "families": ["cast"],
                "package_count": 1,
                "packages": [package],
                "gaps": [],
            }
        ),
        encoding="utf-8",
    )


def test_graph_reference_ids_are_canonical_non_cast_operations(monkeypatch) -> None:
    monkeypatch.setattr(
        graph_operations,
        "open_story_atom_graph",
        lambda _project_dir: _FakeStoryAtom(),
    )

    assert graph_operations.graph_reference_ids("project") == (
        "xtr_clerk",
        "crd_market",
        "prop_ledger",
        "loc_harbour",
        "subloc_harbour_office",
    )


@pytest.mark.asyncio
async def test_cast_package_execution_also_runs_graph_reference_bridge(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project = tmp_path / "project"
    supplied = project / "uploads" / "ren.png"
    supplied.parent.mkdir(parents=True)
    supplied.write_bytes(b"identity")
    _write_handoff(
        project,
        {
            "package_kind": "cast_base",
            "package_id": "pkg_cast_ren",
            "cast_id": "cast_ren",
            "source_mode": "supplied",
            "reference_assets": ["uploads/ren.png"],
            "construction": None,
            "provider_ready": True,
        },
    )

    called: dict[str, object] = {}

    async def bridge(project_dir, *, generate, only=None, force=False):
        called["project_dir"] = Path(project_dir)
        called["force"] = force
        return WorkflowReport(
            kind="reference_generation",
            stage="references",
            planned=["prop_ledger", "loc_harbour"],
            rendered=["props/grids/prop_ledger.png", "locations/loc_harbour.png"],
        )

    monkeypatch.setattr(
        "pipeline.storyatom.packages.execute.execute_graph_reference_operations",
        bridge,
    )

    async def generate(_name: str, _payload: object) -> object:
        raise AssertionError("supplied cast root should not call a provider")

    report = await execute_packages(
        project,
        generate=generate,
        kinds=["cast_base", "cast_variant"],
    )

    assert called["project_dir"] == project
    assert report.rendered == [
        "uploads/ren.png",
        "props/grids/prop_ledger.png",
        "locations/loc_harbour.png",
    ]
    assert any(note.startswith("graph_native_references=") for note in report.notes)


@pytest.mark.asyncio
async def test_graph_bridge_routes_only_canonical_graph_reference_ids(monkeypatch) -> None:
    monkeypatch.setattr(
        graph_operations,
        "open_story_atom_graph",
        lambda _project_dir: _FakeStoryAtom(),
    )
    captured: dict[str, object] = {}

    async def run(project_dir, *, handler, only, force, require_spend, grant=None):
        captured["only"] = tuple(only)
        captured["force"] = force
        captured["require_spend"] = require_spend
        return WorkflowReport(kind="reference_generation", stage="references")

    monkeypatch.setattr(graph_operations, "run_reference_generation", run)

    async def generate(_name: str, _payload: object) -> object:
        return SimpleNamespace()

    await graph_operations.execute_graph_reference_operations(
        "project",
        generate=generate,
        force=True,
    )

    assert captured["only"] == (
        "xtr_clerk",
        "crd_market",
        "prop_ledger",
        "loc_harbour",
        "subloc_harbour_office",
    )
    assert captured["force"] is True
    assert captured["require_spend"] is False
