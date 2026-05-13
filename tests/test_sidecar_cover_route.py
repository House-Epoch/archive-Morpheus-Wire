from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.cover import CoverRouteDependencies, create_cover_router


def _client_for(deps: CoverRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_cover_router(deps))
    return TestClient(app)


def test_cover_upload_route_persists_cover_and_metadata(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    sync_calls: list[tuple[Path, str | Path]] = []
    meta_calls: list[Path] = []

    def save_cover(project_dir_arg: Path, data: bytes) -> Path:
        assert project_dir_arg == project_dir
        assert data == b"cover-bytes"
        target = project_dir / "reports" / "project_cover.png"
        target.parent.mkdir(parents=True)
        target.write_bytes(data)
        return target

    async def sync_asset(project_dir_arg: Path, rel_path: str | Path) -> dict | None:
        sync_calls.append((project_dir_arg, rel_path))
        if rel_path == "reports/project_cover.png":
            return {"storage_object_path": "owners/u/project-a/reports/project_cover.png"}
        return None

    client = _client_for(
        CoverRouteDependencies(
            assert_project=lambda project_id: project_dir if project_id == "project-a" else project_dir,
            save_cover_upload_as_png=save_cover,
            record_cover_upload_meta=lambda path: meta_calls.append(path),
            sync_project_asset_if_needed=sync_asset,
            project_file_url=lambda rel_path: f"/api/projects/project-a/file/{rel_path}",
        )
    )

    response = client.post(
        "/api/projects/project-a/cover",
        files={"file": ("cover.png", b"cover-bytes", "image/png")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "applied": True,
        "path": "reports/project_cover.png",
        "imageUrl": "/api/projects/project-a/file/reports/project_cover.png",
        "storageObjectPath": "owners/u/project-a/reports/project_cover.png",
        "bytes": len(b"cover-bytes"),
    }
    assert meta_calls == [project_dir]
    assert sync_calls == [
        (project_dir, "reports/project_cover.png"),
        (project_dir, "reports/project_cover_summary.md"),
        (project_dir, "reports/project_cover_meta.json"),
        (project_dir, "project_manifest.json"),
    ]


def test_cover_upload_route_rejects_non_image_content_type(tmp_path: Path) -> None:
    client = _client_for(
        CoverRouteDependencies(
            assert_project=lambda _project_id: tmp_path,
            save_cover_upload_as_png=lambda _project_dir, _data: tmp_path / "unused.png",
            record_cover_upload_meta=lambda _project_dir: None,
            sync_project_asset_if_needed=lambda _project_dir, _rel_path: None,
            project_file_url=lambda _rel_path: None,
        )
    )

    response = client.post(
        "/api/projects/project-a/cover",
        files={"file": ("notes.txt", b"not-image", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Cover must be an image, got text/plain"
