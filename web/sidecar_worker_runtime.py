"""Runtime adapter for sidecar worker payload and job sync wiring."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web import sidecar_job_sync as _job_sync
from web import sidecar_worker_payloads as _worker_payloads


@dataclass(frozen=True)
class SidecarWorkerRuntime:
    ui_pipeline_jobs: dict[str, dict[str, Any]]
    scheduled_job_sync_tasks: set[asyncio.Task[Any]]
    current_project_id: Callable[[], str]
    queue_execution_enabled: Callable[[], bool]
    get_pipeline_jobs_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    queue_job_matches_current_worker_origin: Callable[[dict[str, Any]], bool]
    current_worker_queue_capacity: Callable[[Any], Awaitable[int]]
    default_job_name: Callable[[str, int], str]
    pipeline_job_status_from_row: Callable[[dict[str, Any] | None], dict[str, Any] | None]
    job_sub_progress: Callable[..., dict[str, Any] | None]
    log_exception: Callable[..., None]
    pipeline_jobs_table: str
    assert_project: Callable[[str], Path]
    current_request_user_ctx: Callable[[], dict[str, str]]
    current_correlation_id: Callable[[], str]
    resolve_worker_origin: Callable[[], str]
    service_build_revision: Callable[[], str]

    def local_project_workers_payload(self) -> list[dict[str, Any]]:
        return _worker_payloads.local_project_workers_payload(
            self.ui_pipeline_jobs,
            self.current_project_id(),
        )

    def supabase_job_to_worker_payload(
        self,
        row: dict[str, Any],
        *,
        queue_position: int | None = None,
    ) -> dict[str, Any]:
        payload = _worker_payloads.supabase_job_to_worker_payload(
            row,
            queue_position=queue_position,
            default_job_name=self.default_job_name,
            pipeline_job_status_from_row=self.pipeline_job_status_from_row,
            job_sub_progress=self.job_sub_progress,
        )
        row_payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        expected_revision = str(
            row.get("expected_authoring_revision")
            or row_payload.get("expected_authoring_revision")
            or row_payload.get("expectedAuthoringRevision")
            or ""
        ).strip()
        retry_revision = str(
            row.get("retry_scope_revision")
            or row_payload.get("retry_scope_revision")
            or row_payload.get("retryScopeRevision")
            or ""
        ).strip()
        payload["expectedAuthoringRevision"] = expected_revision or None
        payload["retryTargetsRevision"] = retry_revision or None
        return payload

    async def project_workers_payload_async(
        self,
        project_id: str,
        *,
        local_project_workers_payload: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> list[dict[str, Any]]:
        workers = await _worker_payloads.project_workers_payload_async(
            project_id,
            deps=_worker_payloads.ProjectWorkerPayloadDependencies(
                local_project_workers_payload=local_project_workers_payload or self.local_project_workers_payload,
                queue_execution_enabled=self.queue_execution_enabled,
                get_pipeline_jobs_persistence=lambda: self.get_pipeline_jobs_persistence(self.get_http_client()),
                queue_job_matches_current_worker_origin=self.queue_job_matches_current_worker_origin,
                current_worker_queue_capacity=self.current_worker_queue_capacity,
                supabase_job_to_worker_payload=self.supabase_job_to_worker_payload,
                log_exception=self.log_exception,
                pipeline_jobs_table=self.pipeline_jobs_table,
            ),
        )
        fence: dict[str, Any] | None = None
        persistence = self.get_pipeline_jobs_persistence(self.get_http_client())
        get_fence = getattr(persistence, "get_project_execution_fence", None)
        if callable(get_fence):
            try:
                candidate = await get_fence(project_id)
                if isinstance(candidate, dict) and candidate.get("status") == "held":
                    fence = candidate
            except Exception:  # noqa: BLE001 - worker list remains available
                fence = None

        for worker in workers:
            if fence is None:
                continue
            owner_job_key = str(fence.get("owner_job_key") or "").strip()
            worker_id = str(worker.get("id") or worker.get("jobKey") or "").strip()
            worker["projectFenceExpiresAt"] = fence.get("expires_at")
            if (
                str(worker.get("status") or "").strip().lower() == "queued"
                and owner_job_key
                and owner_job_key != worker_id
            ):
                worker["blockedByJobKey"] = owner_job_key
                worker["waitReason"] = "project_fence"
                worker["message"] = (
                    f"Waiting for {owner_job_key.replace('_', ' ')} to finish in this project."
                )

        # Gateway workspaces and sidecar `/workers` responses use the same
        # expected-vs-current comparison and the same typed execution overlay.
        # Run it after fence projection so a sibling waiting on the project
        # lease stays blocked even if its queued revision is also stale.
        from web.workspace_workers import overlay_project_worker_revisions

        # The overlay reads Story Atom's authority (gate facts, packaged
        # manifests) from disk. This payload is rebuilt on every websocket
        # tick and /workers poll; on the loop it was a ~1 s
        # `blocking_call_on_loop` stall under `project_ws._run` on 2026-09-04
        # (AGENTS.md rule 7). `to_thread` copies the request context.
        project_dir = self.assert_project(project_id)
        await asyncio.to_thread(overlay_project_worker_revisions, workers, project_dir)
        return workers

    async def sync_job_state_to_supabase(self, job: dict[str, Any]) -> None:
        await _job_sync.sync_job_state_to_supabase(
            job,
            deps=_job_sync.JobSyncDependencies(
                persistence=self.get_pipeline_jobs_persistence(self.get_http_client()),
                current_project_id=self.current_project_id,
                assert_project=self.assert_project,
                current_request_user_ctx=self.current_request_user_ctx,
                current_correlation_id=self.current_correlation_id,
                resolve_worker_origin=self.resolve_worker_origin,
                service_build_revision=self.service_build_revision,
                log_exception=self.log_exception,
            ),
        )

    def schedule_job_sync(self, job: dict[str, Any]) -> None:
        _job_sync.schedule_job_sync(
            job,
            task_set=self.scheduled_job_sync_tasks,
            sync_job_state_to_supabase=self.sync_job_state_to_supabase,
        )
