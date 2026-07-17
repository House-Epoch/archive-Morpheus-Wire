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
        # Skip the expensive full-blob rewrite only when the row already
        # holds this exact graph. The `current` snapshot row stores the whole
        # narrative graph (a multi-MB JSONB), and a single `sync_project_tree`
        # pass asks for the same snapshot two-to-three times back-to-back
        # (`project_ensure` -> `tree_sync` -> storage-pointer patch) on top of
        # a periodic re-sync that usually has nothing new to write. Rewriting
        # the full TOASTed blob each time is what drove the row past Postgres'
        # `statement_timeout` (error 57014) and bloated the table.
        #
        # We confirm against the DB rather than trusting a process-local memory
        # of past writes: the persistence client is a process-wide singleton
        # and both the worker and web paths write the shared `current` row, so
        # a memory-only guard could skip re-publishing after another pod
        # overwrote the row — silently dropping this process's graph and
        # breaking last-writer-wins. The probe reads only `graph_checksum` (a
        # small indexed column), so it does NOT detoast the multi-MB `graph`
        # blob; it's cheap even when the table is bloated. If the stored
        # checksum differs (someone else wrote, or nothing is stored yet) we
        # still upsert, so last-writer-wins is preserved.
        try:
            existing = await self.select_rows(
                MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
                filters={
                    "project_id": f"eq.{payload['project_id']}",
                    "snapshot_kind": f"eq.{payload['snapshot_kind']}",
                    "limit": "1",
                },
                columns="graph_checksum",
            )
        except Exception:  # noqa: bare-except-ok - probe is best-effort
            # Never let the optimization suppress a write on uncertainty: if
            # the checksum probe fails, fall through and upsert as before.
            existing = []
        if existing and existing[0].get("graph_checksum") == digest:
            return payload
        # Parent row is required: morpheuswire_project_graph_snapshots.project_id
        # FKs morpheuswire_projects(id). Studio-created projects historically
        # lived only in user_projects when the admin-mirror skip-for-solo path
        # ran, so snapshot upserts 409'd (FK 23503). ensure_project is
        # idempotent and does not re-enter this method (include_graph_snapshot
        # stays False).
        await self.ensure_project(project_dir, include_graph_snapshot=False)
        # No caller consumes the returned row, so skip the read-back
        # (`return_representation=False`) to keep the heavy `graph` blob out
        # of the response and shorten the statement's lock hold.
        #
        # Residual statement timeouts (Postgres 57014 surfaced as HTTP 500,
        # observed live 2026-07-02 with `attempts: 1`) are now retried with
        # exponential backoff inside SupabaseClient._request — 5xx statuses
        # and 57014-in-body are both retryable there.
        await self.upsert_rows(
            MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
            payload,
            on_conflict="project_id,snapshot_kind",
            return_representation=False,
        )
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
