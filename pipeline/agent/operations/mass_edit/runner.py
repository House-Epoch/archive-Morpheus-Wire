"""mass_edit background runner.

Bridges the route layer to run_mass_edit:
1. Creates a pipeline_jobs row (status=queued)
2. Dispatches an asyncio task that resolves the per-project sidecar URL
   via the gateway's RuntimeManager, runs the operation, and writes
   status=running → complete|error with the result attached
3. Returns the job_key immediately so the route can hand it back as 202

v1 progress granularity: queued → running → complete|error. Per-chunk
progress hooks come in a follow-up (would need run_mass_edit to accept
an on_chunk_complete callback).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Any

import httpx

from persistence import get_pipeline_jobs_persistence
from pipeline.llm.xai_client import XAIClient

from .operation import run_mass_edit
from .schema import ChunkResult, MassEditInput, MassEditResult


logger = logging.getLogger("agent.operations.mass_edit.runner")


JOB_KEY_PREFIX = "op:mass_edit:"

# Strong references to in-flight tasks so the GC doesn't drop them.
# asyncio.create_task only holds a weak ref to the coroutine via its loop;
# without this dict, the task can be cancelled if no caller awaits it.
_LIVE_JOBS: dict[str, asyncio.Task[None]] = {}


def _new_job_key() -> str:
    return f"{JOB_KEY_PREFIX}{uuid.uuid4().hex}"


async def _resolve_sidecar_url(project_id: str, project_dir: Path) -> str:
    # Import here to avoid circular import: gateway_app imports many routes
    # at module load; runner stays import-light until first call.
    from web.gateway_app import runtime_manager

    port = await runtime_manager.ensure_backend(project_id, project_root=project_dir)
    return f"http://127.0.0.1:{port}"


async def dispatch_mass_edit_job(
    *,
    inp: MassEditInput,
    project_dir: Path,
    owner_user_id: str,
    owner_email: str,
) -> str:
    """Create the queued job row and kick off the background task.

    Returns the job_key (used as the unique identifier for status polls).
    Raises RuntimeError if pipeline_jobs persistence is unavailable.
    """

    jobs = get_pipeline_jobs_persistence()
    if jobs is None:
        raise RuntimeError("pipeline_jobs persistence unavailable")

    job_key = _new_job_key()
    await jobs.update_pipeline_job(
        project_id=inp.project_id,
        job_key=job_key,
        status="queued",
        progress=0,
        message="mass_edit queued",
        payload={"operation": "mass_edit", "input": inp.model_dump()},
        owner_user_id=owner_user_id or None,
        owner_email=owner_email or None,
    )

    task = asyncio.create_task(
        _run_mass_edit_background(
            inp=inp,
            project_dir=project_dir,
            job_key=job_key,
        ),
        name=f"mass_edit:{job_key}",
    )
    _LIVE_JOBS[job_key] = task
    task.add_done_callback(lambda _t: _LIVE_JOBS.pop(job_key, None))

    return job_key


async def _run_mass_edit_background(
    *,
    inp: MassEditInput,
    project_dir: Path,
    job_key: str,
) -> None:
    jobs = get_pipeline_jobs_persistence()
    if jobs is None:
        logger.error("pipeline_jobs persistence vanished mid-flight for %s", job_key)
        return

    try:
        await jobs.update_pipeline_job(
            project_id=inp.project_id,
            job_key=job_key,
            status="running",
            progress=1,
            message="mass_edit started",
        )

        sidecar_url = await _resolve_sidecar_url(inp.project_id, project_dir)
        xai = XAIClient()

        async def _on_chunk_complete(
            chunk_index: int, total_chunks: int, chunk_result: ChunkResult
        ) -> None:
            # Reserve 100 for the terminal write; cap mid-flight at 99.
            done = chunk_index + 1
            progress = min(99, max(2, int(done / max(total_chunks, 1) * 99)))
            await jobs.update_pipeline_job(
                project_id=inp.project_id,
                job_key=job_key,
                status="running",
                progress=progress,
                message=(
                    f"chunk {done}/{total_chunks} {chunk_result.status}"
                    f" ({len(chunk_result.skill_results)} edits)"
                ),
            )

        async with httpx.AsyncClient(timeout=300.0) as http_client:
            result: MassEditResult = await run_mass_edit(
                inp=inp,
                project_dir=project_dir,
                sidecar_url=sidecar_url,
                xai_client=xai,
                http_client=http_client,
                on_chunk_complete=_on_chunk_complete,
            )

        terminal_status = (
            "error" if result.halted_at_chunk_index is not None else "complete"
        )
        message = (
            f"mass_edit halted at chunk {result.halted_at_chunk_index}"
            if terminal_status == "error"
            else f"mass_edit complete: {result.total_frames_edited} frames edited"
        )
        await jobs.update_pipeline_job(
            project_id=inp.project_id,
            job_key=job_key,
            status=terminal_status,
            progress=100,
            message=message,
            result=result.model_dump(mode="json"),
        )
    except Exception as exc:
        logger.exception("mass_edit background task failed for %s", job_key)
        try:
            await jobs.update_pipeline_job(
                project_id=inp.project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message=f"mass_edit failed: {exc}",
                result={"failure_reason": str(exc), "exception_type": type(exc).__name__},
            )
        except Exception:
            logger.exception("failed to record mass_edit failure for %s", job_key)


async def get_mass_edit_job(project_id: str, job_key: str) -> dict[str, Any] | None:
    """Read a single mass_edit job row by (project_id, job_key)."""

    jobs = get_pipeline_jobs_persistence()
    if jobs is None:
        return None
    return await jobs.get_pipeline_job(project_id, job_key)
