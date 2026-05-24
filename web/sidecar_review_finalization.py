"""Review finalization orchestration for sidecar pipeline prelaunch steps."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ReviewFinalizationDependencies:
    project_dir: Path
    skills_dir: Path
    app_dir: Path
    load_review_entity_changes: Callable[[Path], list[dict[str, Any]]]
    load_pipeline_invalidations: Callable[[Path], dict[str, Any]]
    graph_store_factory: Callable[[Path], Any]
    reference_image_collector_factory: Callable[[Any, Path], Any]
    save_graph_projection: Callable[..., Any]
    current_run_id: Callable[[], Any]
    clear_review_entity_changes: Callable[[Path], Any]
    run_project_script: Callable[..., Awaitable[None]]


_PHASE4_PROMPT_REFRESH_REASONS = {
    "entity_graph_updated",
    "graph_downstream_updated",
    "entity_created",
    "entity_deleted",
    "entity_image_attached",
    "reference_asset_updated",
    "graph_artifact_updated",
}


def review_change_impacted_frames(graph: Any, changes: list[dict[str, Any]]) -> list[str]:
    frame_ids: set[str] = set()
    for change in changes:
        node_type = str(change.get("nodeType") or "").strip().lower()
        node_id = str(change.get("nodeId") or "").strip()
        if not node_type or not node_id:
            continue
        if node_type == "cast":
            for frame in graph.frames.values():
                if node_id in (getattr(frame, "cast_ids", []) or []):
                    frame_ids.add(frame.frame_id)
                    continue
                if any(record.cast_id == node_id for record in getattr(frame, "cast_visible", []) or []):
                    frame_ids.add(frame.frame_id)
        elif node_type == "location":
            for frame in graph.frames.values():
                if frame.location_id == node_id:
                    frame_ids.add(frame.frame_id)
        elif node_type == "prop":
            for frame in graph.frames.values():
                if node_id in (getattr(frame, "prop_ids", []) or []):
                    frame_ids.add(frame.frame_id)
                    continue
                if any(record.prop_id == node_id for record in getattr(frame, "prop_visible", []) or []):
                    frame_ids.add(frame.frame_id)
    return sorted(frame_ids)


def _set_job_progress(job: dict[str, Any] | None, progress: int, message: str) -> None:
    if job is None:
        return
    job["progress"] = max(int(job.get("progress") or 0), progress)
    job["message"] = message


async def finalize_review_and_resume_phase4(
    job: dict[str, Any] | None = None,
    *,
    deps: ReviewFinalizationDependencies,
) -> None:
    changes = deps.load_review_entity_changes(deps.project_dir)
    invalidations = deps.load_pipeline_invalidations(deps.project_dir)
    phase4_reason = str((invalidations.get("phase_4") or {}).get("reason") or "").strip()
    needs_prompt_refresh = phase4_reason in _PHASE4_PROMPT_REFRESH_REASONS
    if not changes and not needs_prompt_refresh:
        return

    store = deps.graph_store_factory(deps.project_dir)
    graph = store.load()

    _set_job_progress(job if changes else None, 12, "Applying reviewed entity updates...")

    _set_job_progress(job, 20, "Refreshing cast bible and prompt context...")

    deps.reference_image_collector_factory(graph, deps.project_dir).sync_cast_bible(
        store=store,
        run_id=deps.current_run_id(),
        sequence_id=getattr(graph.project, "project_id", "") or deps.project_dir.name,
    )

    deps.save_graph_projection(graph, deps.project_dir, store=store)

    _set_job_progress(job, 36, "Rebuilding prompts and materialized review data...")

    await deps.run_project_script(
        str(deps.skills_dir / "graph_assemble_prompts"),
        "--project-dir",
        str(deps.project_dir),
        label="review_graph_assemble_prompts",
        job=job,
    )
    await deps.run_project_script(
        str(deps.skills_dir / "graph_validate_dialogue"),
        "--project-dir",
        str(deps.project_dir),
        label="review_graph_validate_dialogue",
        job=job,
    )
    await deps.run_project_script(
        str(deps.app_dir / "pipeline" / "graph" / "prompt_pair_validator.py"),
        "--project-dir",
        str(deps.project_dir),
        label="review_prompt_pair_validator",
        job=job,
    )
    await deps.run_project_script(
        str(deps.skills_dir / "graph_materialize"),
        "--project-dir",
        str(deps.project_dir),
        label="review_graph_materialize",
        job=job,
    )
    if changes:
        deps.clear_review_entity_changes(deps.project_dir)


async def finalize_entity_edits_before_phase5(
    job: dict[str, Any] | None = None,
    *,
    deps: ReviewFinalizationDependencies,
) -> None:
    changes = deps.load_review_entity_changes(deps.project_dir)
    if not changes:
        return

    store = deps.graph_store_factory(deps.project_dir)
    graph = store.load()
    impacted_frames = review_change_impacted_frames(graph, changes)
    if not impacted_frames:
        return

    _set_job_progress(job, 20, "Rebuilding video prompts after reviewed entity edits...")

    await deps.run_project_script(
        str(deps.skills_dir / "graph_assemble_prompts"),
        "--project-dir",
        str(deps.project_dir),
        label="phase5_review_graph_assemble_prompts",
        job=job,
    )
    await deps.run_project_script(
        str(deps.skills_dir / "graph_materialize"),
        "--project-dir",
        str(deps.project_dir),
        label="phase5_review_graph_materialize",
        job=job,
    )
    deps.clear_review_entity_changes(deps.project_dir)
