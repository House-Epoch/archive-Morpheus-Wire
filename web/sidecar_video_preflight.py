"""Video generation preflight and repair helpers for the sidecar."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

RunProjectScript = Callable[..., Awaitable[None]]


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
