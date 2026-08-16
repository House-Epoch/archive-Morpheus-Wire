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


async def workspace_queue_workers(project_id: str) -> list[dict[str, Any]]:
    """Return Studio worker payloads for every durable queue row.

    Origin filtering is a claim-isolation rule, not a display rule: the
    operator must see a terminal error even if the row's worker_origin
    does not match this process.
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

    persistence = get_pipeline_jobs_persistence()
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
            workers.append(
                supabase_job_to_worker_payload(
                    row,
                    queue_position=None,
                    default_job_name=default_job_name,
                    pipeline_job_status_from_row=pipeline_job_status_from_row,
                    job_sub_progress=lambda *_args, **_kwargs: None,
                )
            )
        except Exception:  # noqa: BLE001 - one bad row must not hide the rest
            LOGGER.warning(
                "workspace_queue_workers_row_failed project_id=%s",
                project_id,
                exc_info=True,
            )
    return workers
