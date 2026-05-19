from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.static import mount_static_web


def _client_for(dist_dir: Path) -> TestClient:
    app = FastAPI()
    mounted = mount_static_web(app, dist_dir)
    assert mounted is True
    return TestClient(app)


def test_static_web_mount_serves_assets_files_and_spa_fallback(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<main>Morpheus</main>", encoding="utf-8")
    (dist / "robots.txt").write_text("User-agent: *", encoding="utf-8")
    (assets / "app.js").write_text("console.log('ok')", encoding="utf-8")
    client = _client_for(dist)

    root_response = client.get("/")
    file_response = client.get("/robots.txt")
    asset_response = client.get("/assets/app.js")
    fallback_response = client.get("/projects/project-a")

    assert root_response.status_code == 200
    assert "<main>Morpheus</main>" in root_response.text
    assert file_response.text == "User-agent: *"
    assert asset_response.text == "console.log('ok')"
    assert "<main>Morpheus</main>" in fallback_response.text


def test_static_web_fallback_does_not_swallow_api_internal_ws_or_health(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<main>Morpheus</main>", encoding="utf-8")
    client = _client_for(dist)

    assert client.get("/api/projects").status_code == 404
    assert client.get("/internal/generate-frame").status_code == 404
    assert client.get("/ws/projects/project-a").status_code == 404
    assert client.get("/health").status_code == 404


def test_static_web_mount_noops_without_dist_dir(tmp_path: Path) -> None:
    app = FastAPI()

    mounted = mount_static_web(app, tmp_path / "missing-dist")

    assert mounted is False
