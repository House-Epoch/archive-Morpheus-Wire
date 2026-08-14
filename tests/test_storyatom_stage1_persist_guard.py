"""Stage-1 hollow-graph and package-export guards."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.graph.v5.models import (
    CastNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from pipeline.storyatom.adapter import StoryAtomError


def test_stage1_is_hollow_detection() -> None:
    empty = NarrativeGraphV5(
        project=ProjectNode(project_id="p", title="t", scope="short_story")
    )
    assert EnsemblePipeline._storyatom_stage1_is_hollow(empty) is True

    full = empty.model_copy(
        update={
            "cast": [CastNode(cast_id="cast_a", name="A")],
            "scenes": [SceneNode(scene_id="scene_1", ordinal=1, number=1, title="One")],
            "story": empty.story.model_copy(update={"synopsis": "A story happens."}),
        }
    )
    assert EnsemblePipeline._storyatom_stage1_is_hollow(full) is False


def test_ensure_project_graph_ok_when_present(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj_a"
    (sandbox / "graph").mkdir(parents=True)
    pg = sandbox / "graph" / "project_graph.json"
    pg.write_text('{"format":"storyatom.graph/v1.5","nodes":[]}', encoding="utf-8")
    pipe = EnsemblePipeline.__new__(EnsemblePipeline)
    # Must not raise
    EnsemblePipeline._ensure_storyatom_project_graph(pipe, sandbox, "proj_a")


def test_ensure_project_graph_packages_when_missing(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj_a"
    sandbox.mkdir(parents=True)
    (sandbox / "store.db").write_bytes(b"sqlite-placeholder")

    class _Engine:
        def package(self, *, sandbox_root, project_id):
            out = Path(sandbox_root) / project_id / "graph"
            out.mkdir(parents=True, exist_ok=True)
            (out / "project_graph.json").write_text(
                '{"format":"storyatom.graph/v1.5","nodes":[{"cid":"x"}]}',
                encoding="utf-8",
            )
            return SimpleNamespace(ok=True, stderr_tail="", stdout_tail="")

    pipe = EnsemblePipeline.__new__(EnsemblePipeline)
    pipe.storyatom_engine = _Engine()
    EnsemblePipeline._ensure_storyatom_project_graph(pipe, sandbox, "proj_a")
    assert (sandbox / "graph" / "project_graph.json").is_file()


def test_ensure_project_graph_raises_without_store_or_graph(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj_a"
    sandbox.mkdir(parents=True)
    pipe = EnsemblePipeline.__new__(EnsemblePipeline)
    with pytest.raises(StoryAtomError, match="missing store.db"):
        EnsemblePipeline._ensure_storyatom_project_graph(pipe, sandbox, "proj_a")


def test_assert_stage1_persisted_repairs_hollow_disk(tmp_path: Path) -> None:
    """If disk is hollow but memory is full, re-save once."""
    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
    hollow = stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(project_id="p", title="t", scope="short_story")
        )
    )
    path = project / "graph" / "narrative_graph.v5.json"
    path.write_text(hollow.model_dump_json(indent=2), encoding="utf-8")

    full = hollow.model_copy(
        update={
            "cast": [CastNode(cast_id="cast_a", name="A")],
            "story": hollow.story.model_copy(update={"synopsis": "Premise text."}),
        }
    )
    full = stamp_content_hash(full)

    pipe = EnsemblePipeline.__new__(EnsemblePipeline)
    pipe.project_dir = project
    pipe.graph_path = path
    pipe.graph = full

    def _save(*, phase=None):
        path.write_text(full.model_dump_json(indent=2), encoding="utf-8")

    pipe._save_graph = _save  # type: ignore[method-assign]
    EnsemblePipeline._assert_stage1_graph_persisted(pipe, full)
    on_disk = NarrativeGraphV5.model_validate_json(path.read_text(encoding="utf-8"))
    assert len(on_disk.cast) == 1
