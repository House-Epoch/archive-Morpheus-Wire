from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from persistence.projects import Projects

MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE = "morpheuswire_project_graph_snapshots"
MORPHEUSWIRE_GRAPH_OPS_TABLE = "morpheuswire_project_graph_ops"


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
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            return None
        _lift_world_lock_pre_persist(project_dir)
        raw = graph_path.read_text(encoding="utf-8")
        try:
            graph_payload = _strip_null_bytes(json.loads(raw))
        except Exception:  # noqa: bare-except-ok
            graph_payload = {}
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        payload = {
            "project_id": project_dir.name,
            "snapshot_kind": "current",
            "graph": graph_payload,
            "graph_checksum": digest,
            "metadata": {
                "reason": reason,
                "sourcePath": graph_path.relative_to(project_dir).as_posix(),
            },
            "updated_at": _utc_now(),
        }
        # Skip the write when this process already pushed a byte-identical
        # graph. The `current` snapshot row holds the entire narrative graph
        # (a multi-MB JSONB), and a single `sync_project_tree` pass asks for
        # the same snapshot two-to-three times back-to-back (`project_ensure`
        # -> `tree_sync` -> storage-pointer patch) on top of a periodic
        # re-sync that usually has nothing new to write. Rewriting the full
        # TOASTed blob each time is what drives the row past Postgres'
        # `statement_timeout` (error 57014) and bloats the table — which then
        # times out the hydrate read too. The cache is per-process and only
        # set after a confirmed write, so the DB provably already holds any
        # checksum we skip. Cross-process last-writer-wins on the shared
        # `current` row is unchanged.
        cache = getattr(self, "_graph_snapshot_checksum_cache", None)
        if cache is None:
            cache = {}
            self._graph_snapshot_checksum_cache = cache
        # Key on the actual snapshot_kind we're writing (only "current"
        # exists today) so the cache stays correct if other kinds appear.
        cache_key = (payload["project_id"], payload["snapshot_kind"])
        if cache.get(cache_key) == digest:
            return payload
        # No caller consumes the returned row, so skip the read-back
        # (`return_representation=False`) to keep the heavy `graph` blob out
        # of the response and shorten the statement's lock hold.
        await self.upsert_rows(
            MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
            payload,
            on_conflict="project_id,snapshot_kind",
            return_representation=False,
        )
        cache[cache_key] = digest
        return payload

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
    "_lift_world_lock_pre_persist",
    "_strip_null_bytes",
]
