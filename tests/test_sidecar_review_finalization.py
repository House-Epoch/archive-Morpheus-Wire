from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from web.sidecar_review_finalization import (
    ReviewFinalizationDependencies,
    finalize_entity_edits_before_phase5,
    finalize_review_and_resume_phase4,
)


class FakeStore:
    def __init__(self, graph: Any) -> None:
        self.graph = graph

    def load(self) -> Any:
        return self.graph


class FakeReferenceCollector:
    def __init__(self, graph: Any, project_dir: Path, calls: list[dict[str, Any]]) -> None:
        self.graph = graph
        self.project_dir = project_dir
        self.calls = calls

    def sync_cast_bible(self, **kwargs: Any) -> None:
        self.calls.append({"graph": self.graph, "project_dir": self.project_dir, "kwargs": kwargs})


class ExplodingStore:
    """Stands in for the legacy GraphStore on a direct graph-v5 project.

    The real one raises GraphSchemaDriftError here because the legacy file is
    a mirror of the v5 graph; any test that reaches it has lost the guard.
    """

    def load(self) -> Any:
        raise AssertionError("legacy GraphStore must not be loaded on a direct v5 project")


def _deps(
    tmp_path: Path,
    *,
    changes: list[dict[str, Any]] | None = None,
    invalidations: dict[str, Any] | None = None,
    graph: Any | None = None,
    direct_v5: bool = False,
    graph_store_factory: Any | None = None,
) -> tuple[ReviewFinalizationDependencies, dict[str, Any]]:
    graph = graph or SimpleNamespace(project=SimpleNamespace(project_id="project_1"), frames={})
    state: dict[str, Any] = {
        "cleared": [],
        "collector_calls": [],
        "saved": [],
        "scripts": [],
    }

    async def run_project_script(*args: str, label: str, job: dict[str, Any] | None = None) -> None:
        state["scripts"].append({"args": args, "label": label, "job": job})

    deps = ReviewFinalizationDependencies(
        project_dir=tmp_path / "project_1",
        skills_dir=tmp_path / "skills",
        app_dir=tmp_path / "app",
        load_review_entity_changes=lambda _project_dir: list(changes or []),
        load_pipeline_invalidations=lambda _project_dir: dict(invalidations or {}),
        graph_store_factory=graph_store_factory or (lambda _project_dir: FakeStore(graph)),
        reference_image_collector_factory=lambda graph, project_dir: FakeReferenceCollector(
            graph,
            project_dir,
            state["collector_calls"],
        ),
        save_graph_projection=lambda graph, project_dir, *, store: state["saved"].append(
            {"graph": graph, "project_dir": project_dir, "store": store}
        ),
        current_run_id=lambda: "run_1",
        clear_review_entity_changes=lambda project_dir: state["cleared"].append(project_dir),
        run_project_script=run_project_script,
        is_direct_v5_project=lambda _project_dir: direct_v5,
    )
    return deps, state


@pytest.mark.asyncio
async def test_finalize_review_and_resume_phase4_skips_when_nothing_changed(tmp_path: Path) -> None:
    deps, state = _deps(tmp_path)

    await finalize_review_and_resume_phase4(deps=deps)

    assert state["scripts"] == []
    assert state["collector_calls"] == []
    assert state["saved"] == []
    assert state["cleared"] == []


@pytest.mark.asyncio
async def test_finalize_review_and_resume_phase4_rebuilds_context_and_clears_changes(tmp_path: Path) -> None:
    deps, state = _deps(
        tmp_path,
        changes=[{"nodeType": "location", "nodeId": "loc_roof", "imagePath": "locations/primary/loc_roof.png"}],
    )
    job = {"progress": 3}

    await finalize_review_and_resume_phase4(job, deps=deps)

    assert job["progress"] == 36
    assert job["message"] == "Rebuilding prompts and materialized review data..."
    assert len(state["collector_calls"]) == 1
    assert state["collector_calls"][0]["kwargs"]["run_id"] == "run_1"
    assert len(state["saved"]) == 1
    assert [entry["label"] for entry in state["scripts"]] == [
        "review_graph_assemble_prompts",
        "review_graph_validate_dialogue",
        "review_prompt_pair_validator",
        "review_graph_materialize",
    ]
    assert state["cleared"] == [tmp_path / "project_1"]


@pytest.mark.asyncio
async def test_finalize_review_and_resume_phase4_runs_for_prompt_refresh_without_clearing(tmp_path: Path) -> None:
    deps, state = _deps(
        tmp_path,
        invalidations={"phase_4": {"reason": "graph_artifact_updated"}},
    )

    await finalize_review_and_resume_phase4(deps=deps)

    assert [entry["label"] for entry in state["scripts"]] == [
        "review_graph_assemble_prompts",
        "review_graph_validate_dialogue",
        "review_prompt_pair_validator",
        "review_graph_materialize",
    ]
    assert state["cleared"] == []


@pytest.mark.asyncio
async def test_finalize_review_and_resume_phase4_direct_v5_never_loads_legacy_store(tmp_path: Path) -> None:
    """The phase-5 frame prelaunch must not touch the legacy graph on a v5 project.

    Reaching GraphStore.load() here is what killed frame generation live on
    2026-07-27: the legacy file mirrors the v5 graph, so the load raises
    GraphSchemaDriftError and the job dies before the worker ever runs.
    """
    deps, state = _deps(
        tmp_path,
        changes=[{"nodeType": "location", "nodeId": "loc_roof"}],
        direct_v5=True,
        graph_store_factory=lambda _project_dir: ExplodingStore(),
    )
    job = {"progress": 3}

    await finalize_review_and_resume_phase4(job, deps=deps)

    assert state["scripts"] == []
    assert state["collector_calls"] == []
    assert state["saved"] == []
    # The ledger is cleared so it cannot re-trigger this branch on every later
    # prelaunch; these two finalizers are its only readers.
    assert state["cleared"] == [tmp_path / "project_1"]


@pytest.mark.asyncio
async def test_story_atom_review_finalization_never_needs_v5_or_legacy_store(tmp_path: Path) -> None:
    deps, state = _deps(
        tmp_path,
        changes=[{"nodeType": "location", "nodeId": "loc_roof"}],
        direct_v5=False,
        graph_store_factory=lambda _project_dir: ExplodingStore(),
    )
    story_graph = deps.project_dir / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text('{"nodes":[{"cid":"loc_roof","fields":{"name":"Roof"}}]}', encoding="utf-8")

    await finalize_review_and_resume_phase4(deps=deps)

    assert state["scripts"] == []
    assert state["cleared"] == [deps.project_dir]


@pytest.mark.asyncio
async def test_finalize_review_and_resume_phase4_direct_v5_skips_prompt_refresh_reason(tmp_path: Path) -> None:
    """A phase-4 invalidation alone (no review changes) also takes the v5 no-op branch.

    This is the live trigger: patch_direct_graph_node emits the workspace
    projection, which marks phase 4 with `entity_graph_updated`, so the
    prelaunch enters with changes empty and only a refresh reason set.
    """
    deps, state = _deps(
        tmp_path,
        invalidations={"phase_4": {"reason": "entity_graph_updated"}},
        direct_v5=True,
        graph_store_factory=lambda _project_dir: ExplodingStore(),
    )

    await finalize_review_and_resume_phase4(deps=deps)

    assert state["scripts"] == []
    assert state["cleared"] == []


@pytest.mark.asyncio
async def test_finalize_entity_edits_before_phase5_direct_v5_never_loads_legacy_store(tmp_path: Path) -> None:
    """Same defect on the phase-6 video prelaunch, which the preflight guard does not cover."""
    deps, state = _deps(
        tmp_path,
        changes=[{"nodeType": "location", "nodeId": "loc_roof"}],
        direct_v5=True,
        graph_store_factory=lambda _project_dir: ExplodingStore(),
    )

    await finalize_entity_edits_before_phase5(deps=deps)

    assert state["scripts"] == []
    assert state["cleared"] == [tmp_path / "project_1"]


@pytest.mark.asyncio
async def test_finalize_entity_edits_before_phase5_runs_for_impacted_frames(tmp_path: Path) -> None:
    graph = SimpleNamespace(
        project=SimpleNamespace(project_id="project_1"),
        frames={
            "f_001": SimpleNamespace(
                frame_id="f_001",
                cast_ids=[],
                cast_visible=[],
                location_id="loc_roof",
                prop_ids=[],
                prop_visible=[],
            )
        },
    )
    deps, state = _deps(
        tmp_path,
        changes=[{"nodeType": "location", "nodeId": "loc_roof"}],
        graph=graph,
    )
    job = {"progress": 1}

    await finalize_entity_edits_before_phase5(job, deps=deps)

    assert job["progress"] == 20
    assert job["message"] == "Rebuilding video prompts after reviewed entity edits..."
    assert state["saved"] == []
    assert [entry["label"] for entry in state["scripts"]] == [
        "phase5_review_graph_assemble_prompts",
        "phase5_review_graph_materialize",
    ]
    assert state["cleared"] == [tmp_path / "project_1"]


@pytest.mark.asyncio
async def test_finalize_entity_edits_before_phase5_skips_when_no_frames_impacted(tmp_path: Path) -> None:
    graph = SimpleNamespace(project=SimpleNamespace(project_id="project_1"), frames={})
    deps, state = _deps(
        tmp_path,
        changes=[{"nodeType": "location", "nodeId": "loc_roof"}],
        graph=graph,
    )

    await finalize_entity_edits_before_phase5(deps=deps)

    assert state["scripts"] == []
    assert state["cleared"] == []
