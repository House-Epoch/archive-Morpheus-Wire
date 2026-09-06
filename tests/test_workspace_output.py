"""Tranche 5 Output tab read model: deliverables per active scope."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.storyatom.production_state import empty_state, save_production_state
from web.routes.output import OutputRouteDependencies, create_output_router
from web.workspace_output import build_workspace_output, comic_export_rels


def _write_onboarding(project_dir: Path, config: dict[str, Any]) -> None:
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(config), encoding="utf-8"
    )


def _touch(project_dir: Path, rel: str, payload: bytes = b"x") -> None:
    target = project_dir / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)


def _snapshot(*, clips: int = 0, images: int = 0, final_export: str | None = None) -> dict[str, Any]:
    return {
        "timelineFrames": [
            {"id": f"t_{index}", "videoUrl": f"/api/x/{index}.mp4"} for index in range(clips)
        ],
        "storyboardFrames": [
            {"id": f"s_{index}", "imageUrl": f"/api/x/{index}.png"} for index in range(images)
        ],
        "reports": {"finalExport": final_export},
    }


def _items(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in payload["outputs"]}


# The `reference` form -- script, wiki, bible media -- is listed for every
# project regardless of scope, so the scope-deliverable assertions below read
# past it rather than re-listing it in each one.
def _scope_items(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in payload["outputs"] if item["form"] != "reference"}


def _scope_forms(payload: dict[str, Any]) -> set[str]:
    return {item["form"] for item in payload["outputs"] if item["form"] != "reference"}


def test_output_read_model_legacy_manifest_falls_back_to_snapshot(tmp_path: Path) -> None:
    # No graph checkpoint at all — a legacy manifest project. Final film and
    # zips stay unavailable until clips exist; a stored export path is ignored.
    # Comic never appears without the scope.
    project_dir = tmp_path / "legacy_project"
    project_dir.mkdir()

    payload = build_workspace_output(
        "legacy_project",
        project_dir,
        _snapshot(final_export="/api/projects/legacy_project/file/video/export/x_final.mp4"),
    )

    assert payload["scopes"] == ["film"]
    items = _items(payload)
    assert set(_scope_items(payload)) == {"film-final", "clips-zip", "images-zip", "storyboard-pdf"}
    # A stored export is not a download. Final film unlocks when clips exist.
    assert items["film-final"]["available"] is False
    assert items["film-final"]["url"] is None
    assert items["clips-zip"]["available"] is False
    assert items["clips-zip"]["url"] is None
    assert items["images-zip"]["available"] is False
    assert items["storyboard-pdf"]["available"] is False


def test_story_atom_output_counts_pages_and_entities_without_graph_v5(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_sa_comic"
    _write_onboarding(project_dir, {"projectScope": "comic", "projectScopes": ["comic"]})
    graph_dir = project_dir / "story_atom/sw/graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "page_0001", "fields": {"number": 1}},
                    {
                        "cid": "panel_page_0001_0001",
                        "fields": {"page_id": "page_0001", "delivery_order": 1},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    state = empty_state()
    state["artifacts"] = {
        "page_0001": {
            "kind": "comic_page",
            "status": "complete",
            "image_artifact_id": "comic/pages/page_0001.png",
        },
        "cast_wren": {
            "kind": "cast_asset",
            "status": "complete",
            "image_artifact_id": "cast/composites/cast_wren_ref.png",
        },
        "export_comic": {
            "kind": "export",
            "scope": "comic",
            "status": "complete",
            "artifact_id": "comic/export/native_comic.pdf",
            "archive_artifact_id": "comic/export/native_comic_pages.zip",
        },
    }
    save_production_state(project_dir, state)
    snapshot = {
        **_snapshot(),
        "comicPages": [
            {
                "id": "page_0001",
                "imageUrl": "/api/projects/proj_sa_comic/file/comic/pages/page_0001.png",
            }
        ],
    }

    items = _items(build_workspace_output("proj_sa_comic", project_dir, snapshot))

    assert items["comic-pages-zip"]["count"] == 1
    assert items["comic-pages-zip"]["available"] is True
    assert items["comic-pages-zip"]["url"].endswith(
        "comic/export/native_comic_pages.zip"
    )
    assert items["comic-pdf"]["available"] is True
    assert items["comic-pdf"]["url"].endswith("comic/export/native_comic.pdf")
    assert items["entities-zip"]["count"] == 1
    assert items["entities-zip"]["available"] is True


def test_story_atom_output_route_does_not_build_legacy_workspace_snapshot(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_sa_comic"
    _write_onboarding(project_dir, {"projectScope": "comic", "projectScopes": ["comic"]})
    graph_dir = project_dir / "story_atom/sw/graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "page_0001", "fields": {"number": 1}},
                    {"cid": "panel_page_0001_0001", "fields": {"page_id": "page_0001"}},
                ],
            }
        ),
        encoding="utf-8",
    )
    state = empty_state()
    state["artifacts"] = {
        "page_0001": {
            "kind": "comic_page",
            "status": "complete",
            "image_artifact_id": "comic/pages/page_0001.png",
        }
    }
    save_production_state(project_dir, state)

    async def legacy_snapshot(_project_id: str) -> dict[str, Any]:
        raise AssertionError("native Output must not build the legacy workspace projection")

    app = FastAPI()
    app.include_router(
        create_output_router(
            OutputRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                workspace_snapshot=legacy_snapshot,
            )
        )
    )

    response = TestClient(app).get("/api/projects/proj_sa_comic/output")
    assert response.status_code == 200
    assert _items(response.json())["comic-pages-zip"]["count"] == 1


def test_story_atom_output_ignores_noncanonical_duplicate_media_rows(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_sa_film"
    _write_onboarding(project_dir, {"projectScope": "film", "projectScopes": ["film"]})
    graph_dir = project_dir / "story_atom/sw/graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "frame_scene_0001_0001", "fields": {"delivery_order": 1}},
                    {"cid": "frame_scene_0001_0002", "fields": {"delivery_order": 2}},
                ],
            }
        ),
        encoding="utf-8",
    )
    state = empty_state()
    state["artifacts"] = {
        "frame_scene_0001_0001": {
            "kind": "image",
            "image_artifact_id": "frames/composed/frame_scene_0001_0001_gen.png",
        },
        "video_frame_scene_0001_0001": {
            "kind": "video",
            "video_artifact_id": "video/clips/frame_scene_0001_0001.mp4",
        },
        "video_frame_beat_scene_0001_01_frame_scene_0001_0001": {
            "kind": "video",
            "video_artifact_id": "video/clips/frame_beat_scene_0001_01_frame_scene_0001_0001.mp4",
        },
        "video_frame_scene_0001_0001_extended_tail": {
            "kind": "video",
            "video_artifact_id": "video/clips/frame_scene_0001_0001_extended_tail.mp4",
        },
    }
    save_production_state(project_dir, state)

    items = _items(build_workspace_output("proj_sa_film", project_dir, {}))

    assert items["clips-zip"]["count"] == 1
    assert items["images-zip"]["count"] == 1
    assert items["film-final"]["available"] is False
    assert "frame_scene_0001_0002" in items["film-final"]["description"]


def test_story_atom_output_does_not_relabel_full_export_as_old_preview(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_sa_preview"
    _write_onboarding(project_dir, {"projectScope": "film", "projectScopes": ["film"]})
    graph_dir = project_dir / "story_atom/sw/graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({
            "schema": "storyatom.graph/v1.5",
            "nodes": [{"cid": "frame_001", "fields": {"delivery_order": 1}}],
        }),
        encoding="utf-8",
    )
    preview_rel = "video/export/project_proj_sa_preview_preview.mp4"
    _touch(project_dir, preview_rel)
    state = empty_state()
    state["artifacts"] = {
        "frame_001": {
            "kind": "video",
            "video_artifact_id": "video/clips/frame_001.mp4",
        },
        "video_frame_001": {
            "kind": "video",
            "video_artifact_id": "video/clips/frame_001.mp4",
        },
        "export_film": {
            "kind": "export",
            "status": "degraded",
            "artifact_id": preview_rel,
            "partial": True,
            "ordered_clip_ids": ["clip_001", "clip_002", "clip_003"],
            "omitted_clip_ids": ["clip_004", "clip_005"],
        }
    }
    save_production_state(project_dir, state)

    item = _items(build_workspace_output("proj_sa_preview", project_dir, {}))["film-final"]

    assert item["available"] is True
    assert item["label"] == "Final film"
    assert "every approved clip" in item["description"]
    assert item["url"] == "/api/projects/proj_sa_preview/video/export.mp4?scope=film"


def test_comic_export_rels_matches_only_export_naming(tmp_path: Path) -> None:
    assert comic_export_rels(tmp_path) == {"pagesZip": None, "pdf": None}
    _touch(tmp_path, "comic/export/project_demo_comic_pages.zip")
    _touch(tmp_path, "comic/export/project_demo_comic.pdf")
    _touch(tmp_path, "comic/export/unrelated.txt")
    assert comic_export_rels(tmp_path) == {
        "pagesZip": "comic/export/project_demo_comic_pages.zip",
        "pdf": "comic/export/project_demo_comic.pdf",
    }


def test_workspace_snapshot_reports_carry_comic_deliverables(tmp_path: Path) -> None:
    from web.workspace_snapshot import _build_workspace_snapshot_uncached

    project_dir = tmp_path / "project_story_order"
    _touch(project_dir, "comic/export/project_project_story_order_comic_pages.zip")
    _touch(project_dir, "comic/export/project_project_story_order_comic.pdf")

    reports = _build_workspace_snapshot_uncached("project_story_order", project_dir)["reports"]

    assert reports["comicPagesZip"] == (
        "/api/projects/project_story_order/file/comic/export/"
        "project_project_story_order_comic_pages.zip"
    )
    assert reports["comicPdf"] == (
        "/api/projects/project_story_order/file/comic/export/"
        "project_project_story_order_comic.pdf"
    )
