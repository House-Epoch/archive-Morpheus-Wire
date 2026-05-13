from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.current_project import (
    CurrentProjectRouteDependencies,
    create_current_project_router,
)


class _FakeReconciler:
    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.manifest_path = project_dir / "project_manifest.json"
        self.manifest: dict[str, Any] = {}


def _client_for(deps: CurrentProjectRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_current_project_router(deps))
    return TestClient(app)


def test_current_project_route_returns_reconciler_manifest(tmp_path: Path) -> None:
    manifest = {"projectId": "demo", "frames": [{"frameId": "f_001"}]}
    (tmp_path / "project_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    reconciler = _FakeReconciler(tmp_path)
    context_events: list[tuple[str, Any]] = []

    async def ensure_default_project_dir() -> Path:
        return tmp_path

    client = _client_for(
        CurrentProjectRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            set_project_context=lambda path: context_events.append(("set", path)) or "token",
            reset_project_context=lambda token: context_events.append(("reset", token)),
            get_reconciler=lambda: reconciler,
            load_json=lambda _path, _default: {"unexpected": True},
        )
    )

    response = client.get("/api/project/current")

    assert response.status_code == 200
    assert response.json() == manifest
    assert reconciler.manifest == manifest
    assert context_events == [("set", tmp_path), ("reset", "token")]


def test_current_project_route_falls_back_to_manifest_file(tmp_path: Path) -> None:
    loaded_paths: list[Path] = []

    async def ensure_default_project_dir() -> Path:
        return tmp_path

    def load_json(path: Path, default: Any) -> dict[str, Any]:
        loaded_paths.append(path)
        return {"projectId": "from-file", "default": default}

    client = _client_for(
        CurrentProjectRouteDependencies(
            ensure_default_project_dir=ensure_default_project_dir,
            set_project_context=lambda _path: "token",
            reset_project_context=lambda _token: None,
            get_reconciler=lambda: None,
            load_json=load_json,
        )
    )

    response = client.get("/api/project/current")

    assert response.status_code == 200
    assert response.json() == {"projectId": "from-file", "default": {}}
    assert loaded_paths == [tmp_path / "project_manifest.json"]
