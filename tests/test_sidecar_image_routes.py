from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.images import ImageRouteDependencies, create_image_router


def _client_for(
    project_dir: Path,
    *,
    tagged_result: Any = 3,
    fail: bool = False,
    calls: list[tuple[str, Any]] | None = None,
) -> TestClient:
    def tag_all_project_images(received_project_dir: Path) -> Any:
        if calls is not None:
            calls.append(("tag_all", received_project_dir))
        if fail:
            raise RuntimeError("tagging failed")
        return tagged_result

    app = FastAPI()
    app.include_router(
        create_image_router(
            ImageRouteDependencies(
                project_dir=lambda: project_dir,
                tag_all_project_images=tag_all_project_images,
            )
        )
    )
    return TestClient(app)


def test_tag_all_images_route_delegates_to_tagger(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    project_dir = tmp_path / "project-a"
    client = _client_for(project_dir, tagged_result=[2, ["/tmp/a.png", "/tmp/b.png"]], calls=calls)

    response = client.post("/api/images/tag-all")

    assert response.status_code == 200
    assert response.json() == {"success": True, "tagged": [2, ["/tmp/a.png", "/tmp/b.png"]]}
    assert calls == [("tag_all", project_dir)]


def test_tag_all_images_route_maps_tagger_failure_to_500(tmp_path: Path) -> None:
    client = _client_for(tmp_path / "project-a", fail=True)

    response = client.post("/api/images/tag-all")

    assert response.status_code == 500
    assert response.json() == {"detail": "tagging failed"}
