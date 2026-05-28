"""Supabase audit trail for media-tool revisions.

Each displaced head produced by edit / regenerate / extend / mass_edit
optionally appends a row here. The local revision stack at
frames/composed/.revisions/ remains the operational source of truth
(restores, listings, file IO) — this table records per-event provenance
so a user pulling the project on a different machine can recover the
full mutation history.

Writes are best-effort: failures are logged but never block the commit.
Reads are scoped to owner_user_id via the RLS policy created in the
20260525170000_morpheuswire_media_revisions.sql migration.

Implementation note: rather than threading a dedicated MediaRevisionsAudit
domain class through PersistenceBundle (which is frozen+slots and would
fan out to many call sites), this module uses the existing Alpha
persistence client directly. Alpha already exposes Usage's upsert_rows
and select_rows via its MRO; we just call them with the right table name.
"""

from __future__ import annotations

import logging
from typing import Any

from persistence import get_persistence_client


logger = logging.getLogger("persistence.media_revisions_audit")


MEDIA_REVISIONS_TABLE = "morpheuswire_media_revisions"


async def record_revision_event(
    *,
    project_id: str,
    media_id: str,
    head_rel_path: str,
    version_idx: int = 0,
    owner_user_id: str | None = None,
    local_rel_path: str | None = None,
    storage_bucket: str | None = None,
    storage_object_path: str | None = None,
    prompt: str | None = None,
    model: str | None = None,
    prediction_id: str | None = None,
    manifest_commit_id: str | None = None,
    origin: str = "media_tools",
) -> dict[str, Any] | None:
    """Best-effort insert of one revision-displacement event."""
    if not project_id or not media_id:
        return None
    client = get_persistence_client()
    if client is None:
        logger.debug("media_revisions audit skipped: no persistence client")
        return None
    payload: dict[str, Any] = {
        "project_id": project_id,
        "media_id": media_id,
        "head_rel_path": head_rel_path,
        "version_idx": int(version_idx),
        "origin": origin,
    }
    if owner_user_id:
        payload["owner_user_id"] = owner_user_id
    if local_rel_path:
        payload["local_rel_path"] = local_rel_path
    if storage_bucket:
        payload["storage_bucket"] = storage_bucket
    if storage_object_path:
        payload["storage_object_path"] = storage_object_path
    if prompt is not None:
        payload["prompt"] = prompt
    if model:
        payload["model"] = model
    if prediction_id:
        payload["prediction_id"] = prediction_id
    if manifest_commit_id:
        payload["manifest_commit_id"] = manifest_commit_id
    try:
        rows = await client.upsert_rows(
            MEDIA_REVISIONS_TABLE,
            payload,
            on_conflict="id",
        )
        return rows[0] if rows else None
    except Exception as exc:
        logger.warning(
            "media_revisions audit insert failed: project=%s media=%s err=%s",
            project_id, media_id, str(exc)[:300],
        )
        return None


async def list_revision_events(
    project_id: str,
    media_id: str,
    *,
    limit: int = 12,
) -> list[dict[str, Any]]:
    client = get_persistence_client()
    if client is None:
        return []
    try:
        rows = await client.select_rows(
            MEDIA_REVISIONS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "media_id": f"eq.{media_id}",
                "order": "created_at.desc",
                "limit": str(limit),
            },
        )
        return list(rows)
    except Exception as exc:
        logger.warning(
            "media_revisions audit list failed: project=%s media=%s err=%s",
            project_id, media_id, str(exc)[:300],
        )
        return []
