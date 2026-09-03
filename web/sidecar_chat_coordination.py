from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CHAT_COORDINATION_FILES = (
    "project_manifest.json",
    "graph/production_state.json",
    "logs/ui_workspace_state.json",
)


def chat_coordination_rel_paths(project_dir: Path) -> tuple[str, ...]:
    """Fixed coordination files plus the Story Atom graph the chat may edit.

    The graph lives inside the sandbox Story Atom minted, so its relative path
    is discovered per project rather than hard-coded.
    """
    rel_paths = list(CHAT_COORDINATION_FILES)
    try:
        from pipeline.storyatom.graph_edit import resolve_project_graph_path

        graph_path = resolve_project_graph_path(project_dir)
    except Exception:  # noqa: BLE001 - coordination is best-effort
        graph_path = None
    if graph_path is not None:
        try:
            rel_paths.append(graph_path.relative_to(project_dir).as_posix())
        except ValueError:
            pass
    return tuple(rel_paths)


@dataclass(frozen=True)
class ChatCoordinationDependencies:
    get_graph_snapshots_persistence: Callable[[Any], Any]
    http_client: Any
    sync_project_asset_if_needed: Callable[[Path, str], Awaitable[Any]]
    log_exception: Callable[..., None]


def coordination_file_signature(
    project_dir: Path,
    *,
    rel_paths: tuple[str, ...] | None = None,
) -> dict[str, tuple[int, int] | None]:
    signature: dict[str, tuple[int, int] | None] = {}
    for rel_path in rel_paths if rel_paths is not None else chat_coordination_rel_paths(project_dir):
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
    """Flush Story Atom graph / manifest edits before the client rehydrates."""
    after_signature = coordination_file_signature(project_dir)
    changed = [
        rel_path
        for rel_path, signature in after_signature.items()
        if signature is not None and signature != before_signature.get(rel_path)
    ]
    if not changed:
        return

    for rel_path in changed:
        await deps.sync_project_asset_if_needed(project_dir, rel_path)
