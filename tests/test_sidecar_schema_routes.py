from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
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
    authorize_video_update_spend=None,
    spawn_video_update_job=None,
) -> SchemaRouteDependencies:
    return SchemaRouteDependencies(
        assert_project=lambda project_id: project_dir if project_id == project_dir.name else project_dir,
        detect_schema_staleness=detect_schema_staleness,
        refresh_schema=refresh_schema,
        get_persistence_bundle=lambda _client: persistence,
        get_http_client=lambda: object(),
        log_exception=lambda *args, **kwargs: (log_events or []).append((args, kwargs)),
        authorize_video_update_spend=authorize_video_update_spend,
        spawn_video_update_job=spawn_video_update_job,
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


def test_video_update_authorizes_before_mutation_and_queues_full_regeneration(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir(parents=True)
    events: list[str] = []

    async def authorize(path: Path) -> None:
        assert path == project_dir
        events.append("authorize")

    def refresh(path: Path) -> dict[str, Any]:
        assert path == project_dir
        events.append("mutate")
        return {
            "applied": True,
            "kind": "video_plan_update",
            "rebill": True,
            "videosInvalidated": 3,
        }

    async def spawn() -> dict[str, Any]:
        events.append("spawn")
        return {"id": "video_generation", "status": "queued", "targetPhase": 6}

    client = _client_for(
        _deps(
            project_dir,
            detect_schema_staleness=lambda _path: {
                "stale": True,
                "kind": "video_plan_update",
                "rebill": True,
            },
            refresh_schema=refresh,
            authorize_video_update_spend=authorize,
            spawn_video_update_job=spawn,
        )
    )

    response = client.post("/api/projects/project-a/schema/refresh")

    assert response.status_code == 200
    payload = response.json()
    assert events == ["authorize", "mutate", "spawn"]
    assert payload["spendAuthorized"] is True
    assert payload["queued"] is True
    assert payload["rebill"] is True
    assert payload["job"]["id"] == "video_generation"


def test_video_update_spend_refusal_happens_before_any_migration_mutation(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir(parents=True)
    events: list[str] = []

    async def refuse(_path: Path) -> None:
        events.append("authorize")
        raise HTTPException(status_code=409, detail="new video spend not authorized")

    def refresh(_path: Path) -> dict[str, Any]:
        events.append("MUTATED")
        return {"applied": True, "kind": "video_plan_update"}

    client = _client_for(
        _deps(
            project_dir,
            detect_schema_staleness=lambda _path: {
                "stale": True,
                "kind": "video_plan_update",
            },
            refresh_schema=refresh,
            authorize_video_update_spend=refuse,
            spawn_video_update_job=lambda: None,
        )
    )

    response = client.post("/api/projects/project-a/schema/refresh")

    assert response.status_code == 409
    assert events == ["authorize"]
    assert "new video spend not authorized" in response.text


def test_in_progress_video_update_can_reauthorize_and_requeue_after_transient_spawn_failure(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir(parents=True)
    events: list[str] = []

    async def authorize(_path: Path) -> None:
        events.append("authorize")

    async def spawn() -> dict[str, Any]:
        events.append("spawn")
        return {"id": "video_generation", "status": "queued", "targetPhase": 6}

    client = _client_for(
        _deps(
            project_dir,
            detect_schema_staleness=lambda _path: {
                "stale": False,
                "inProgress": True,
                "kind": "video_plan_update",
            },
            refresh_schema=lambda _path: {
                "applied": False,
                "kind": "video_plan_update",
                "reason": "already_updated_or_in_progress",
            },
            authorize_video_update_spend=authorize,
            spawn_video_update_job=spawn,
        )
    )

    response = client.post("/api/projects/project-a/schema/refresh")

    assert response.status_code == 200
    assert events == ["authorize", "spawn"]
    assert response.json()["queued"] is True


def test_video_update_does_not_authorize_or_queue_when_refresh_does_not_apply(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir(parents=True)
    events: list[str] = []

    async def authorize(_path: Path) -> None:
        events.append("authorize")

    async def spawn() -> dict[str, Any]:
        events.append("spawn")
        return {"id": "video_generation"}

    client = _client_for(
        _deps(
            project_dir,
            detect_schema_staleness=lambda _path: {
                "stale": False,
                "inProgress": False,
                "kind": "video_plan_update",
            },
            refresh_schema=lambda _path: {
                "applied": False,
                "kind": "video_plan_update",
                "reason": "video_plan_update_failed",
            },
            authorize_video_update_spend=authorize,
            spawn_video_update_job=spawn,
        )
    )

    response = client.post("/api/projects/project-a/schema/refresh")

    assert response.status_code == 200
    assert events == []
    assert response.json()["applied"] is False
    assert "queued" not in response.json()
