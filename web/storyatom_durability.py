"""Awaited publication boundary for Story Atom graph mutations."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pipeline.storyatom.graph_edit import list_graph_backups, resolve_project_graph_path


async def publish_story_atom_graph_edit(
    project_dir: Path,
    publisher: Callable[[Path, str | Path], Awaitable[Any]],
) -> None:
    graph_path = resolve_project_graph_path(project_dir)
    if graph_path is None or not graph_path.is_file():
        raise FileNotFoundError("active Story Atom graph is missing after mutation")
    targets = [graph_path]
    backups = list_graph_backups(project_dir)
    if backups:
        targets.append(backups[0])
    for target in targets:
        await publisher(project_dir, target.relative_to(project_dir))


__all__ = ["publish_story_atom_graph_edit"]
