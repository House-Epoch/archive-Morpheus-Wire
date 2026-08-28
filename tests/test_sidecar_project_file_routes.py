from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from web.routes.project_files import ProjectFileRouteDependencies, create_project_file_router


class _FakeAssetPersistence:
    def __init__(self, mirrored_target: Path) -> None:
        self.mirrored_target = mirrored_target
        self.calls: list[tuple[Path, str]] = []

    async def mirror_remote_asset_to_cache(self, project_dir: Path, normalized: str) -> Path:
        self.calls.append((project_dir, normalized))
        return self.mirrored_target


class _FakeTransformPersistence:
    def __init__(self) -> None:
        self.sign_calls: list[tuple[str, str, dict[str, Any]]] = []

    async def get_asset_by_rel_path(self, project_id: str, normalized: str) -> dict[str, str]:
        assert project_id == "project-a"
        assert normalized == "frames/f_001.png"
        return {
            "storage_bucket": "project-assets",
            "storage_object_path": "project-a/frames/f_001.png",
        }

    async def create_signed_url(self, bucket: str, object_path: str, **kwargs: Any) -> str:
        self.sign_calls.append((bucket, object_path, kwargs))
        return "https://supabase.example/storage/v1/render/image/authenticated/project-assets/frame?token=test"


def _client_for(deps: ProjectFileRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_project_file_router(deps))
    return TestClient(app)


def _context_recorder(events: list[tuple[str, Any]]) -> tuple:
    return (
        lambda path: events.append(("set", path)) or "token",
        lambda token: events.append(("reset", token)),
    )


def test_project_file_route_delegates_under_project_context(tmp_path: Path) -> None:
    context_events: list[tuple[str, Any]] = []
    set_context, reset_context = _context_recorder(context_events)
    file_calls: list[tuple[Path, str]] = []

    async def ensure_default_project_dir() -> Path:
        return tmp_path

    async def project_file_response(project_dir: Path, requested_path: str) -> JSONResponse:
        file_calls.append((project_dir, requested_path))
        return JSONResponse({"ok": True})

    client = _client_for(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            assert_project=lambda _project_id: tmp_path,
            set_project_context=set_context,
            reset_project_context=reset_context,
            project_file_response=project_file_response,
            get_assets_persistence=lambda _client: None,
            get_http_client=lambda: None,
            should_persist_rel_path=lambda _path: False,
            thumbnail_response=lambda *_args, **_kwargs: JSONResponse({"unexpected": True}),
        )
    )

    response = client.get("/api/project/file/frames/f_001.png")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert file_calls == [(tmp_path, "frames/f_001.png")]
    assert context_events == [("set", tmp_path), ("reset", "token")]


def test_project_thumbnail_route_uses_local_thumbnail_target(tmp_path: Path) -> None:
    (tmp_path / "frames").mkdir()
    (tmp_path / "frames" / "f_001.png").write_bytes(b"png")
    thumbnail_calls: list[tuple[Path, str, dict[str, Any]]] = []

    async def ensure_default_project_dir() -> Path:
        return tmp_path

    def thumbnail_response(project_dir: Path, rel_path: str, **kwargs: Any) -> JSONResponse:
        thumbnail_calls.append((project_dir, rel_path, kwargs))
        return JSONResponse({"thumbnail": True})

    client = _client_for(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            assert_project=lambda _project_id: tmp_path,
            set_project_context=lambda _path: "token",
            reset_project_context=lambda _token: None,
            project_file_response=lambda _dir, _path: None,
            get_assets_persistence=lambda _client: None,
            get_http_client=lambda: None,
            should_persist_rel_path=lambda _path: False,
            thumbnail_response=thumbnail_response,
        )
    )

    response = client.get(
        "/api/project/thumbnail/frames/f_001.png?w=320&h=180&fit=contain&format=jpeg&q=72"
    )

    assert response.status_code == 200
    assert response.json() == {"thumbnail": True}
    assert thumbnail_calls == [
        (
            tmp_path,
            "frames/f_001.png",
            {"width": 320, "height": 180, "fit": "contain", "fmt": "jpeg", "quality": 72},
        )
    ]


def test_project_thumbnail_route_mirrors_remote_asset(tmp_path: Path) -> None:
    normalized = "frames/f_missing.png"
    mirrored_target = tmp_path / ".cache" / "supabase_mirror" / normalized
    persistence = _FakeAssetPersistence(mirrored_target)
    thumbnail_calls: list[tuple[Path, str]] = []

    async def ensure_default_project_dir() -> Path:
        return tmp_path

    def thumbnail_response(project_dir: Path, rel_path: str, **_kwargs: Any) -> JSONResponse:
        thumbnail_calls.append((project_dir, rel_path))
        return JSONResponse({"thumbnail": True})

    client = _client_for(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            assert_project=lambda _project_id: tmp_path,
            set_project_context=lambda _path: "token",
            reset_project_context=lambda _token: None,
            project_file_response=lambda _dir, _path: None,
            get_assets_persistence=lambda _client: persistence,
            get_http_client=lambda: object(),
            should_persist_rel_path=lambda path: path == normalized,
            thumbnail_response=thumbnail_response,
        )
    )

    response = client.get(f"/api/project/thumbnail/{normalized}")

    assert response.status_code == 200
    assert persistence.calls == [(tmp_path, normalized)]
    assert thumbnail_calls == [(tmp_path / ".cache" / "supabase_mirror", normalized)]


def test_project_scoped_file_route_uses_asserted_project(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    file_calls: list[tuple[Path, str]] = []
    asserted_ids: list[str] = []

    async def ensure_default_project_dir() -> Path:
        raise AssertionError("scoped route should not resolve the default project")

    async def project_file_response(path: Path, requested_path: str) -> JSONResponse:
        file_calls.append((path, requested_path))
        return JSONResponse({"scoped": True})

    client = _client_for(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            assert_project=lambda project_id: asserted_ids.append(project_id) or project_dir,
            set_project_context=lambda _path: "token",
            reset_project_context=lambda _token: None,
            project_file_response=project_file_response,
            get_assets_persistence=lambda _client: None,
            get_http_client=lambda: None,
            should_persist_rel_path=lambda _path: False,
            thumbnail_response=lambda *_args, **_kwargs: JSONResponse({"unexpected": True}),
        )
    )

    response = client.get("/api/projects/project-a/file/frames/f_001.png")

    assert response.status_code == 200
    assert response.json() == {"scoped": True}
    assert asserted_ids == ["project-a"]
    assert file_calls == [(project_dir, "frames/f_001.png")]


def test_project_scoped_thumbnail_route_uses_asserted_project(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    (project_dir / "frames").mkdir(parents=True)
    (project_dir / "frames" / "f_001.png").write_bytes(b"png")
    thumbnail_calls: list[tuple[Path, str]] = []

    async def ensure_default_project_dir() -> Path:
        raise AssertionError("scoped route should not resolve the default project")

    def thumbnail_response(path: Path, rel_path: str, **_kwargs: Any) -> JSONResponse:
        thumbnail_calls.append((path, rel_path))
        return JSONResponse({"thumbnail": True})

    client = _client_for(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            assert_project=lambda _project_id: project_dir,
            set_project_context=lambda _path: "token",
            reset_project_context=lambda _token: None,
            project_file_response=lambda _dir, _path: None,
            get_assets_persistence=lambda _client: None,
            get_http_client=lambda: None,
            should_persist_rel_path=lambda _path: False,
            thumbnail_response=thumbnail_response,
        )
    )

    response = client.get("/api/projects/project-a/thumbnail/frames/f_001.png")

    assert response.status_code == 200
    assert response.json() == {"thumbnail": True}
    assert thumbnail_calls == [(project_dir, "frames/f_001.png")]


def test_project_thumbnail_redirects_to_matched_supabase_transform(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    persistence = _FakeTransformPersistence()
    client = _client_for(
        ProjectFileRouteDependencies(
            ensure_default_project_dir=lambda: None,
            assert_project=lambda _project_id: project_dir,
            set_project_context=lambda _path: "token",
            reset_project_context=lambda _token: None,
            project_file_response=lambda _dir, _path: None,
            get_assets_persistence=lambda _client: persistence,
            get_http_client=lambda: object(),
            should_persist_rel_path=lambda _path: True,
            thumbnail_response=lambda *_args, **_kwargs: JSONResponse({"unexpected": True}),
        )
    )

    response = client.get(
        "/api/projects/project-a/thumbnail/frames/f_001.png?w=200&h=113&fit=cover&format=webp&q=82",
        follow_redirects=False,
    )

    assert response.status_code == 307
    assert response.headers["location"].startswith("https://supabase.example/")
    assert persistence.sign_calls == [
        (
            "project-assets",
            "project-a/frames/f_001.png",
            {"width": 200, "height": 113, "resize": "cover", "quality": 82, "output_format": "webp"},
        )
    ]
