from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

from pipeline.media.export import run_native_export
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import load_production_state


@pytest.mark.parametrize("scopes", [["film"], ["short_story"], ["trailer"], ["comic", "film"]])
def test_director_export_cannot_fall_back_to_legacy_completion(tmp_path, monkeypatch, scopes):
    from pipeline.production.output import ProductionOutput, ProductionOutputError
    from pipeline.production import runs
    from pipeline.storyatom import adapter
    from persistence import runtime
    from pipeline.media import export

    project = _project(tmp_path, scope=scopes[0], nodes=[])
    (project / "source_files/onboarding_config.json").write_text(
        json.dumps({"projectScopes": scopes}), encoding="utf-8")
    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "owner")
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    monkeypatch.setattr(runtime, "get_persistence_client", lambda: SimpleNamespace(enabled=True))
    async def no_output(self, **kwargs):
        assert kwargs["authoring_revision"] == "sha256:current"
        return None
    monkeypatch.setattr(ProductionOutput, "current", no_output)
    def forbidden_legacy(*args, **kwargs):
        pytest.fail("Missing Director authority reached legacy export completion")
    monkeypatch.setattr(export, "open_story_atom_graph", forbidden_legacy)
    with pytest.raises(ProductionOutputError, match="Current Director output is required"):
        asyncio.run(run_native_export(project, expected_authoring_revision="sha256:current"))
    assert not (project / "production").exists()


def test_comic_only_export_retains_its_separate_package_authority(tmp_path, monkeypatch):
    from pipeline.production.output import ProductionOutput
    from pipeline.production import runs
    from pipeline.storyatom import adapter
    from persistence import runtime
    from pipeline.media import export
    project = _project(tmp_path, scope="comic", nodes=[
        {"cid": "scene_0001", "fields": {"name": "One scene"}},
    ])
    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "owner")
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    monkeypatch.setattr(runtime, "get_persistence_client", lambda: SimpleNamespace(enabled=True))
    async def no_output(self, **kwargs):
        return None
    monkeypatch.setattr(ProductionOutput, "current", no_output)
    calls = []
    async def package_export(sa, report, **kwargs):
        calls.append(kwargs)
        report.completed.append("export:comic")
    monkeypatch.setattr(export, "_export_comic", package_export)
    report = asyncio.run(run_native_export(project))
    assert report.expected == report.completed == ["export:comic"]
    assert len(calls) == 1


@pytest.mark.parametrize("failed_kind", [None, "film"])
def test_director_export_requires_durable_publication_for_each_kind(tmp_path, monkeypatch, failed_kind):
    from pipeline.production.output import ProductionOutput, ProductionOutputError
    from pipeline.production import runs
    from pipeline.storyatom import adapter
    from persistence import runtime
    from pipeline.media import export
    project = _project(tmp_path, scope="film", nodes=[])
    monkeypatch.setattr(runs, "production_director_enabled", lambda: True)
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "owner")
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "sha256:current")
    monkeypatch.setattr(runtime, "get_persistence_client", lambda: SimpleNamespace(enabled=True))
    projection = {"clips": [{"id": "clip-1"}]}
    async def current(self, **kwargs):
        return projection
    publications = []
    async def publish(self, **kwargs):
        assert kwargs["projection"] is projection
        publications.append(kwargs["kind"])
        if kwargs["kind"] == failed_kind:
            raise ProductionOutputError("publication_failed")
        return {"artifact": {"artifact_id": kwargs["kind"]},
                "manifest": {"artifact_id": kwargs["kind"] + "-manifest"}}
    monkeypatch.setattr(ProductionOutput, "current", current)
    monkeypatch.setattr(ProductionOutput, "export", publish)
    def forbidden_legacy(*args, **kwargs):
        pytest.fail("Director output reached legacy export completion")
    monkeypatch.setattr(export, "open_story_atom_graph", forbidden_legacy)
    report = asyncio.run(run_native_export(project))
    assert publications == ["images", "storyboard", "clips", "film"]
    assert len(report.cloud_exports) == (4 if failed_kind is None else 3)
    assert report.completed == ["export:" + kind for kind in publications if kind != failed_kind]
    assert report.failed == ([] if failed_kind is None else [{"id": "export:film", "error": "publication_failed"}])


def _project(tmp_path: Path, *, scope: str, nodes: list[dict]) -> Path:
    project = tmp_path / f"project_{scope}"
    graph_dir = project / "story_atom/sw/graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )
    source = project / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectName": "Native Project", "projectScopes": [scope]}),
        encoding="utf-8",
    )
    return project


def test_native_film_export_fails_by_missing_story_atom_frame_ids(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        scope="film",
        nodes=[
            {"cid": "frame_scene_0001_0001", "fields": {"delivery_order": 1}},
            {
                "cid": "video_frame_scene_0001_0001",
                "fields": {"of": "frame_scene_0001_0001", "prompt": "push in"},
            },
        ],
    )

    report = asyncio.run(run_native_export(project))

    assert report.completed == []
    assert report.failed[0]["id"] == "export:film"
    assert "frame_scene_0001_0001" in report.failed[0]["error"]
    state = load_production_state(project)
    assert state["artifacts"]["export_film"]["status"] == "failed"
