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
    """Return the narrative snapshot source for a legacy project.

    Story Atom projects persist their authored ``project_graph*.json`` package
    and Morpheus ``production_state.json`` through project assets/Object
    Storage. A residual narrative-v5 file is migration debris for those
    projects, never an active snapshot source.
    """
    root = Path(project_dir)
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        if find_sandbox_dir(root) is not None:
            return None
    except Exception:  # noqa: BLE001 - legacy projects keep their old path
        pass
    legacy = root / "graph" / "narrative_graph.json"
    if legacy.is_file() and legacy.stat().st_size > 0:
        try:
            legacy_payload = json.loads(legacy.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            legacy_payload = {}
        # GraphStore's schema-v3 mapping is still the active authority for
        # native spatial projects. Its adjacent v5 file is a generated bridge;
        # selecting that bridge and mirroring it back over narrative_graph.json
        # races the prompt materializer and erases frame_order/native acts.
        if int(legacy_payload.get("schema_version") or 0) <= 3:
            return legacy
    for relative in (
        "graph/narrative_graph.v5.json",
        "graph/narrative_graph.json",
    ):
        candidate = root / relative
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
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


def write_local_graph_files(project_dir: Path, graph_payload: dict[str, Any]) -> Path:
    """Atomically write narrative graph mirrors for legacy projects only."""
    from pipeline.storyatom.legacy_v5 import assert_v5_writable

    assert_v5_writable(project_dir, graph_payload)
    graph_dir = Path(project_dir) / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(graph_payload, indent=2, ensure_ascii=False) + "\n"
    # Dual-write the compatibility v5 path for ensemble/legacy projects only.
    v5 = graph_dir / "narrative_graph.v5.json"
    tmp = v5.with_suffix(v5.suffix + ".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(v5)
    # Dual-write legacy path so older readers (snapshot helpers, tree sync
    # special-cases) still see a graph file.
    legacy = graph_dir / "narrative_graph.json"
    tmp_legacy = legacy.with_suffix(legacy.suffix + ".tmp")
    tmp_legacy.write_text(raw, encoding="utf-8")
    tmp_legacy.replace(legacy)
    return v5


def write_legacy_graph_mirror(project_dir: Path, graph_payload: dict[str, Any]) -> Path:
    """Write ONLY the legacy narrative_graph.json mirror.

    upsert_graph_snapshot reads narrative_graph.v5.json and then used
    write_local_graph_files to dual-write, which rewrites the v5 file from the
    payload captured by that earlier read. In the happy path that is a no-op;
    when a render-side _save_graph() os.replace lands between the read and the
    write it silently rolls the canonical file back, discarding whatever stamps
    that save had just persisted.

    The window is small but the callers are not rare: schedule_graph_snapshot_sync
    fires once per rendered item on a daemon thread's event loop, and the worker
    parent's sync_project_tree calls upsert_graph_snapshot from a *different
    process* against the same file. Losing artifact stamps this way is the same
    class of bug as the _save_graph rebind, reached by a different route.

    Never rewrite the file you just read; only mirror it.
    """
    graph_dir = Path(project_dir) / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(graph_payload, indent=2, ensure_ascii=False) + "\n"
    legacy = graph_dir / "narrative_graph.json"
    # Unique temp per writer. A shared "narrative_graph.json.tmp" is written by
    # every thread AND the worker process, so concurrent callers overwrote each
    # other's bytes, or one replace() removed the file another was about to
    # replace -- and upsert_graph_snapshot swallows the resulting OSError.
    descriptor, temporary = tempfile.mkstemp(dir=str(graph_dir), prefix="graph_legacy_", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(raw)
        os.replace(temporary, legacy)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return legacy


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
        graph_path = resolve_local_graph_path(project_dir)
        if graph_path is None:
            return None
        _lift_world_lock_pre_persist(project_dir)
        raw = graph_path.read_text(encoding="utf-8")
        try:
            graph_payload = _strip_null_bytes(json.loads(raw))
        except Exception:  # noqa: bare-except-ok
            graph_payload = {}
        # Keep local dual-write so legacy narrative_graph.json stays in sync
        # with v5 for the rest of the tree-sync path.
        if graph_path.name.endswith(".v5.json") and isinstance(graph_payload, dict):
            try:
                # Mirror to legacy only. Rewriting the v5 source we just read
                # would roll back any concurrent render-side save.
                write_legacy_graph_mirror(project_dir, graph_payload)
                # Re-read the canonical bytes: if a save DID land while we were
                # working, the row must describe the file as it now stands.
                #
                # Reparse, do not just re-checksum. Updating `raw` alone left
                # `graph` and `local_score` describing the EARLIER read, so the
                # snapshot stored an old graph under a new checksum --
                # sync_graph_snapshot_to_local trusts that checksum, so a later
                # hydration would restore the stale graph and drop exactly the
                # artifact stamps this function was changed to protect.
                reread = (project_dir / "graph" / "narrative_graph.v5.json").read_text(
                    encoding="utf-8"
                )
                reparsed = _strip_null_bytes(json.loads(reread))
                if isinstance(reparsed, dict):
                    raw = reread
                    graph_payload = reparsed
            except (OSError, ValueError):
                # Unreadable or mid-write: keep the original payload/raw pair,
                # which are at least consistent with each other.
                pass
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        local_score = graph_content_score(graph_payload)
        payload = {
            "project_id": project_dir.name,
            "snapshot_kind": "current",
            "graph": graph_payload,
            "graph_checksum": digest,
            "metadata": {
                "reason": reason,
                "sourcePath": graph_path.relative_to(project_dir).as_posix(),
                "schemaVersion": graph_payload.get("schema_version")
                if isinstance(graph_payload, dict)
                else None,
                "contentScore": local_score,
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

        # Empty local shells must not clobber a richer remote snapshot when the
        # call site is a cold pod ensure/sync (ephemeral /data, scaffold-only
        # hydrate). Authoritative writers (worker_complete, pipeline saves)
        # still last-writer-wins even when local is empty so intentional resets
        # remain possible via explicit pipeline reasons.
        if local_score == 0 and str(reason or "") in _PROTECT_EMPTY_GRAPH_REASONS:
            try:
                remote_rows = await self.select_rows(
                    MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
                    filters={
                        "project_id": f"eq.{payload['project_id']}",
                        "snapshot_kind": f"eq.{payload['snapshot_kind']}",
                        "limit": "1",
                    },
                    columns="graph,graph_checksum,metadata",
                )
            except Exception:  # noqa: bare-except-ok - fall through to write
                remote_rows = []
            if remote_rows:
                remote_graph = remote_rows[0].get("graph")
                if isinstance(remote_graph, str):
                    try:
                        remote_graph = json.loads(remote_graph)
                    except Exception:  # noqa: bare-except-ok
                        remote_graph = {}
                remote_score = graph_content_score(remote_graph)
                if remote_score > local_score:
                    LOGGER.warning(
                        "graph_snapshot_skip_empty_clobber project_id=%s reason=%s "
                        "local_score=%s remote_score=%s remote_checksum=%s",
                        payload["project_id"],
                        reason,
                        local_score,
                        remote_score,
                        str(remote_rows[0].get("graph_checksum") or "")[:16],
                    )
                    return None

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
    "resolve_local_graph_path",
    "write_local_graph_files",
    "_lift_world_lock_pre_persist",
    "_strip_null_bytes",
]
