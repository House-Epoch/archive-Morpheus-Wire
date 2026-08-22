"""Story Atom authority must not fall through to graph-v5 / GraphStore."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.storyatom.agent_edit import (
    is_story_atom_project,
    uses_story_atom_authority,
)
from web.sidecar_pipeline_gates import next_pipeline_target
from web.sidecar_video_preflight import video_generation_preflight_error


def _write_onboarding(project_dir: Path, *, story_engine: str = "storyatom") -> None:
    source = project_dir / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"storyEngine": story_engine, "projectScopes": ["film"]}),
        encoding="utf-8",
    )


def _write_sa_sandbox(
    project_dir: Path,
    *,
    nodes: list[dict[str, Any]] | None = None,
) -> None:
    graph_dir = project_dir / "story_atom" / "sa_probe" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "storyatom.graph/v1.5",
        "nodes": nodes
        if nodes is not None
        else [{"cid": "cast_nova", "fields": {"name": "Nova"}}],
    }
    (graph_dir / "project_graph.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )


def test_uses_story_atom_authority_for_default_engine(tmp_path: Path) -> None:
    _write_onboarding(tmp_path)
    assert uses_story_atom_authority(tmp_path) is True
    assert is_story_atom_project(tmp_path) is False


def test_uses_story_atom_authority_for_sandbox_without_ready_nodes(
    tmp_path: Path,
) -> None:
    _write_onboarding(tmp_path, story_engine="ensemble")
    graph_dir = tmp_path / "story_atom" / "sa_empty" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": []}),
        encoding="utf-8",
    )
    assert is_story_atom_project(tmp_path) is False
    assert uses_story_atom_authority(tmp_path) is True


def test_ensemble_without_sandbox_keeps_v5_authority(tmp_path: Path) -> None:
    _write_onboarding(tmp_path, story_engine="ensemble")
    assert uses_story_atom_authority(tmp_path) is False


def test_next_pipeline_target_never_opens_v5_for_storyatom_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_onboarding(tmp_path)
    _write_sa_sandbox(tmp_path)

    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("graph-v5 ladder must not run for Story Atom authority")

    monkeypatch.setattr("web.sidecar_pipeline_gates.load_graph_v5", _boom)
    monkeypatch.setattr(
        "pipeline.storyatom.progression.next_pipeline_job",
        lambda *_a, **_k: ("reference_build", 4),
    )

    target = next_pipeline_target(
        tmp_path,
        {"phases": {}},
        {},
        phase_complete=lambda _manifest, _phase: False,
    )
    assert target == ("reference_build", 4)


def test_next_pipeline_target_fail_closed_when_progression_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_onboarding(tmp_path)
    _write_sa_sandbox(tmp_path)

    def _raise(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("progression exploded")

    monkeypatch.setattr(
        "pipeline.storyatom.progression.next_pipeline_job",
        _raise,
    )
    monkeypatch.setattr(
        "web.sidecar_pipeline_gates.load_graph_v5",
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("v5 fallthrough forbidden")
        ),
    )

    assert (
        next_pipeline_target(
            tmp_path,
            {"phases": {}},
            {},
            phase_complete=lambda _manifest, _phase: False,
        )
        is None
    )


def test_video_preflight_skips_legacy_graphstore_for_sandbox_only(
    tmp_path: Path,
) -> None:
    _write_onboarding(tmp_path)
    graph_dir = tmp_path / "story_atom" / "sa_video" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "generation_packages.json").write_text("{}", encoding="utf-8")

    class _BoomStore:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            raise AssertionError("legacy GraphStore must not open")

    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=_BoomStore,
    )
    assert error is None
