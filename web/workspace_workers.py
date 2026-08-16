"""Queue workers attached to a gateway workspace snapshot.

The sidecar already injects this list after ``build_workspace_snapshot``.
Production Studio talks to the gateway, which previously returned the
snapshot's hardcoded empty ``workers`` array. The ProgressButton then
never saw the failed ``frame_generation`` row, so it stayed disabled on
"waiting to start" while the directory card already said Needs attention.
"""

from __future__ import annotations

import logging
from typing import Any

LOGGER = logging.getLogger("morpheuswire-gateway")


def _failed_items_from_row(row: dict[str, Any]) -> list[dict[str, Any]]:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    candidates = (
        payload.get("failedItems"),
        payload.get("failed_items"),
        (row.get("result") or {}).get("failed") if isinstance(row.get("result"), dict) else None,
    )
    for value in candidates:
        if not isinstance(value, list):
            continue
        items: list[dict[str, Any]] = []
        for entry in value:
            if isinstance(entry, dict):
                item_id = str(entry.get("id") or entry.get("cid") or "").strip()
                if not item_id:
                    continue
                items.append(
                    {
                        "id": item_id,
                        "kind": str(entry.get("kind") or "media").strip() or "media",
                        "status": str(entry.get("status") or "failed").strip() or "failed",
                        "errorType": str(
                            entry.get("errorType")
                            or entry.get("error")
                            or entry.get("detail")
                            or "render failed"
                        ).strip()[:240],
                    }
                )
            else:
                item_id = str(entry or "").strip()
                if item_id:
                    items.append(
                        {
                            "id": item_id,
                            "kind": "media",
                            "status": "failed",
                            "errorType": "render failed",
                        }
                    )
        if items:
            return items
    return []


async def workspace_queue_workers(
    project_id: str,
    *,
    http_client: Any | None = None,
) -> list[dict[str, Any]]:
    """Return Studio worker payloads for every durable queue row.

    Origin filtering is a claim-isolation rule, not a display rule: the
    operator must see a terminal error even if the row's worker_origin
    does not match this process.

    Failed media ids are promoted to ``retryTargets``. The retry endpoint may
    still enqueue the stage operation as one job, but the media workflow itself
    is expected-vs-durable and prices/renders only missing or stale units. This
    field tells Studio exactly what the recovery is about instead of presenting
    a 56-frame stage as one opaque failure.
    """
    if not str(project_id or "").strip():
        return []
    try:
        from persistence import get_pipeline_jobs_persistence
        from web.sidecar_pipeline_jobs import default_job_name, pipeline_job_status_from_row
        from web.sidecar_worker_payloads import (
            filter_superseded_pipeline_error_rows,
            supabase_job_to_worker_payload,
        )
    except Exception:  # noqa: BLE001 - workspace must still open
        LOGGER.warning("workspace_queue_workers_import_failed", exc_info=True)
        return []

    persistence = (
        get_pipeline_jobs_persistence(http_client)
        if http_client is not None
        else get_pipeline_jobs_persistence()
    )
    if persistence is None:
        return []
    try:
        rows = await persistence.list_pipeline_jobs(project_id, include_terminal=True)
    except Exception:  # noqa: BLE001 - status decoration must not fail open
        LOGGER.warning(
            "workspace_queue_workers_list_failed project_id=%s",
            project_id,
            exc_info=True,
        )
        return []
    if not isinstance(rows, list):
        return []
    rows = filter_superseded_pipeline_error_rows(rows)
    workers: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            worker = supabase_job_to_worker_payload(
                row,
                queue_position=None,
                default_job_name=default_job_name,
                pipeline_job_status_from_row=pipeline_job_status_from_row,
                job_sub_progress=lambda *_args, **_kwargs: None,
            )
            failed_items = _failed_items_from_row(row)
            if failed_items:
                worker["failedItems"] = failed_items
                worker["retryTargets"] = list(
                    dict.fromkeys(item["id"] for item in failed_items if item.get("id"))
                )
                worker["failedCount"] = max(
                    int(worker.get("failedCount") or 0), len(failed_items)
                )
            workers.append(worker)
        except Exception:  # noqa: BLE001 - one bad row must not hide the rest
            LOGGER.warning(
                "workspace_queue_workers_row_failed project_id=%s",
                project_id,
                exc_info=True,
            )
    return workers
