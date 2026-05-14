from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CHAT_COORDINATION_FILES = (
    "graph/narrative_graph.json",
    "project_manifest.json",
    "logs/ui_workspace_state.json",
)


@dataclass(frozen=True)
class ChatCoordinationDependencies:
    get_graph_snapshots_persistence: Callable[[Any], Any]
    http_client: Any
    sync_project_asset_if_needed: Callable[[Path, str], Awaitable[Any]]
    log_exception: Callable[..., None]


def coordination_file_signature(
    project_dir: Path,
    *,
    rel_paths: tuple[str, ...] = CHAT_COORDINATION_FILES,
) -> dict[str, tuple[int, int] | None]:
    signature: dict[str, tuple[int, int] | None] = {}
    for rel_path in rel_paths:
        target = project_dir / rel_path
        try:
            stat = target.stat()
        except OSError:
            signature[rel_path] = None
            continue
        signature[rel_path] = (int(stat.st_mtime_ns), int(stat.st_size))
    return signature


async def sync_changed_chat_coordination_files(
    project_dir: Path,
    before_signature: dict[str, tuple[int, int] | None],
    *,
    deps: ChatCoordinationDependencies,
) -> None:
    """Flush graph/manifest edits before the client rehydrates workspace."""
    after_signature = coordination_file_signature(project_dir)
    changed = [
        rel_path
        for rel_path, signature in after_signature.items()
        if signature is not None and signature != before_signature.get(rel_path)
    ]
    if not changed:
        return

    persistence = deps.get_graph_snapshots_persistence(deps.http_client)
    if persistence is None:
        return

    if "graph/narrative_graph.json" in changed:
        try:
            await persistence.upsert_graph_snapshot(project_dir, reason="morpheus_chat_edit")
        except Exception as exc:
            deps.log_exception(
                "SupabasePersistence",
                "chat_graph_snapshot_sync_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
            )

    for rel_path in changed:
        await deps.sync_project_asset_if_needed(project_dir, rel_path)
