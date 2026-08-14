"""Morpheus operational loop: inject → dirty cascade → list/run dirty media."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.agent.graph_sdk import GraphSDK
from pipeline.agent.render_v5 import list_dirty, preview_dirty_cascade, run_dirty_media
from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    FrameNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from pipeline.storyatom.translate import write_graph


def _minimal_v5(tmp_path: Path) -> Path:
    graph = NarrativeGraphV5(
        project=ProjectNode(
            project_id="dirty_demo",
            title="dirty demo",
            scope="short_story",
            pipeline_engine="ensemble_v0_2_1",
        ),
        scenes=[SceneNode(scene_id="scene_1", ordinal=1, number=1, title="One")],
        beats=[BeatNode(beat_id="beat_1", scene_id="scene_1", ordinal=1)],
        cast=[
            CastNode(
                cast_id="cast_mei",
                name="Mei",
                role="protagonist",
                description="courtesan",
                phenotype={"hair": "black"},
            )
        ],
        frames=[
            FrameNode(
                frame_id="frame_1",
                beat_id="beat_1",
                scene_id="scene_1",
                image_prompt="Mei stands in the doorway",
                visible_entity_ids=["cast_mei"],
            )
        ],
    )
    graph = stamp_content_hash(graph)
    write_graph(tmp_path, graph)
    # mark as direct v5 project for project_is_direct_v5
    return tmp_path


def test_graph_sdk_edit_auto_marks_dirty_cascade(tmp_path: Path) -> None:
    project = _minimal_v5(tmp_path)
    sdk = GraphSDK(project)
    receipt = sdk.edit(
        "entity",
        "cast_mei",
        {"phenotype": {"hair": "deep auburn"}},
        reason="user_hair_edit",
        actor="morpheus",
    )
    assert receipt.committed is True
    assert receipt.inject_id.startswith("inj_")
    kinds = {row["kind"] for row in receipt.dirty}
    # Cast edit must dirty the entity and downstream frame at minimum
    assert "entity" in kinds
    assert "frame" in kinds
    # Ledger persisted on disk
    ledger = list_dirty(project)
    assert any(r["target_id"] == "cast_mei" and r["kind"] == "entity" for r in ledger)
    assert any(r["target_id"] == "frame_1" and r["kind"] == "frame" for r in ledger)
    # Effective graph shows inject
    resolved = sdk.graph()
    mei = next(c for c in resolved.cast if c.cast_id == "cast_mei")
    assert mei.phenotype.get("hair") == "deep auburn"


def test_preview_dirty_cascade_does_not_write(tmp_path: Path) -> None:
    project = _minimal_v5(tmp_path)
    before = list_dirty(project)
    cascade = preview_dirty_cascade(
        project, kind="cast", target_id="cast_mei", reason="preview"
    )
    after = list_dirty(project)
    assert before == after
    assert any(row["kind"] == "entity" for row in cascade)
    assert any(row["target_id"] == "frame_1" for row in cascade)


def test_run_dirty_media_empty_ledger_is_noop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _minimal_v5(tmp_path)
    # No dirty → no engine spend
    def _boom(*_a, **_k):  # pragma: no cover
        raise AssertionError("run_render_operation must not be called when ledger empty")

    monkeypatch.setattr(
        "pipeline.ensemble.media_runtime.run_render_operation",
        _boom,
    )
    result = run_dirty_media(project)
    assert result["ok"] is True
    assert result["any_work"] is False
    assert result["steps"] == []


def test_run_dirty_media_walks_entity_then_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _minimal_v5(tmp_path)
    sdk = GraphSDK(project)
    sdk.edit("entity", "cast_mei", {"phenotype": {"hair": "red"}}, reason="test")

    calls: list[tuple[str, list[str]]] = []

    class _Report:
        complete = True

        def to_dict(self) -> dict:
            return {"complete": True}

    def _fake_run(pipeline, operation, **kwargs):
        calls.append((operation, list(kwargs.get("only") or [])))
        assert kwargs.get("dirty_only") is True
        return _Report()

    monkeypatch.setattr(
        "pipeline.ensemble.media_runtime.run_render_operation",
        _fake_run,
    )
    # EnsemblePipeline.load_existing is heavy — stub
    class _Pipe:
        def __init__(self, *_a, **_k) -> None:
            pass

        def load_existing(self) -> None:
            return None

    monkeypatch.setattr("pipeline.ensemble.runner.EnsemblePipeline", _Pipe)

    result = run_dirty_media(project)
    assert result["any_work"] is True
    assert result["ok"] is True
    ops = [c[0] for c in calls]
    # entity references before frames
    assert ops.index("references") < ops.index("frames")
    assert "cast_mei" in calls[0][1]
    assert "frame_1" in calls[1][1]
