"""Layer-neutral discovery of Story Atom project files.

The persistence layer needs to locate the durable Story Atom graph without
importing the pipeline layer.  Keeping the filesystem selection rule here also
lets graph editing and hydration agree on the exact file they mean.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from core.windows_path import path_for_io, path_is_dir, path_is_file, path_stat


# Morpheus names a project's scope one way; Story Atom names its scoped export another
# (``film`` is written as ``project_graph.feature-length.json``).
WIRE_SCOPE_TO_STORYATOM: dict[str, str] = {
    "film": "feature-length",
    "short_story": "short-film",
    "comic": "comic",
    "trailer": "trailer",
    "music_video": "short-film",
}
_SANDBOX_MARKER = ".morpheuswire_storyatom_project_id.json"


def _safe_scope(scope: object) -> str | None:
    value = str(scope or "").strip().lower()
    return value if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) else None


def export_scopes(scope: object) -> list[str]:
    """The tokens a scoped export may carry for this scope, Story Atom's own first."""
    token = _safe_scope(scope)
    if not token:
        return []
    return list(dict.fromkeys([WIRE_SCOPE_TO_STORYATOM.get(token, token), token]))


def _active_scope(project_dir: Path | str) -> str | None:
    """Return a safe media-scope token from the Morpheus project manifest."""
    try:
        manifest = json.loads((Path(project_dir) / "project.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return _safe_scope(manifest.get("scope"))


def _marked_sandbox(root: Path) -> Path | None:
    """The sandbox the launcher recorded for this project, when it holds a graph or a store."""
    try:
        marker = json.loads((root / _SANDBOX_MARKER).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    name = str(marker.get("projectId") or "") if isinstance(marker, dict) else ""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name):
        return None
    child = root / name
    try:
        if path_is_dir(child) and (path_is_dir(child / "graph") or path_is_file(child / "store.db")):
            return child
    except OSError:
        return None
    return None


def find_story_atom_sandbox(project_dir: Path | str) -> Path | None:
    """Return the newest readable Story Atom sandbox for a Morpheus project."""
    root = Path(project_dir) / "story_atom"
    try:
        if not path_is_dir(root):
            return None
    except OSError:
        return None
    # The run's own sandbox, named by the launcher. Newest-by-mtime alone picks the director's seed
    # outline, which is rewritten after the run and so looks newer than the finished export.
    marked = _marked_sandbox(root)
    if marked is not None:
        return marked

    def stamp(child: Path) -> float:
        graph = child / "graph"
        newest = 0.0
        for name in (
            "project_graph.json",
            "generation_packages.json",
            "outline_package.json",
            "scripts_package.json",
        ):
            path = graph / name
            try:
                if path_is_file(path):
                    newest = max(newest, path_stat(path).st_mtime)
            except OSError:
                continue
        try:
            scoped_graphs = list(path_for_io(graph).glob("project_graph.*.json"))
        except OSError:
            scoped_graphs = []
        for path in scoped_graphs:
            try:
                newest = max(newest, path_stat(path).st_mtime)
            except OSError:
                continue
        store_path = child / "store.db"
        try:
            if path_is_file(store_path):
                newest = max(newest, path_stat(store_path).st_mtime)
        except OSError:
            pass
        try:
            graph_is_dir = path_is_dir(graph)
        except OSError:
            graph_is_dir = False
        if graph_is_dir:
            try:
                package_paths = list(
                    path_for_io(graph).glob("generation_packages*.json")
                )
            except OSError:
                package_paths = []
            for path in package_paths:
                try:
                    newest = max(newest, path_stat(path).st_mtime)
                except OSError:
                    continue
        return newest

    try:
        children = list(root.iterdir())
    except OSError:
        return None
    candidates: list[tuple[float, Path]] = []
    for child in children:
        try:
            if not path_is_dir(child):
                continue
        except OSError:
            continue
        modified = stamp(child)
        if modified > 0:
            candidates.append((modified, child))
    if not candidates:
        dir_children = [c for c in children if path_is_dir(c)]
        if dir_children:
            return dir_children[-1]
        return None
    return max(candidates, key=lambda candidate: candidate[0])[1]


def resolve_story_atom_graph_path(project_dir: Path | str) -> Path | None:
    """Return the graph file consumed by Story Atom-native readers.

    Prefer a package carrying ``image_`` leaves, otherwise use the first
    readable non-empty project graph.  This mirrors the historical selection
    rule while making it available to lower layers without an upward import.
    """
    candidates: list[Path] = []
    sandbox = find_story_atom_sandbox(project_dir)
    if sandbox is not None:
        graph_dir = sandbox / "graph"
        for scope in export_scopes(_active_scope(project_dir)):
            scoped = graph_dir / f"project_graph.{scope}.json"
            if path_is_file(scoped):
                try:
                    payload = json.loads(scoped.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    payload = None
                if isinstance(payload, dict) and payload.get("nodes"):
                    return scoped
        candidates.append(graph_dir / "project_graph.json")
        candidates.extend(sorted(graph_dir.glob("project_graph.*.json")))

    # Canonical project root graph
    canonical_graph = Path(project_dir) / "graph" / "project_graph.json"
    if canonical_graph not in candidates:
        candidates.append(canonical_graph)

    fallback: Path | None = None
    for path in candidates:
        if not path_is_file(path):
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or not payload.get("nodes"):
            continue
        if any(
            str(node.get("cid") or "").startswith("image_")
            for node in payload["nodes"]
            if isinstance(node, dict)
        ):
            return path
        if fallback is None:
            fallback = path
    return fallback


__all__ = ["find_story_atom_sandbox", "resolve_story_atom_graph_path"]
