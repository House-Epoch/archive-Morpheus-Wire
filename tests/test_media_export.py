from __future__ import annotations

import asyncio
import json
from pathlib import Path

from PIL import Image

from pipeline.media.export import run_native_export
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import load_production_state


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


def test_native_comic_export_builds_zip_pdf_and_production_record(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        scope="comic",
        nodes=[
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {"page_id": "page_0001", "delivery_order": 1},
            },
        ],
    )
    page = project / "comic/pages/page_0001.png"
    page.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (60, 90), "white").save(page)
    sa = open_story_atom_graph(project)
    sa.stamp_page("page_0001", image_artifact_id="comic/pages/page_0001.png")
    sa.save_production()

    report = asyncio.run(run_native_export(project))

    assert report.failed == []
    assert report.completed == ["export:comic"]
    assert len(report.rendered) == 2
    state = load_production_state(project)
    exported = state["artifacts"]["export_comic"]
    assert exported["status"] == "complete"
    assert exported["artifact_id"].endswith("_comic.pdf")
    assert (project / exported["artifact_id"]).is_file()
    assert (project / exported["archive_artifact_id"]).is_file()
    assert "narrative_graph.v5.json" not in {p.name for p in project.rglob("*")}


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
