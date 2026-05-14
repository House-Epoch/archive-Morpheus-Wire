"""Video generation preflight and repair helpers for the sidecar."""
from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RunProjectScript = Callable[..., Awaitable[None]]


@dataclass(frozen=True)
class VideoPreflightRepairJobDependencies:
    current_project_id: Callable[[], str]
    repair_video_preflight_blockers: Callable[[dict[str, Any] | None], Awaitable[None]]
    clear_invalid_video_generation_state: Callable[..., Awaitable[None]]
    ensure_pipeline_catchup: Callable[[str], Awaitable[Any]]
    schedule_job_sync: Callable[[dict[str, Any]], None]
    now_iso: Callable[[], str] = lambda: datetime.now(timezone.utc).isoformat()
    monotonic: Callable[[], float] = time.monotonic


def video_generation_preflight_error(
    project_dir: Path,
    *,
    graph_store_factory: Callable[[Path], Any] | None = None,
    build_shot_packet_fn: Callable[[Any, str], Any] | None = None,
) -> str | None:
    try:
        if graph_store_factory is None:
            from pipeline.graph.store import GraphStore

            graph_store_factory = GraphStore
        if build_shot_packet_fn is None:
            from pipeline.graph.api import build_shot_packet

            build_shot_packet_fn = build_shot_packet
        graph = graph_store_factory(project_dir).load()
    except Exception as exc:
        return f"Video generation preflight failed while loading graph state: {exc}"

    frame_ids = list(getattr(graph, "frame_order", None) or list(getattr(graph, "frames", {}).keys()))
    for frame_id in frame_ids:
        try:
            packet = build_shot_packet_fn(graph, frame_id)
        except Exception as exc:
            return f"Video generation preflight failed for {frame_id}: {exc}"

        missing: list[str] = []
        if not str(getattr(packet, "shot_description", "") or "").strip():
            missing.append("shot_description")
        if missing:
            return f"{frame_id}: incomplete shot packet for video prompt assembly; missing {', '.join(missing)}"
    return None


async def repair_video_preflight_blockers(
    project_dir: Path,
    *,
    skills_dir: Path,
    app_dir: Path,
    run_project_script: RunProjectScript,
    video_generation_preflight_error: Callable[[], str | None],
    job: dict[str, Any] | None = None,
    graph_store_factory: Callable[[Path], Any] | None = None,
) -> None:
    if graph_store_factory is None:
        from pipeline.graph.store import GraphStore

        graph_store_factory = GraphStore

    store = graph_store_factory(project_dir)
    if not store.exists():
        raise RuntimeError("Video generation preflight repair failed: graph is missing.")

    graph = store.load()
    frame_ids = list(getattr(graph, "frame_order", []) or list(getattr(graph, "frames", {}).keys()))
    missing_direction = [
        frame_id
        for frame_id in frame_ids
        if (
            (frame := graph.frames.get(frame_id)) is not None
            and not str(getattr(frame, "shot_description", "") or "").strip()
        )
    ]
    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 12)
        job["message"] = (
            f"Repairing video direction on {len(missing_direction) or len(frame_ids)} frame(s)..."
        )

    await run_project_script(
        str(skills_dir / "graph_validate_video_direction"),
        "--project-dir",
        str(project_dir),
        "--fix",
        label="video_preflight_graph_validate_video_direction",
        job=job,
    )

    if job is not None:
        job["progress"] = max(int(job.get("progress") or 0), 68)
        job["message"] = "Rebuilding prompts and materialized timeline output..."

    await run_project_script(
        str(skills_dir / "graph_assemble_prompts"),
        "--project-dir",
        str(project_dir),
        label="video_preflight_graph_assemble_prompts",
        job=job,
    )
    await run_project_script(
        str(skills_dir / "graph_validate_dialogue"),
        "--project-dir",
        str(project_dir),
        label="video_preflight_graph_validate_dialogue",
        job=job,
    )
    await run_project_script(
        str(app_dir / "pipeline" / "graph" / "prompt_pair_validator.py"),
        "--project-dir",
        str(project_dir),
        label="video_preflight_prompt_pair_validator",
        job=job,
    )
    await run_project_script(
        str(skills_dir / "graph_materialize"),
        "--project-dir",
        str(project_dir),
        label="video_preflight_graph_materialize",
        job=job,
    )

    final_error = video_generation_preflight_error()
    if final_error:
        raise RuntimeError(final_error)


async def spawn_video_preflight_repair_job(
    ui_pipeline_jobs: dict[str, dict[str, Any]],
    *,
    task_set: set[asyncio.Task[Any]],
    cooldown: dict[str, float],
    deps: VideoPreflightRepairJobDependencies,
) -> dict[str, Any]:
    job_name = "video_preflight_repair"
    existing = ui_pipeline_jobs.get(job_name)
    if existing and existing.get("status") == "running":
        return existing

    project_id = deps.current_project_id()
    job = {
        "id": job_name,
        "projectId": project_id,
        "name": "Video Prep Repair",
        "status": "running",
        "progress": 8,
        "message": "Repairing timeline direction before video generation...",
        "process": None,
        "task": None,
        "cancelRequested": False,
        "phaseNumbers": [6],
        "activePhase": 6,
        "targetPhase": 6,
        "startedAt": deps.now_iso(),
    }
    ui_pipeline_jobs[job_name] = job
    deps.schedule_job_sync(job)

    async def _watch() -> None:
        try:
            await deps.repair_video_preflight_blockers(job)
            if job.get("cancelRequested"):
                return
            cooldown.pop(project_id, None)
            job["status"] = "complete"
            job["progress"] = 100
            job["activePhase"] = 6
            job["message"] = "Video prep repaired. Resuming clip generation..."
            deps.schedule_job_sync(job)
            await deps.ensure_pipeline_catchup(project_id)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            cooldown[project_id] = deps.monotonic()
            await deps.clear_invalid_video_generation_state(
                str(exc),
                source="video_preflight_repair",
                preserve_approval=True,
            )
            job["status"] = "error"
            job["progress"] = 100
            job["message"] = f"Video Prep Repair failed: {exc}"
            deps.schedule_job_sync(job)

    task = asyncio.create_task(_watch())
    task_set.add(task)
    task.add_done_callback(task_set.discard)
    job["task"] = task
    return job
