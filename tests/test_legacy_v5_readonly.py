"""v5-only projects store a sealed snapshot and do not rewrite it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.legacy_v5 import (
    SOURCE_EMPTY,
    SOURCE_LEGACY_V5,
    SOURCE_STORY_ATOM,
    LegacyV5ReadOnlyError,
    classify_story_source,
    ensure_legacy_v5_frozen,
    is_legacy_takeover_job,
    story_atom_owns_project,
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


def test_configured_storyatom_owns_the_project_before_sandbox_exists(tmp_path: Path) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "storyatom", "projectScope": "film"}),
        encoding="utf-8",
    )
    assert classify_story_source(tmp_path) == SOURCE_EMPTY
    assert story_atom_owns_project(tmp_path) is True
    with pytest.raises(LegacyV5ReadOnlyError, match="Story Atom owns"):
        write_local_graph_files(tmp_path, _v5(1))
    assert not (tmp_path / "graph" / "narrative_graph.v5.json").exists()


def test_environment_ensemble_override_wins_before_sandbox_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "storyatom", "projectScope": "film"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ENGINE", "ensemble")
    assert story_atom_owns_project(tmp_path) is False
    written = write_local_graph_files(tmp_path, _v5(1))
    assert written.is_file()


def test_legacy_v5_without_sandbox_is_not_owned_by_story_atom(tmp_path: Path) -> None:
    _write_v5(tmp_path, _v5(3))
    assert classify_story_source(tmp_path) == SOURCE_LEGACY_V5
    assert story_atom_owns_project(tmp_path) is False


def test_explicit_ensemble_keeps_ownership_despite_hollow_sandbox(tmp_path: Path) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "ensemble", "projectScope": "film"}),
        encoding="utf-8",
    )
    sandbox = tmp_path / "story_atom" / "probe" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(json.dumps({"nodes": []}), encoding="utf-8")
    _write_v5(tmp_path, _v5(1))
    assert story_atom_owns_project(tmp_path) is False
    written = write_local_graph_files(tmp_path, _v5(2))
    assert written.is_file()


def test_hollow_story_atom_sandbox_owns_the_project(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(json.dumps({"nodes": []}), encoding="utf-8")
    _write_v5(tmp_path, _v5(1))
    assert story_atom_owns_project(tmp_path) is True
    with pytest.raises(LegacyV5ReadOnlyError, match="Story Atom owns"):
        write_local_graph_files(tmp_path, _v5(2))
    record = ensure_legacy_v5_frozen(tmp_path)
    assert record is not None
    assert record["source"] == SOURCE_STORY_ATOM


def test_ensemble_engine_is_not_sealed_as_legacy_v5(tmp_path: Path) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "ensemble", "projectScope": "film"}),
        encoding="utf-8",
    )
    _write_v5(tmp_path, _v5(2))
    assert ensure_legacy_v5_frozen(tmp_path) is None
    written = write_local_graph_files(tmp_path, _v5(3))
    assert written.is_file()


def test_write_graph_v5_refuses_story_atom_owned_projects(tmp_path: Path) -> None:
    from pipeline.graph.v5.models import NarrativeGraphV5, ProjectNode
    from web.workspace_graph_v5 import _write_graph_v5

    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": "storyatom", "projectScope": "film"}),
        encoding="utf-8",
    )
    graph = NarrativeGraphV5(project=ProjectNode(project_id="p", title="t", scope="film"))
    with pytest.raises(LegacyV5ReadOnlyError, match="Story Atom owns"):
        _write_graph_v5(tmp_path, graph)
    assert not (tmp_path / "graph" / "narrative_graph.v5.json").exists()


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

        def _mark_phase_complete(self, phase=None):
            return None

        def _story_engine(self):
            return "storyatom"

    EnsemblePipeline._save_graph(_Stub())
    assert (tmp_path / "graph" / "narrative_graph.v5.json").is_file()


def test_a_sealed_story_atom_record_is_not_rewritten_on_every_open(tmp_path: Path) -> None:
    """Live 2026-09-02: every graph open rewrote story_source.json with a new timestamp."""
    from pipeline.storyatom.legacy_v5 import load_story_source_record, story_source_path

    sandbox = tmp_path / "story_atom" / "sw_test"
    (sandbox / "graph").mkdir(parents=True)
    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "scene_0001", "type": "scene", "fields": {}}]}), encoding="utf-8"
    )
    first = ensure_legacy_v5_frozen(tmp_path)
    assert first is not None and first["source"] == SOURCE_STORY_ATOM and first["writable"] is False
    path = story_source_path(tmp_path)
    stamp = path.stat().st_mtime_ns
    text = path.read_text(encoding="utf-8")

    second = ensure_legacy_v5_frozen(tmp_path)

    assert second == load_story_source_record(tmp_path)
    assert path.stat().st_mtime_ns == stamp
    assert path.read_text(encoding="utf-8") == text
