from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_scaffold_refresh import ScaffoldRefreshState, refresh_project_scaffold


class FakeAssetsPersistence:
    def __init__(self, *, hydrate_error: Exception | None = None) -> None:
        self.hydrate_error = hydrate_error
        self.hydrates: list[dict[str, Any]] = []

    async def hydrate_project_tree(
        self,
        project_id: str,
        projects_root: Path,
        *,
        scaffold_only: bool,
        force_refresh: bool,
    ) -> None:
        self.hydrates.append(
            {
                "project_id": project_id,
                "projects_root": projects_root,
                "scaffold_only": scaffold_only,
                "force_refresh": force_refresh,
            }
        )
        if self.hydrate_error is not None:
            raise self.hydrate_error


class FakeLogger:
    def __init__(self) -> None:
        self.warnings: list[dict[str, Any]] = []

    def warning(self, message: str, *args: Any, **kwargs: Any) -> None:
        self.warnings.append({"message": message, "args": args, "kwargs": kwargs})


@pytest.mark.asyncio
async def test_refresh_project_scaffold_skips_local_single_project_without_owner(tmp_path: Path) -> None:
    """Flat layout (project dir directly under projects_root) + no owner id
    is a local run with nothing to refresh from — keep the historical skip."""
    persistence = FakeAssetsPersistence()
    overlays: list[tuple[str, Any, Path]] = []

    await refresh_project_scaffold(
        "project_1",
        state=ScaffoldRefreshState(),
        single_project_dir=tmp_path / "project_1",
        spawn_owner_user_id="",
        projects_root=tmp_path,
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        overlay_asset_index_onto_local_graph=lambda *args: overlays.append(args),
    )

    assert persistence.hydrates == []
    assert overlays == []


@pytest.mark.asyncio
async def test_refresh_project_scaffold_proceeds_for_per_user_layout_without_owner_env(tmp_path: Path) -> None:
    """Hosted spawn whose MORPHEUSWIRE_OWNER_USER_ID env went missing: the
    per-user layout (parent dir is the owner) identifies the hosted case, and
    hydration only needs the parent root — silently skipping left workspace
    reads permanently stale on multi-pod deploys."""
    persistence = FakeAssetsPersistence()
    logger = FakeLogger()
    overlays: list[tuple[str, Any, Path]] = []
    project_dir = tmp_path / "user_1" / "project_1"

    async def overlay(*args: Any) -> None:
        overlays.append(args)

    await refresh_project_scaffold(
        "project_1",
        state=ScaffoldRefreshState(),
        single_project_dir=project_dir,
        spawn_owner_user_id="",
        projects_root=tmp_path,
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        overlay_asset_index_onto_local_graph=overlay,
        logger=logger,
    )

    assert persistence.hydrates == [
        {
            "project_id": "project_1",
            "projects_root": project_dir.parent,
            "scaffold_only": True,
            "force_refresh": True,
        }
    ]
    assert overlays == [("project_1", persistence, project_dir.parent)]
    assert logger.warnings[0]["kwargs"]["extra"]["event"] == "scaffold_refresh_missing_owner"


@pytest.mark.asyncio
async def test_refresh_project_scaffold_hydrates_parent_root_for_hosted_single_project(tmp_path: Path) -> None:
    persistence = FakeAssetsPersistence()
    overlays: list[tuple[str, Any, Path]] = []
    project_dir = tmp_path / "user_1" / "project_1"

    async def overlay(*args: Any) -> None:
        overlays.append(args)

    await refresh_project_scaffold(
        "project_1",
        state=ScaffoldRefreshState(),
        single_project_dir=project_dir,
        spawn_owner_user_id="user_1",
        projects_root=tmp_path / "flat",
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        overlay_asset_index_onto_local_graph=overlay,
    )

    assert persistence.hydrates == [
        {
            "project_id": "project_1",
            "projects_root": project_dir.parent,
            "scaffold_only": True,
            "force_refresh": True,
        }
    ]
    assert overlays == [("project_1", persistence, project_dir.parent)]


@pytest.mark.asyncio
async def test_refresh_project_scaffold_respects_ttl_and_force(tmp_path: Path) -> None:
    persistence = FakeAssetsPersistence()
    state = ScaffoldRefreshState()
    overlays: list[tuple[str, Any, Path]] = []
    clock = {"value": 10.0}

    async def overlay(*args: Any) -> None:
        overlays.append(args)

    kwargs = {
        "state": state,
        "single_project_dir": None,
        "spawn_owner_user_id": None,
        "projects_root": tmp_path,
        "get_assets_persistence": lambda _client: persistence,
        "http_client": object(),
        "overlay_asset_index_onto_local_graph": overlay,
        "ttl_seconds": 3.0,
        "monotonic": lambda: clock["value"],
    }

    await refresh_project_scaffold("project_1", **kwargs)
    await refresh_project_scaffold("project_1", **kwargs)
    await refresh_project_scaffold("project_1", **kwargs, force=True)

    assert len(persistence.hydrates) == 2
    assert len(overlays) == 2


@pytest.mark.asyncio
async def test_refresh_project_scaffold_overlays_after_hydrate_failure(tmp_path: Path) -> None:
    persistence = FakeAssetsPersistence(hydrate_error=RuntimeError("storage unavailable"))
    logger = FakeLogger()
    overlays: list[tuple[str, Any, Path]] = []

    async def overlay(*args: Any) -> None:
        overlays.append(args)

    await refresh_project_scaffold(
        "project_1",
        state=ScaffoldRefreshState(),
        single_project_dir=None,
        spawn_owner_user_id=None,
        projects_root=tmp_path,
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        overlay_asset_index_onto_local_graph=overlay,
        logger=logger,
    )

    assert overlays == [("project_1", persistence, tmp_path)]
    assert logger.warnings[0]["kwargs"]["extra"] == {
        "event": "scaffold_refresh_failed",
        "project_id": "project_1",
    }


@pytest.mark.asyncio
async def test_refresh_project_scaffold_bounds_asset_overlay(tmp_path: Path) -> None:
    persistence = FakeAssetsPersistence()
    logger = FakeLogger()

    async def overlay(*_args: Any) -> None:
        await asyncio.Event().wait()

    await refresh_project_scaffold(
        "project_1",
        state=ScaffoldRefreshState(),
        single_project_dir=None,
        spawn_owner_user_id=None,
        projects_root=tmp_path,
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        overlay_asset_index_onto_local_graph=overlay,
        overlay_timeout_seconds=0.01,
        logger=logger,
    )

    assert logger.warnings[-1]["kwargs"]["extra"] == {
        "event": "asset_index_overlay_timeout",
        "project_id": "project_1",
        "timeout_seconds": 0.01,
    }


@pytest.mark.asyncio
async def test_refresh_ttl_starts_when_refresh_finishes(tmp_path: Path) -> None:
    persistence = FakeAssetsPersistence()
    state = ScaffoldRefreshState()
    clock = {"value": 10.0}

    async def overlay(*_args: Any) -> None:
        clock["value"] = 25.0

    await refresh_project_scaffold(
        "project_1",
        state=state,
        single_project_dir=None,
        spawn_owner_user_id=None,
        projects_root=tmp_path,
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        overlay_asset_index_onto_local_graph=overlay,
        monotonic=lambda: clock["value"],
    )

    assert state.refreshed_at["project_1"] == 25.0


@pytest.mark.asyncio
async def test_web_refresh_fails_closed_and_does_not_cache_cloud_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "web")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role")
    persistence = FakeAssetsPersistence(
        hydrate_error=RuntimeError("storage unavailable")
    )
    state = ScaffoldRefreshState()
    overlays: list[tuple[str, Any, Path]] = []

    async def overlay(*args: Any) -> None:
        overlays.append(args)

    with pytest.raises(RuntimeError, match="storage unavailable"):
        await refresh_project_scaffold(
            "project_1",
            state=state,
            single_project_dir=None,
            spawn_owner_user_id=None,
            projects_root=tmp_path,
            get_assets_persistence=lambda _client: persistence,
            http_client=object(),
            overlay_asset_index_onto_local_graph=overlay,
        )

    assert overlays == []
    assert "project_1" not in state.refreshed_at
