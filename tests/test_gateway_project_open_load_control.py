from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import web.gateway_app as gateway


def test_project_directory_reads_are_coalesced_per_owner(monkeypatch) -> None:
    calls = 0

    async def select(
        table: str,
        params: dict[str, str],
        *,
        cache_ttl: float = 0,
    ) -> list[dict[str, Any]]:
        nonlocal calls
        calls += 1
        assert table == "user_projects"
        assert params["owner_user_id"] == "eq.owner_1"
        assert cache_ttl == gateway._PROJECT_ROWS_CACHE_TTL_SECONDS
        await asyncio.sleep(0.02)
        return [{"id": "project_1", "name": "Project One"}]

    monkeypatch.setattr(gateway, "supabase_rest_select", select)
    gateway._project_rows_cache.clear()
    gateway._project_rows_locks.clear()

    async def run() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        first, second = await asyncio.gather(
            gateway.fetch_user_projects_rows("owner_1"),
            gateway.fetch_user_projects_rows("owner_1"),
        )
        return first, second

    first, second = asyncio.run(run())

    assert calls == 1
    assert first == second == [{"id": "project_1", "name": "Project One"}]
    first[0]["name"] = "mutated by caller"
    assert second[0]["name"] == "Project One"


def test_fresh_project_directory_read_bypasses_both_cache_layers(monkeypatch) -> None:
    calls: list[float] = []

    async def select(
        _table: str,
        params: dict[str, str],
        *,
        cache_ttl: float = 0,
    ) -> list[dict[str, Any]]:
        calls.append(cache_ttl)
        assert {
            "skeleton_approved_at",
            "pre_assets_approved_at",
            "references_approved_at",
            "script_approved_at",
            "timeline_approved_at",
            "video_approved_at",
        } <= set(params["select"].split(","))
        return [{"id": "project_1", "script_approved_at": "fresh"}]

    monkeypatch.setattr(gateway, "supabase_rest_select", select)
    gateway._project_rows_cache.clear()
    gateway._project_rows_locks.clear()
    gateway._project_rows_cache["owner_1"] = (
        gateway.time.monotonic(),
        [{"id": "project_1", "script_approved_at": "stale"}],
    )

    rows = asyncio.run(gateway.fetch_user_projects_rows("owner_1", fresh=True))

    assert calls == [0.0]
    assert rows == [{"id": "project_1", "script_approved_at": "fresh"}]


def test_replica_hydrate_concurrent_callers_join_one_task(tmp_path: Path, monkeypatch) -> None:
    calls = 0

    async def hydrate_once(
        project_id: str,
        owner_user_id: str,
        project_dir: Path,
        *,
        force: bool = False,
        asset_kinds: tuple[str, ...] | None = None,
    ) -> None:
        nonlocal calls
        calls += 1
        assert (project_id, owner_user_id, project_dir) == (
            "project_1",
            "owner_1",
            tmp_path,
        )
        assert force is False
        assert asset_kinds is None
        await asyncio.sleep(0.02)

    monkeypatch.setattr(gateway, "_hydrate_project_assets_for_replica_once", hydrate_once)
    gateway._hydrate_tasks.clear()

    async def run() -> None:
        await asyncio.gather(
            gateway._hydrate_project_assets_for_replica("project_1", "owner_1", tmp_path),
            gateway._hydrate_project_assets_for_replica("project_1", "owner_1", tmp_path),
        )

    asyncio.run(run())

    assert calls == 1
    assert gateway._hydrate_tasks == {}
