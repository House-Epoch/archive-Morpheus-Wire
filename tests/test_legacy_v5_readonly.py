"""v5-only projects store a sealed snapshot and do not rewrite it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.legacy_v5 import (
    SOURCE_LEGACY_V5,
    SOURCE_STORY_ATOM,
    LegacyV5ReadOnlyError,
    classify_story_source,
    ensure_legacy_v5_frozen,
    is_legacy_takeover_job,
)
from persistence.graph_snapshots import write_local_graph_files


def _v5(scenes: int) -> dict:
    return {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1"},
        "scenes": [{"scene_id": f"scene_{i:03d}"} for i in range(scenes)],
        "cast": [{"cast_id": "cast_001"}],
    }


def _write_v5(tmp_path: Path, payload: dict) -> None:
    graph = tmp_path / "graph"
    graph.mkdir(parents=True, exist_ok=True)
    (graph / "narrative_graph.v5.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def test_v5_only_project_is_classified_and_sealed(tmp_path: Path) -> None:
    _write_v5(tmp_path, _v5(3))
    assert classify_story_source(tmp_path) == SOURCE_LEGACY_V5
    record = ensure_legacy_v5_frozen(tmp_path)
    assert record is not None
    assert record["writable"] is False
    archive = tmp_path / "graph" / "legacy_v5.snapshot.json"
    assert archive.is_file()
    assert (tmp_path / "graph" / "story_source.json").is_file()


def test_sealed_v5_rejects_a_different_write(tmp_path: Path) -> None:
    payload = _v5(3)
    _write_v5(tmp_path, payload)
    ensure_legacy_v5_frozen(tmp_path)
    with pytest.raises(LegacyV5ReadOnlyError):
        write_local_graph_files(tmp_path, _v5(9))


def test_sealed_v5_allows_restoring_the_same_bytes(tmp_path: Path) -> None:
    payload = _v5(3)
    _write_v5(tmp_path, payload)
    ensure_legacy_v5_frozen(tmp_path)
    written = write_local_graph_files(tmp_path, payload)
    assert written.name == "narrative_graph.v5.json"


def test_story_atom_ready_project_cannot_write_v5(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "chr_1", "type": "cast_"}]}),
        encoding="utf-8",
    )
    _write_v5(tmp_path, _v5(1))
    assert classify_story_source(tmp_path) == SOURCE_STORY_ATOM
    with pytest.raises(LegacyV5ReadOnlyError, match="Story Atom owns"):
        write_local_graph_files(tmp_path, _v5(2))


def test_takeover_jobs_are_unbilled_only_on_legacy_v5(tmp_path: Path) -> None:
    _write_v5(tmp_path, _v5(2))
    assert is_legacy_takeover_job(tmp_path, "atom_outline") is True
    assert is_legacy_takeover_job(tmp_path, "script_generation") is True
    assert is_legacy_takeover_job(tmp_path, "frame_generation") is False
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "chr_1", "type": "cast_"}]}),
        encoding="utf-8",
    )
    assert is_legacy_takeover_job(tmp_path, "atom_outline") is False


def test_ensemble_save_graph_skips_when_story_atom_owns_the_project(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "chr_1", "type": "cast_"}]}),
        encoding="utf-8",
    )
    _write_v5(tmp_path, _v5(1))
    from pipeline.ensemble.runner import EnsemblePipeline

    class _Stub:
        project_dir = tmp_path

        def _graph(self):
            raise AssertionError("SA-ready projects must not persist v5")

    EnsemblePipeline._save_graph(_Stub())
    assert (tmp_path / "graph" / "narrative_graph.v5.json").is_file()
