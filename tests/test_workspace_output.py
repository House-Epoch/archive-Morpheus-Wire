"""Tranche 5 Output tab read model: deliverables per active scope."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.graph.v5.models import ExportNode, stamp_content_hash
from pipeline.storyatom.production_state import empty_state, save_production_state
from web.routes.output import OutputRouteDependencies, create_output_router
from web.workspace_output import build_workspace_output, comic_export_rels

from tests.test_ensemble_story_order import _graph as _story_order_graph


def _write_graph(project_dir: Path, graph: Any) -> None:
    graph.project.pipeline_engine = "ensemble_v0_2_1"
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        stamp_content_hash(graph).model_dump_json(), encoding="utf-8"
    )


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


def test_output_read_model_lists_film_and_comic_deliverables(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_story_order"
    graph = _story_order_graph("film")
    _touch(project_dir, "video/export/project_project_story_order_final.mp4")
    _touch(project_dir, "comic/export/project_project_story_order_comic_pages.zip")
    _touch(project_dir, "comic/export/project_project_story_order_comic.pdf")
    graph.exports.append(
        ExportNode(
            export_id="export_film",
            scope="film",
            artifact_id="video/export/project_project_story_order_final.mp4",
            status="complete",
        )
    )
    graph.exports.append(
        ExportNode(
            export_id="export_comic",
            scope="comic",
            artifact_id="comic/export/project_project_story_order_comic.pdf",
            status="complete",
        )
    )
    _write_graph(project_dir, graph)
    _write_onboarding(project_dir, {"projectScopes": ["film", "comic"]})

    payload = build_workspace_output(
        "project_story_order", project_dir, _snapshot(clips=2, images=3)
    )

    assert payload["scopes"] == ["film", "comic"]
    items = _scope_items(payload)
    assert set(items) == {
        "film-final",
        "clips-zip",
        "images-zip",
        "storyboard-pdf",
        "comic-pages-zip",
        "comic-pdf",
    }
    assert items["film-final"]["available"] is True
    assert items["film-final"]["url"] == (
        "/api/projects/project_story_order/video/export.mp4?scope=film"
    )
    assert items["clips-zip"]["url"] == "/api/projects/project_story_order/video/clips.zip"
    assert items["clips-zip"]["count"] == 2
    assert items["images-zip"]["url"] == "/api/projects/project_story_order/storyboard/images.zip"
    assert items["images-zip"]["count"] == 3
    assert (
        items["storyboard-pdf"]["url"]
        == "/api/projects/project_story_order/storyboard/storyboard.pdf"
    )
    assert items["storyboard-pdf"]["count"] == 3
    assert items["storyboard-pdf"]["kind"] == "document"
    assert items["comic-pages-zip"]["url"].startswith(
        "/api/projects/project_story_order/file/comic/export/"
    )
    assert items["comic-pdf"]["available"] is True
    assert items["comic-pdf"]["form"] == "comic"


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


def test_output_read_model_lists_short_story_film(tmp_path: Path) -> None:
    project_dir = tmp_path / "short_story_project"
    graph = _story_order_graph("short_story")
    rel = "video/export/project_short_story_project_final.mp4"
    _touch(project_dir, rel)
    graph.exports.append(
        ExportNode(
            export_id="export_short_story",
            scope="short_story",
            artifact_id=rel,
            status="complete",
        )
    )
    _write_graph(project_dir, graph)
    _write_onboarding(project_dir, {"projectScopes": ["short_story"]})

    payload = build_workspace_output(
        "short_story_project", project_dir, _snapshot(clips=2, images=3)
    )

    item = _items(payload)["short_story-final"]
    assert payload["scopes"] == ["short_story"]
    assert item["label"] == "Short story film"
    assert item["available"] is True
    assert item["url"] == (
        "/api/projects/short_story_project/video/export.mp4?scope=short_story"
    )


def test_output_read_model_surfaces_failed_comic_export(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_story_order"
    graph = _story_order_graph("comic")
    graph.exports.append(
        ExportNode(
            export_id="export_comic",
            scope="comic",
            status="failed",
            error="missing rendered pages: page_x",
        )
    )
    _write_graph(project_dir, graph)
    _write_onboarding(project_dir, {"projectScopes": ["comic"]})

    payload = build_workspace_output("project_story_order", project_dir, _snapshot())

    items = _items(payload)
    # Comic-only project: the issue, and nothing else. No video deliverables,
    # and no frame exports either — see the frame-render note below.
    assert set(_scope_items(payload)) == {"comic-pages-zip", "comic-pdf"}
    assert items["comic-pdf"]["available"] is False
    assert items["comic-pdf"]["error"] == "missing rendered pages: page_x"
    assert items["comic-pages-zip"]["error"] == "missing rendered pages: page_x"


def test_comic_is_not_offered_frame_exports_it_can_never_render(tmp_path: Path) -> None:
    """A comic renders no frame images, so both image deliverables are moot.

    Its `pages` phase replaced beats and frames: the panels stay prose that the
    page render consumes, and `FRAME_RENDER_SCOPES` excludes comic for exactly
    that reason (it is also why a comic gets no Frames tab). Live on
    2026-08-05, a comic with 11 drawn pages showed "Frame images + prompts ZIP"
    and "Storyboard PDF" pending under an IMAGES heading, and no amount of
    rendering could have resolved them.
    """
    project_dir = tmp_path / "comic_only"
    _write_graph(project_dir, _story_order_graph("comic"))
    _write_onboarding(project_dir, {"projectScopes": ["comic"]})

    # `images=4` proves the gate is the scope, not an empty board: a comic
    # authors frame records, it just never renders them.
    payload = build_workspace_output("comic_only", project_dir, _snapshot(images=4))

    assert _scope_forms(payload) == {"comic"}


def test_a_scope_that_renders_frames_still_gets_the_image_exports(tmp_path: Path) -> None:
    project_dir = tmp_path / "trailer_only"
    _write_graph(project_dir, _story_order_graph("trailer"))
    _write_onboarding(project_dir, {"projectScopes": ["trailer"]})

    payload = build_workspace_output("trailer_only", project_dir, _snapshot(images=4))

    items = _items(payload)
    assert items["images-zip"]["available"] is True
    assert items["images-zip"]["count"] == 4
    assert items["storyboard-pdf"]["available"] is True


def test_a_mix_that_ships_film_keeps_the_image_exports(tmp_path: Path) -> None:
    # The comic lane adds its pages; it does not take the film lane's frames
    # away, because that lane really does render them.
    project_dir = tmp_path / "film_and_comic"
    _write_graph(project_dir, _story_order_graph("film"))
    _write_onboarding(project_dir, {"projectScopes": ["film", "comic"]})

    payload = build_workspace_output("film_and_comic", project_dir, _snapshot(images=2))

    assert _scope_forms(payload) == {"video", "images", "comic"}


def test_the_pages_zip_is_served_per_request_once_pages_are_drawn(tmp_path: Path) -> None:
    """It cannot depend on a stored artifact that will not fit.

    A page renders at ~20 MB, so the export pass's upload of this archive hit
    the 50 MB Storage cap and 413'd from about three pages up — which killed
    the whole export, PDF included. Live on 2026-08-05 a 30-page issue shipped
    its PDF and lost the zip to exactly that.
    """
    project_dir = tmp_path / "proj_comic"
    graph = _story_order_graph("comic")
    from pipeline.graph.v5.models import PageNode

    graph.pages.append(
        PageNode(
            page_id="page_001",
            scene_id="scene_1",
            number=1,
            media_artifact_id="comic/pages/page_001.png",
            render_status="complete",
        )
    )
    _write_graph(project_dir, graph)
    _write_onboarding(project_dir, {"projectScopes": ["comic"]})

    item = _items(build_workspace_output("proj_comic", project_dir, _snapshot()))["comic-pages-zip"]

    assert item["count"] == 1
    assert item["available"] is True
    assert item["url"] == "/api/projects/proj_comic/comic/pages.zip"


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


def test_story_atom_output_exposes_an_explicit_degraded_preview(tmp_path: Path) -> None:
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
    assert item["label"] == "Preview cut"
    assert "3 rendered clips" in item["description"]
    assert "2 authored clips remain omitted" in item["description"]
    assert item["url"] == "/api/projects/proj_sa_preview/video/export.mp4?scope=film"


def test_reference_deliverables_are_listed_for_every_scope(tmp_path: Path) -> None:
    """Script, wiki and bible media are not the render stage's business.

    They exist long before a clip does, and Output used to list neither them
    nor itself until stage 6 — so a project sitting on a finished script, a
    wiki and a full entity pass reported an Output tab with nothing in it.
    """
    for scope in ("film", "comic", "trailer", "short_story"):
        project_dir = tmp_path / f"proj_{scope}"
        _write_graph(project_dir, _story_order_graph("film" if scope == "short_story" else scope))
        _write_onboarding(project_dir, {"projectScopes": [scope]})

        payload = build_workspace_output(f"proj_{scope}", project_dir, _snapshot())

        reference = {item["id"] for item in payload["outputs"] if item["form"] == "reference"}
        assert reference == {"script-md", "wiki-pdf", "entities-zip"}


def test_a_script_becomes_downloadable_as_soon_as_it_is_authored(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    _write_graph(project_dir, _story_order_graph("film"))
    _write_onboarding(project_dir, {"projectScopes": ["film"]})

    without = _items(build_workspace_output("proj", project_dir, _snapshot()))["script-md"]
    assert without["available"] is False

    snapshot = {**_snapshot(), "scriptText": "KAELIN: The bridges are dying."}
    with_script = _items(build_workspace_output("proj", project_dir, snapshot))["script-md"]
    assert with_script["available"] is True
    assert with_script["url"] == "/api/projects/proj/script.md"


def test_the_wiki_is_offered_once_story_atom_has_harvested_one(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    _write_graph(project_dir, _story_order_graph("film"))
    _write_onboarding(project_dir, {"projectScopes": ["film"]})

    assert _items(build_workspace_output("proj", project_dir, _snapshot()))["wiki-pdf"]["available"] is False

    # package_wiki copies it to reports/<slug>_wiki.pdf.
    _touch(project_dir, "reports/trace_wiki.pdf")
    item = _items(build_workspace_output("proj", project_dir, _snapshot()))["wiki-pdf"]

    assert item["available"] is True
    assert item["url"].endswith("reports/trace_wiki.pdf")


def test_bible_media_is_counted_off_the_states_that_hold_it(tmp_path: Path) -> None:
    from pipeline.graph.v5.models import EntityState, LocationNode

    project_dir = tmp_path / "proj"
    graph = _story_order_graph("film")
    # Media hangs off states, never off the entity node itself.
    graph.locations.append(
        LocationNode(
            location_id="loc_bridge",
            name="Last Living Bridge",
            states=[
                EntityState(
                    state_id="dusk",
                    reference_artifact_ids=["locations/primary/bridge.png"],
                )
            ],
        )
    )
    _write_graph(project_dir, graph)
    _write_onboarding(project_dir, {"projectScopes": ["film"]})

    item = _items(build_workspace_output("proj", project_dir, _snapshot()))["entities-zip"]

    assert item["count"] == 1
    assert item["url"] == "/api/projects/proj/bible/entities.zip"


def test_comic_export_rels_matches_only_export_naming(tmp_path: Path) -> None:
    assert comic_export_rels(tmp_path) == {"pagesZip": None, "pdf": None}
    _touch(tmp_path, "comic/export/project_demo_comic_pages.zip")
    _touch(tmp_path, "comic/export/project_demo_comic.pdf")
    _touch(tmp_path, "comic/export/unrelated.txt")
    assert comic_export_rels(tmp_path) == {
        "pagesZip": "comic/export/project_demo_comic_pages.zip",
        "pdf": "comic/export/project_demo_comic.pdf",
    }


def test_output_route_serves_read_model(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_story_order"
    graph = _story_order_graph("film")
    _write_graph(project_dir, graph)
    _write_onboarding(project_dir, {"projectScopes": ["film"]})

    async def workspace_snapshot(_project_id: str) -> dict[str, Any]:
        return _snapshot(clips=1)

    app = FastAPI()
    app.include_router(
        create_output_router(
            OutputRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                workspace_snapshot=workspace_snapshot,
            )
        )
    )
    response = TestClient(app).get("/api/projects/project_story_order/output")

    assert response.status_code == 200
    payload = response.json()
    assert payload["projectId"] == "project_story_order"
    assert payload["scopes"] == ["film"]
    items = _items(payload)
    assert items["clips-zip"]["available"] is True
    assert items["film-final"]["available"] is True
    assert items["film-final"]["url"] == (
        "/api/projects/project_story_order/video/export.mp4?scope=film"
    )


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
