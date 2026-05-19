"""Supabase job-state sync helpers for the sidecar app."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class JobSyncDependencies:
    persistence: Any
    current_project_id: Callable[[], str]
    assert_project: Callable[[str], Path]
    current_request_user_ctx: Callable[[], dict[str, str]]
    current_correlation_id: Callable[[], str]
    resolve_worker_origin: Callable[[], str]
    service_build_revision: Callable[[], str]
    log_exception: Callable[..., None]


def _optional_phase(value: Any) -> int | None:
    parsed = int(value or 0)
    return parsed or None


def _project_id_for_log(job: dict[str, Any], deps: JobSyncDependencies) -> str:
    return str(job.get("projectId") or deps.current_project_id())


async def sync_job_state_to_supabase(
    job: dict[str, Any],
    *,
    deps: JobSyncDependencies,
) -> None:
    persistence = deps.persistence
    if persistence is None:
        return

    try:
        project_id = str(job.get("projectId") or deps.current_project_id())
        project_dir = deps.assert_project(project_id)
        await persistence.ensure_project(project_dir)

        ctx_user = deps.current_request_user_ctx() or {}
        owner_user_id = (
            str(job.get("ownerUserId") or "").strip()
            or ctx_user.get("id")
            or ""
        ) or None
        owner_email = (
            str(job.get("ownerEmail") or "").strip()
            or ctx_user.get("email")
            or ""
        ) or None

        await persistence.update_pipeline_job(
            project_id=project_id,
            job_key=str(job.get("id") or ""),
            status=str(job.get("status") or "queued"),
            progress=int(job.get("progress") or 0),
            message=str(job.get("message") or ""),
            active_phase=_optional_phase(job.get("activePhase")),
            target_phase=_optional_phase(job.get("targetPhase")),
            cancel_requested=bool(job.get("cancelRequested")),
            payload={
                "phaseNumbers": list(job.get("phaseNumbers") or []),
                "cancelRequested": bool(job.get("cancelRequested")),
                "correlation_id": str(job.get("correlationId") or deps.current_correlation_id()),
                "worker_origin": deps.resolve_worker_origin(),
                "dispatch_revision": deps.service_build_revision(),
            },
            worker_name=str(job.get("workerName") or ""),
            owner_user_id=owner_user_id,
            owner_email=owner_email,
        )
    except Exception as exc:
        deps.log_exception(
            "SupabasePersistence",
            "job_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=_project_id_for_log(job, deps),
            job_key=str(job.get("id") or ""),
            job_status=str(job.get("status") or ""),
            target_phase=_optional_phase(job.get("targetPhase")),
        )


def schedule_job_sync(
    job: dict[str, Any],
    *,
    task_set: set[asyncio.Task[Any]],
    sync_job_state_to_supabase: Callable[[dict[str, Any]], Awaitable[None]],
) -> asyncio.Task[Any] | None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    task = loop.create_task(sync_job_state_to_supabase(job))
    task_set.add(task)
    task.add_done_callback(task_set.discard)
    return task
