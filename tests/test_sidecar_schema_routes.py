from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.schema import SchemaRouteDependencies, create_schema_router


class _FakeAssets:
    def __init__(self) -> None:
        self.synced: list[tuple[Path, str, Path]] = []

    async def ensure_asset_synced(self, project_dir: Path, rel: str, *, local_path: Path) -> None:
        self.synced.append((project_dir, rel, local_path))


class _FakeGraphSnapshots:
    def __init__(self) -> None:
        self.upserts: list[tuple[Path, str]] = []

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> None:
        self.upserts.append((project_dir, reason))


class _FakePersistence:
    def __init__(self) -> None:
        self.assets = _FakeAssets()
        self.graph_snapshots = _FakeGraphSnapshots()


def _client_for(deps: SchemaRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_schema_router(deps))
    return TestClient(app)


def _deps(
    project_dir: Path,
    *,
    detect_schema_staleness=lambda _path: {"stale": False},
    refresh_schema=lambda _path: {"applied": False},
    persistence: Any | None = None,
    log_events: list[tuple] | None = None,
) -> SchemaRouteDependencies:
    return SchemaRouteDependencies(
        assert_project=lambda project_id: project_dir if project_id == project_dir.name else project_dir,
        detect_schema_staleness=detect_schema_staleness,
        refresh_schema=refresh_schema,
        get_persistence_bundle=lambda _client: persistence,
        get_http_client=lambda: object(),
        log_exception=lambda *args, **kwargs: (log_events or []).append((args, kwargs)),
    )


def test_schema_staleness_route_uses_asserted_project(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    seen: list[Path] = []
    client = _client_for(
        _deps(
            project_dir,
            detect_schema_staleness=lambda path: seen.append(path) or {"stale": True},
        )
    )

    response = client.get("/api/projects/project-a/schema/staleness")

    assert response.status_code == 200
    assert response.json() == {"stale": True}
    assert seen == [project_dir]


def test_schema_refresh_returns_unapplied_result_without_persistence(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    client = _client_for(
        _deps(
            project_dir,
            refresh_schema=lambda path: {"applied": False, "project": path.name},
        )
    )

    response = client.post("/api/projects/project-a/schema/refresh")

    assert response.status_code == 200
    assert response.json() == {"applied": False, "project": "project-a"}


def test_schema_refresh_syncs_graph_manifest_and_snapshot(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    (project_dir / "graph").mkdir(parents=True)
    graph_path = project_dir / "graph" / "narrative_graph.json"
    manifest_path = project_dir / "project_manifest.json"
    graph_path.write_text("{}", encoding="utf-8")
    manifest_path.write_text("{}", encoding="utf-8")
    persistence = _FakePersistence()
    client = _client_for(
        _deps(
            project_dir,
            refresh_schema=lambda _path: {"applied": True},
            persistence=persistence,
        )
    )

    response = client.post("/api/projects/project-a/schema/refresh")

    assert response.status_code == 200
    assert response.json() == {"applied": True}
    assert persistence.assets.synced == [
        (project_dir, "graph/narrative_graph.json", graph_path),
        (project_dir, "project_manifest.json", manifest_path),
    ]
    assert persistence.graph_snapshots.upserts == [
        (project_dir, "schema_refresh_lift")
    ]
