from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from web.sidecar_chat_coordination import (
    ChatCoordinationDependencies,
    coordination_file_signature,
    sync_changed_chat_coordination_files,
)


class FakeGraphSnapshotsPersistence:
    def __init__(self) -> None:
        self.upserts: list[tuple[Path, str]] = []

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> None:
        self.upserts.append((project_dir, reason))


def test_coordination_file_signature_tracks_existing_and_missing_files(tmp_path: Path) -> None:
    graph_path = tmp_path / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text("{}", encoding="utf-8")

    signature = coordination_file_signature(tmp_path)

    assert signature["graph/narrative_graph.json"] is not None
    assert signature["project_manifest.json"] is None
    assert signature["logs/ui_workspace_state.json"] is None


def test_sync_changed_chat_coordination_files_upserts_graph_and_assets(tmp_path: Path) -> None:
    persistence = FakeGraphSnapshotsPersistence()
    synced: list[tuple[Path, str]] = []
    logged: list[tuple[Any, ...]] = []

    before = coordination_file_signature(tmp_path)
    graph_path = tmp_path / "graph" / "narrative_graph.json"
    manifest_path = tmp_path / "project_manifest.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text("{}", encoding="utf-8")
    manifest_path.write_text("{}", encoding="utf-8")

    async def sync_project_asset(project_dir: Path, rel_path: str) -> None:
        synced.append((project_dir, rel_path))

    deps = ChatCoordinationDependencies(
        get_graph_snapshots_persistence=lambda _client: persistence,
        http_client=object(),
        sync_project_asset_if_needed=sync_project_asset,
        log_exception=lambda *args, **kwargs: logged.append(args),
    )

    asyncio.run(sync_changed_chat_coordination_files(tmp_path, before, deps=deps))

    assert persistence.upserts == [(tmp_path, "morpheus_chat_edit")]
    assert synced == [
        (tmp_path, "graph/narrative_graph.json"),
        (tmp_path, "project_manifest.json"),
    ]
    assert logged == []


def test_sync_changed_chat_coordination_files_noops_without_changes(tmp_path: Path) -> None:
    before = coordination_file_signature(tmp_path)
    calls: list[str] = []

    async def sync_project_asset(_project_dir: Path, _rel_path: str) -> None:
        calls.append("sync")

    deps = ChatCoordinationDependencies(
        get_graph_snapshots_persistence=lambda _client: calls.append("persistence"),
        http_client=object(),
        sync_project_asset_if_needed=sync_project_asset,
        log_exception=lambda *args, **kwargs: calls.append("log"),
    )

    asyncio.run(sync_changed_chat_coordination_files(tmp_path, before, deps=deps))

    assert calls == []
