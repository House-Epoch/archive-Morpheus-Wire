from __future__ import annotations

import hashlib
import tempfile
import os
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from persistence.projects import Projects

MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE = "morpheuswire_project_graph_snapshots"
MORPHEUSWIRE_GRAPH_OPS_TABLE = "morpheuswire_project_graph_ops"

LOGGER = logging.getLogger(__name__)

# Reasons that often run on a cold/ephemeral local tree (web select, scaffold
# hydrate). Never let those overwrite a richer remote snapshot with an empty
# shell — live bug 2026-07-23: atom_outline completed then project_ensure
# clobbered the snapshot with a zero-scene graph.
_PROTECT_EMPTY_GRAPH_REASONS = frozenset(
    {
        "project_ensure",
        "tree_sync",
        "tree_sync_storage_pointers",
    }
)


def _strip_null_bytes(obj: Any) -> Any:
    """Recursively remove null bytes from strings in a JSON-serializable structure."""
    if isinstance(obj, str):
        return obj.replace("\x00", "")
    if isinstance(obj, dict):
        return {k: _strip_null_bytes(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_null_bytes(v) for v in obj]
    return obj


def _lift_world_lock_pre_persist(project_dir: Path) -> None:
    """Compatibility no-op for the simplified PromptNode schema."""
    return


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_local_graph_path(project_dir: Path) -> Path | None:
    """Always ``None``: Morpheus keeps no narrative graph file of its own.

    Story Atom projects persist their authored ``project_graph*.json`` package
    and Morpheus ``production_state.json`` through project assets. The v3/v5
    ``narrative_graph*.json`` files were retired on 2026-09-03 (ADR-001).
    """
    return None


def graph_content_score(graph: Any) -> int:
    """Count authored entities so empty shells can be refused as overwrites.

    Higher means more authored content (scenes, cast, locations, props, beats,
    frames). Scaffold graphs score 0.
    """
    if not isinstance(graph, dict):
        return 0
    score = 0
    for key in ("scenes", "cast", "locations", "props", "beats", "frames"):
        value = graph.get(key)
        if isinstance(value, list):
            score += len(value)
        elif isinstance(value, dict):
            score += len(value)
    story = graph.get("story") if isinstance(graph.get("story"), dict) else {}
    if str(story.get("synopsis") or "").strip():
        score += 1
    world = graph.get("world") if isinstance(graph.get("world"), dict) else {}
    if str(world.get("description") or "").strip():
        score += 1
    return score


class GraphSnapshots(Projects):
    async def fetch_graph_snapshot(
        self,
        project_id: str,
        *,
        snapshot_kind: str = "current",
    ) -> dict[str, Any] | None:
        rows = await self.select_rows(
            MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "snapshot_kind": f"eq.{snapshot_kind}",
                "limit": "1",
            },
            columns="project_id,snapshot_kind,graph,graph_checksum,metadata,updated_at",
        )
        return rows[0] if rows else None

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> dict[str, Any] | None:
        """Retired: there is no Morpheus-side graph file to snapshot.

        Story Atom's package and the production state travel as project assets.
        Kept as a no-op so older callers keep working until WP-5 drops the
        ``morpheuswire_project_graph_snapshots`` table.
        """
        return None

    async def record_graph_op(
        self,
        *,
        project_id: str,
        operation: str,
        node_type: str,
        node_id: str,
        actor: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = await self._request(
            "POST",
            f"/rest/v1/{MORPHEUSWIRE_GRAPH_OPS_TABLE}",
            headers=self._headers({"Prefer": "return=representation"}),
            json={
                "project_id": project_id,
                "operation": operation,
                "node_type": node_type,
                "node_id": node_id,
                "actor": actor,
                "payload": payload or {},
                "created_at": _utc_now(),
            },
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else data


__all__ = [
    "GraphSnapshots",
    "MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE",
    "MORPHEUSWIRE_GRAPH_OPS_TABLE",
    "resolve_local_graph_path",
    "_lift_world_lock_pre_persist",
    "_strip_null_bytes",
]
