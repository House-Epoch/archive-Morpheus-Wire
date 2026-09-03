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
