from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import web.routes.gateway_public as gateway_public
from web.routes.gateway_public import GatewayPublicDependencies, register_gateway_public_routes


@pytest.fixture(autouse=True)
def _reset_featured_demo_caches() -> None:
    # The featured-demo route keeps module-global caches (built-manifest +
    # negative hydrate cache). Clear them around every test so one test's
    # cached payload / miss can't leak into the next.
    gateway_public._manifest_cache.clear()
    gateway_public._hydrate_miss_until.clear()
    yield
    gateway_public._manifest_cache.clear()
    gateway_public._hydrate_miss_until.clear()


def _client_for(
    *,
    rows: list[dict[str, Any]] | None = None,
    fail_status: int | None = None,
    calls: dict[str, Any] | None = None,
    user_project_dir=None,
    read_json_if_exists=None,
    project_asset_urls=None,
    hydrate_project_assets_for_replica=None,
) -> TestClient:
    app = FastAPI()
    calls = calls if calls is not None else {"selects": [], "logs": []}

    async def supabase_rest_select(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        calls["selects"].append((table, params))
        if fail_status is not None:
            raise HTTPException(status_code=fail_status, detail="not migrated")
        return rows or []

    deps = GatewayPublicDependencies(
        supabase_rest_select=supabase_rest_select,
        gateway_log=lambda *args, **kwargs: calls["logs"].append((args, kwargs)),
        user_project_dir=user_project_dir,
        read_json_if_exists=read_json_if_exists,
        project_asset_urls=project_asset_urls,
        hydrate_project_assets_for_replica=hydrate_project_assets_for_replica,
    )
    register_gateway_public_routes(app, lambda: deps)
    return TestClient(app)


def test_public_news_more_posts_serializes_published_rows() -> None:
    calls: dict[str, Any] = {"selects": [], "logs": []}
    client = _client_for(
        rows=[
            {
                "id": "post-a",
                "title": "Launch",
                "slug": "launch",
                "summary": "Shipped",
                "blocks": [{"type": "paragraph", "content": "Hello", "attrs": {}}],
                "cover_image_url": "https://cdn.example/cover.png",
                "featured": 1,
                "sort_order": "3",
            }
        ],
        calls=calls,
    )

    response = client.get("/api/news-more/posts", params={"limit": 500})

    assert response.status_code == 200
    assert response.json() == {
        "posts": [
            {
                "id": "post-a",
                "title": "Launch",
                "slug": "launch",
                "eyebrow": "Update",
                "summary": "Shipped",
                "blocks": [{"type": "paragraph", "content": "Hello", "attrs": {}}],
                "cover_image_url": "https://cdn.example/cover.png",
                "featured": True,
                "sort_order": 3,
                "published_at": None,
                "created_at": None,
                "updated_at": None,
            }
        ]
    }
    assert calls["selects"] == [
        (
            "news_posts",
            {
                "select": "id,title,slug,eyebrow,summary,blocks,cover_image_url,featured,sort_order,published_at,created_at,updated_at",
                "status": "eq.published",
                "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
                "limit": "100",
            },
        )
    ]


def test_public_news_more_posts_falls_back_when_table_unavailable() -> None:
    calls: dict[str, Any] = {"selects": [], "logs": []}
    client = _client_for(fail_status=503, calls=calls)

    response = client.get("/api/news-more/posts")

    assert response.status_code == 200
    assert response.json() == {"posts": []}
    assert calls["logs"][0][0][1] == "news_posts_unavailable"


def test_public_featured_demo_project_reads_selected_platform_project(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_01kabc"
    project_dir = tmp_path / owner_id / project_id
    frame_dir = project_dir / "frames" / "composed"
    frame_dir.mkdir(parents=True)
    (frame_dir / "f_001_gen.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    video_dir = project_dir / "video" / "clips"
    video_dir.mkdir(parents=True)
    (video_dir / "f_001.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    reports_dir = project_dir / "reports"
    reports_dir.mkdir()
    (reports_dir / "project_cover.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Staff Demo",
                "mediaStyle": "live_clear",
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                        "videoPath": "video/clips/f_001.mp4",
                        "narrativeBeat": "First frame.",
                        "castIds": ["cast_ava"],
                    }
                ],
                "cast": [{"castId": "cast_ava", "name": "Ava"}],
            }
        ),
        encoding="utf-8",
    )

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "project_ulid": "01KABC",
                "owner_user_id": owner_id,
                "owner_email": "staff@example.com",
                "project_path": f"{owner_id}/{project_id}",
                "title": "Staff Demo",
                "summary": "",
                "metadata": {},
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert payload["title"] == "Staff Demo"
    assert payload["sourceProjectId"] == project_id
    assert payload["counts"] == {"cast": 1, "locations": 0, "props": 0, "frames": 1}
    assert payload["coverImageUrl"] == "/api/demo/featured/file/reports/project_cover.png"
    assert payload["timeline"][0]["imageUrl"] == "/api/demo/featured/file/frames/composed/f_001_gen.png"
    assert payload["timeline"][0]["videoUrl"] == "/api/demo/featured/file/video/clips/f_001.mp4"


def test_public_featured_demo_project_includes_fallback_cover(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_fallback_cover"
    project_dir = tmp_path / owner_id / project_id
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "project_cover.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (reports_dir / "project_cover_meta.json").write_text(
        json.dumps({"generationStatus": "fallback", "model": "local/fallback-poster"}),
        encoding="utf-8",
    )
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Fallback Cover Demo",
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    async def project_asset_urls(selected_project_id: str, logical_paths: list[str] | None = None) -> dict[str, str]:
        assert selected_project_id == project_id
        assert logical_paths is not None
        assert "reports/project_cover.png" in logical_paths
        assert "frames/composed/f_001_gen.png" in logical_paths
        return {
            "reports/project_cover.png#cover": "https://cdn.example.test/cover-fallback.webp",
            "frames/composed/f_001_gen.png#frame": "https://cdn.example.test/frame-large.webp",
            "frames/composed/f_001_gen.png#thumb": "https://cdn.example.test/frame-thumb.webp",
        }

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Fallback Cover Demo",
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
        project_asset_urls=project_asset_urls,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert payload["coverImageUrl"] == "https://cdn.example.test/cover-fallback.webp"
    assert payload["posterUrl"] == "https://cdn.example.test/frame-large.webp"
    assert payload["timeline"][0]["imageUrl"] == "https://cdn.example.test/frame-large.webp"


def test_public_featured_demo_project_keeps_cover_override_url_without_local_file(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_cover_override"
    project_dir = tmp_path / owner_id / project_id
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "project_cover.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    frame_dir = project_dir / "frames" / "composed"
    frame_dir.mkdir(parents=True)
    (frame_dir / "f_001_gen.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Cover Override Demo",
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Cover Override Demo",
                "metadata": {
                    "walkthrough_config": {
                        "coverImageOverride": "cover_01kabc.png",
                    }
                },
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert payload["coverImageUrl"] == "/api/demo/featured/override/cover/cover_01kabc.png"
    assert payload["coverImageOverrideUrl"] == "/api/demo/featured/override/cover/cover_01kabc.png"
    assert payload["projectCoverImageUrl"] == "/api/demo/featured/file/reports/project_cover.png"


def test_public_featured_demo_cover_override_serves_storage_when_local_file_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PROJECTS_ROOT", str(tmp_path / "projects"))

    async def fake_download(filename: str) -> bytes | None:
        assert filename == "cover_storage.png"
        return b"\x89PNG\r\n\x1a\nstored"

    monkeypatch.setattr(
        "web.routes.gateway_public.download_cover_override_storage",
        fake_download,
    )
    client = _client_for()

    response = client.get("/api/demo/featured/override/cover/cover_storage.png")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content == b"\x89PNG\r\n\x1a\nstored"


def test_public_featured_demo_project_uses_graph_frames_when_manifest_frames_empty(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_graph_frames"
    project_dir = tmp_path / owner_id / project_id
    frame_dir = project_dir / "frames" / "composed"
    frame_dir.mkdir(parents=True)
    (frame_dir / "f_001_gen.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    video_dir = project_dir / "video" / "clips"
    video_dir.mkdir(parents=True)
    (video_dir / "f_001.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Graph Frame Demo", "frames": []}),
        encoding="utf-8",
    )
    (project_dir / "graph").mkdir()
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frame_order": ["f_001"],
                "frames": {
                    "f_001": {
                        "scene_id": "scene_1",
                        "sequence_index": 1,
                        "source_text": "Graph frame should render.",
                        "suggested_duration": 6,
                        "cast_visible": [{"cast_id": "cast_ava", "frame_role": "foreground"}],
                        "composed_image_path": "frames/composed/f_001_gen.png",
                        "video_path": "video/clips/f_001.mp4",
                        "dialogue": [{"speaker_tag": "Ava", "text": "The graph owns this line."}],
                    }
                },
                "cast": {"cast_ava": {"display_name": "Ava"}},
            }
        ),
        encoding="utf-8",
    )

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Graph Frame Demo",
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"]["frames"] == 1
    assert payload["timeline"][0]["imageUrl"] == "/api/demo/featured/file/frames/composed/f_001_gen.png"
    assert payload["timeline"][0]["videoUrl"] == "/api/demo/featured/file/video/clips/f_001.mp4"
    assert payload["timeline"][0]["castIds"] == ["cast_ava"]
    assert payload["timeline"][0]["dialogue"][0]["text"] == "The graph owns this line."


def test_public_featured_demo_file_only_serves_selected_project_media(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_01kabc"
    project_dir = tmp_path / owner_id / project_id
    frame_dir = project_dir / "frames"
    frame_dir.mkdir(parents=True)
    (frame_dir / "f_001.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    video_dir = project_dir / "video" / "clips"
    video_dir.mkdir(parents=True)
    (video_dir / "f_001.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (project_dir / "source_files").mkdir()
    (project_dir / "source_files" / "pitch.md").write_text("private text", encoding="utf-8")

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
    )

    image_response = client.get("/api/demo/featured/file/frames/f_001.png")
    assert image_response.status_code == 200
    # Served media must be cacheable so the public landing doesn't re-download
    # every frame/clip through the gateway on each navigation and scroll.
    assert "max-age" in image_response.headers.get("cache-control", "")
    video_response = client.get("/api/demo/featured/file/video/clips/f_001.mp4")
    assert video_response.status_code == 200
    assert "max-age" in video_response.headers.get("cache-control", "")
    assert client.get("/api/demo/featured/file/source_files/pitch.md").status_code == 403


def test_public_featured_demo_external_path_can_resolve_owner_project_prefix(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "external_staff_project"
    project_dir = tmp_path / owner_id / project_id
    (project_dir / "frames").mkdir(parents=True)
    (project_dir / "frames" / "f_001.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "External Demo", "frames": [{"frameId": "f_001", "sequenceIndex": 1}]}),
        encoding="utf-8",
    )

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "external_project",
                "project_path": f"{owner_id}/{project_id}",
                "title": "External Demo",
            }
        ],
        user_project_dir=lambda owner, project: tmp_path / owner / project,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    assert response.json()["timeline"][0]["imageUrl"] == "/api/demo/featured/file/frames/f_001.png"


def test_public_featured_demo_hydrates_selected_project_scaffold(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_hydrated"
    project_dir = tmp_path / owner_id / project_id
    calls: dict[str, Any] = {"selects": [], "logs": [], "hydrates": []}

    async def hydrate_project_assets_for_replica(
        selected_project_id: str,
        selected_owner_id: str,
        selected_project_dir: Path,
        *,
        force: bool = False,
        asset_kinds: tuple[str, ...] | None = None,
    ) -> None:
        calls["hydrates"].append((selected_project_id, selected_owner_id, selected_project_dir, force))
        assert selected_project_id == project_id
        assert selected_owner_id == owner_id
        assert selected_project_dir == project_dir
        assert force is True
        # Public demo read must request a narrow, manifest-relevant set of
        # kinds — not the full scaffold — so it never times out downloading
        # hundreds of log files before project_manifest.json lands.
        assert asset_kinds is not None
        assert "project_file" in asset_kinds
        (project_dir / "frames").mkdir(parents=True)
        (project_dir / "frames" / "f_001.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (project_dir / "project_manifest.json").write_text(
            json.dumps({"projectName": "Hydrated Demo", "frames": [{"frameId": "f_001", "sequenceIndex": 1}]}),
            encoding="utf-8",
        )

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Hydrated Demo",
            }
        ],
        calls=calls,
        user_project_dir=lambda _owner_id, _project_id: project_dir,
        hydrate_project_assets_for_replica=hydrate_project_assets_for_replica,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    assert response.json()["timeline"][0]["imageUrl"] == "/api/demo/featured/file/frames/f_001.png"
    assert calls["hydrates"] == [(project_id, owner_id, project_dir, True)]


def test_public_featured_demo_caches_built_manifest(tmp_path: Path) -> None:
    # The built manifest (with freshly signed URLs) is cached in-process for
    # 300s so repeat hits don't re-sign ~40 URLs and re-query the setting on
    # every request. A second GET must be served from cache: no extra
    # featured_demo_project select.
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_cache_hit"
    project_dir = tmp_path / owner_id / project_id
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Cache Hit Demo", "frames": [{"frameId": "f_001", "sequenceIndex": 1}]}),
        encoding="utf-8",
    )

    calls: dict[str, Any] = {"selects": [], "logs": []}
    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Cache Hit Demo",
            }
        ],
        calls=calls,
        user_project_dir=lambda _owner_id, _project_id: project_dir,
    )

    first = client.get("/api/demo/featured")
    setting_selects_after_first = sum(1 for t, _ in calls["selects"] if t == "featured_demo_project")
    second = client.get("/api/demo/featured")
    setting_selects_after_second = sum(1 for t, _ in calls["selects"] if t == "featured_demo_project")

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert setting_selects_after_first == 1
    # No additional setting query on the cached hit.
    assert setting_selects_after_second == 1


def test_public_featured_demo_negative_caches_missing_artifacts(tmp_path: Path) -> None:
    # When hydration can't produce project_manifest.json, the route must 404
    # fast and NOT re-run the expensive hydrate on every subsequent hit — a
    # single anonymous landing page previously stalled the worker for 12s per
    # request against a broken featured project.
    import web.routes.gateway_public as gp

    gp._hydrate_miss_until.clear()

    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_missing_artifacts"
    project_dir = tmp_path / owner_id / project_id
    calls: dict[str, Any] = {"selects": [], "logs": [], "hydrates": []}

    async def hydrate_never_succeeds(
        selected_project_id: str,
        selected_owner_id: str,
        selected_project_dir: Path,
        *,
        force: bool = False,
        asset_kinds: tuple[str, ...] | None = None,
    ) -> None:
        # Simulate a project whose artifacts don't exist in Storage: the
        # hydrate runs but never writes project_manifest.json.
        calls["hydrates"].append((selected_project_id, selected_owner_id, force))

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Broken Demo",
            }
        ],
        calls=calls,
        user_project_dir=lambda _owner_id, _project_id: project_dir,
        hydrate_project_assets_for_replica=hydrate_never_succeeds,
    )

    first = client.get("/api/demo/featured")
    second = client.get("/api/demo/featured")

    assert first.status_code == 404
    assert second.status_code == 404
    # Hydration attempted exactly once — the second hit was short-circuited
    # by the negative cache.
    assert len(calls["hydrates"]) == 1

    gp._hydrate_miss_until.clear()


def test_public_featured_demo_uses_signed_remote_project_media(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_remote_media"
    project_dir = tmp_path / owner_id / project_id
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Remote Media Demo",
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                        "videoPath": "video/clips/f_001.mp4",
                    }
                ],
                "cast": [{"castId": "cast_ava", "name": "Ava", "compositePath": "cast/composites/cast_ava_ref.png"}],
            }
        ),
        encoding="utf-8",
    )

    async def project_asset_urls(selected_project_id: str, logical_paths: list[str] | None = None) -> dict[str, str]:
        assert selected_project_id == project_id
        assert logical_paths is not None
        assert "frames/composed/f_001_gen.png" in logical_paths
        assert "reports/project_cover.png" in logical_paths
        assert "cast/composites/cast_ava_ref.png" in logical_paths
        assert "video/clips/f_001.mp4" in logical_paths
        return {
            "frames/composed/f_001_gen.png#frame": "https://cdn.example.test/frame-large.webp",
            "frames/composed/f_001_gen.png#thumb": "https://cdn.example.test/frame-thumb.webp",
            "reports/project_cover.png#cover": "https://cdn.example.test/cover-large.webp",
            "cast/composites/cast_ava_ref.png#entity": "https://cdn.example.test/cast-large.webp",
            "cast/composites/cast_ava_ref.png#thumb": "https://cdn.example.test/cast-thumb.webp",
            "video/clips/f_001.mp4": "https://cdn.example.test/clip.mp4",
        }

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Remote Media Demo",
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
        project_asset_urls=project_asset_urls,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert payload["timeline"][0]["imageUrl"] == "https://cdn.example.test/frame-large.webp"
    assert payload["timeline"][0]["thumbnailUrl"] == "https://cdn.example.test/frame-thumb.webp"
    assert payload["timeline"][0]["videoUrl"] == "https://cdn.example.test/clip.mp4"
    assert payload["entities"]["cast"][0]["imageUrl"] == "https://cdn.example.test/cast-large.webp"
    assert payload["entities"]["cast"][0]["thumbnailUrl"] == "https://cdn.example.test/cast-thumb.webp"
    assert payload["overviewVideoUrl"] == "https://cdn.example.test/clip.mp4"
    assert payload["coverImageUrl"] == "https://cdn.example.test/cover-large.webp"


def test_public_featured_demo_uses_signed_remote_graph_frame_media(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_remote_graph_media"
    project_dir = tmp_path / owner_id / project_id
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": "Remote Graph Demo", "frames": []}),
        encoding="utf-8",
    )
    (project_dir / "graph").mkdir()
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frame_order": ["f_001"],
                "frames": {
                    "f_001": {
                        "sequence_index": 1,
                        "composed_image_path": "frames/composed/f_001_gen.png",
                        "video_path": "video/clips/f_001.mp4",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    async def project_asset_urls(selected_project_id: str, logical_paths: list[str] | None = None) -> dict[str, str]:
        assert selected_project_id == project_id
        assert logical_paths is not None
        assert "frames/composed/f_001_gen.png" in logical_paths
        assert "video/clips/f_001.mp4" in logical_paths
        return {
            "frames/composed/f_001_gen.png#frame": "https://cdn.example.test/graph-frame-large.webp",
            "frames/composed/f_001_gen.png#thumb": "https://cdn.example.test/graph-frame-thumb.webp",
            "video/clips/f_001.mp4": "https://cdn.example.test/graph-clip.mp4",
        }

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Remote Graph Demo",
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
        project_asset_urls=project_asset_urls,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"]["frames"] == 1
    assert payload["timeline"][0]["imageUrl"] == "https://cdn.example.test/graph-frame-large.webp"
    assert payload["timeline"][0]["thumbnailUrl"] == "https://cdn.example.test/graph-frame-thumb.webp"
    assert payload["timeline"][0]["videoUrl"] == "https://cdn.example.test/graph-clip.mp4"


def test_public_featured_demo_applies_walkthrough_media_config(tmp_path: Path) -> None:
    owner_id = "00000000-0000-0000-0000-000000000001"
    project_id = "staff_project_walkthrough_config"
    project_dir = tmp_path / owner_id / project_id
    frame_dir = project_dir / "frames" / "composed"
    frame_dir.mkdir(parents=True)
    video_dir = project_dir / "video" / "clips"
    video_dir.mkdir(parents=True)
    for frame_id in ("f_001", "f_002", "f_003"):
        (frame_dir / f"{frame_id}_gen.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (video_dir / f"{frame_id}.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Configurable Walkthrough",
                "frames": [
                    {
                        "frameId": "f_001",
                        "sequenceIndex": 1,
                        "generatedImagePath": "frames/composed/f_001_gen.png",
                        "videoPath": "video/clips/f_001.mp4",
                    },
                    {
                        "frameId": "f_002",
                        "sequenceIndex": 2,
                        "generatedImagePath": "frames/composed/f_002_gen.png",
                        "videoPath": "video/clips/f_002.mp4",
                    },
                    {
                        "frameId": "f_003",
                        "sequenceIndex": 3,
                        "generatedImagePath": "frames/composed/f_003_gen.png",
                        "videoPath": "video/clips/f_003.mp4",
                    },
                ],
                "cast": [
                    {"castId": "cast_ava", "name": "Ava"},
                    {"castId": "cast_ben", "name": "Ben"},
                ],
            }
        ),
        encoding="utf-8",
    )

    client = _client_for(
        rows=[
            {
                "singleton_key": "featured",
                "source_type": "platform_project",
                "project_id": project_id,
                "owner_user_id": owner_id,
                "project_path": f"{owner_id}/{project_id}",
                "title": "Configurable Walkthrough",
                "metadata": {
                    "walkthrough_config": {
                        "timelineFrameIds": ["f_002", "f_003"],
                        "clipFrameIds": ["f_003"],
                        "referenceCastIds": ["cast_ben", "cast_ava"],
                    }
                },
            }
        ],
        user_project_dir=lambda _owner_id, _project_id: project_dir,
    )

    response = client.get("/api/demo/featured")

    assert response.status_code == 200
    payload = response.json()
    assert [frame["id"] for frame in payload["timeline"]] == ["f_002", "f_003"]
    assert [frame["sequence"] for frame in payload["timeline"]] == [1, 2]
    assert [frame["id"] for frame in payload["walkthrough"]["clips"]] == ["f_003"]
    assert payload["walkthrough"]["referenceCastIds"] == ["cast_ben", "cast_ava"]
    assert [entity["id"] for entity in payload["walkthrough"]["referenceCast"]] == ["cast_ben", "cast_ava"]
