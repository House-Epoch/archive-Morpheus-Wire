"""Local UI pipeline job lifecycle helpers for the sidecar."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

MarkPipelineInvalidation = Callable[..., None]


async def terminate_job_process(job: dict[str, Any]) -> None:
    proc = job.get("process")
    if proc is None or proc.returncode is not None:
        return
    proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
    finally:
        job["process"] = None


async def cancel_ui_pipeline_job(
    job: dict[str, Any],
    *,
    project_dir: Path,
    ui_pipeline_jobs: dict[str, dict[str, Any]],
    schedule_job_sync: Callable[[dict[str, Any]], None],
    mark_pipeline_invalidation: MarkPipelineInvalidation,
    job_stop_phase_and_approvals: Callable[[dict[str, Any]], tuple[int, tuple[str, ...]] | None],
    log: Callable[..., None],
    reason: str = "Stopped by user",
    invalidate: bool = True,
) -> None:
    job["cancelRequested"] = True
    await terminate_job_process(job)

    task = job.get("task")
    if task is not None and task is not asyncio.current_task() and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            log("UIJob", f"Cancellation cleanup for {job.get('id')} raised {type(exc).__name__}: {exc}")

    stop_state = job_stop_phase_and_approvals(job) if invalidate else None
    if stop_state is not None:
        start_phase, clear_approvals = stop_state
        mark_pipeline_invalidation(
            project_dir,
            start_phase,
            "stopped_by_user",
            source=str(job.get("id") or "ui_stop"),
            subject_type="workflow",
            subject_id=str(job.get("id") or ""),
            clear_approvals=clear_approvals,
        )

    job["status"] = "error"
    job["message"] = reason
    schedule_job_sync(job)
    ui_pipeline_jobs.pop(str(job.get("id") or ""), None)


def running_cancellable_jobs(
    ui_pipeline_jobs: dict[str, dict[str, Any]],
    *,
    job_stop_phase_and_approvals: Callable[[dict[str, Any]], tuple[int, tuple[str, ...]] | None],
) -> list[dict[str, Any]]:
    return [
        job
        for job in ui_pipeline_jobs.values()
        if job.get("status") == "running" and job_stop_phase_and_approvals(job) is not None
    ]


async def clear_invalid_video_generation_state(
    reason: str,
    *,
    project_dir: Path,
    ui_pipeline_jobs: dict[str, dict[str, Any]],
    mark_pipeline_invalidation: MarkPipelineInvalidation,
    mark_timeline_video_dirty: Callable[..., Any],
    log: Callable[..., None],
    source: str,
    preserve_approval: bool = False,
) -> None:
    message = str(reason or "").strip() or "Video generation is blocked by invalid timeline data."
    if preserve_approval:
        mark_pipeline_invalidation(
            project_dir,
            6,
            "video_generation_preflight_failed",
            source=source,
            subject_type="timeline",
            subject_id="",
            clear_approvals=(),
        )
    else:
        await mark_timeline_video_dirty("video_generation_preflight_failed", source=source)

    job = ui_pipeline_jobs.get("video_generation")
    if job is not None:
        await terminate_job_process(job)
        job["status"] = "error"
        job["progress"] = 100
        job["message"] = f"Video Generation blocked: {message}"
    log("UIJob", f"Cleared invalid video generation approval: {message}")
