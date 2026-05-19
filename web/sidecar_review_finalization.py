"""Review finalization orchestration for sidecar pipeline prelaunch steps."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web.sidecar_review_alignment import (
    apply_review_alignment_patch,
    review_alignment_instruction,
    review_alignment_schema,
    review_change_impacted_frames,
)


@dataclass(frozen=True)
class ReviewFinalizationDependencies:
    project_dir: Path
    skills_dir: Path
    app_dir: Path
    load_review_entity_changes: Callable[[Path], list[dict[str, Any]]]
    load_pipeline_invalidations: Callable[[Path], dict[str, Any]]
    graph_collection_name: Callable[[str], str]
    graph_store_factory: Callable[[Path], Any]
    reference_image_collector_factory: Callable[[Any, Path], Any]
    save_graph_projection: Callable[..., Any]
    current_run_id: Callable[[], Any]
    clear_review_entity_changes: Callable[[Path], Any]
    xai_api_key: Callable[[], str]
    xai_client_factory: Callable[[str], Any]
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
    xai_key = deps.xai_api_key()

    _set_job_progress(job if changes else None, 12, "Applying reviewed entity updates...")

    if changes and xai_key:
        client = deps.xai_client_factory(xai_key)
        for change in changes:
            image_rel = str(change.get("imagePath") or "").strip()
            node_type = str(change.get("nodeType") or "").strip().lower()
            node_id = str(change.get("nodeId") or "").strip()
            if not image_rel or not node_type or not node_id:
                continue
            registry_name = deps.graph_collection_name(node_type)
            registry = getattr(graph, registry_name, None)
            node = registry.get(node_id) if registry is not None else None
            image_path = deps.project_dir / image_rel
            if node is None or not image_path.exists():
                continue
            patch = await client.generate_json_with_image(
                image_path=image_path,
                prompt=review_alignment_instruction(node_type, node),
                schema=review_alignment_schema(node_type),
                system_prompt=(
                    "You align ScreenWire graph entity descriptions to uploaded reference images. "
                    "Return only compact factual corrections."
                ),
                model="grok-4-1-fast-reasoning",
                task_hint="entity_review_alignment",
                temperature=0.0,
                max_tokens=1200,
            )
            apply_review_alignment_patch(node_type, node, patch)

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
    await deps.run_project_script(
        str(deps.skills_dir / "graph_validate_video_direction"),
        "--project-dir",
        str(deps.project_dir),
        "--fix",
        label="review_graph_validate_video_direction",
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

    xai_key = deps.xai_api_key()
    if xai_key:
        _set_job_progress(job, 12, "Refreshing video direction for reviewed entities...")
        deps.save_graph_projection(graph, deps.project_dir, store=store)

    _set_job_progress(job, 20, "Rebuilding video prompts after reviewed entity edits...")

    await deps.run_project_script(
        str(deps.skills_dir / "graph_assemble_prompts"),
        "--project-dir",
        str(deps.project_dir),
        label="phase5_review_graph_assemble_prompts",
        job=job,
    )
    await deps.run_project_script(
        str(deps.skills_dir / "graph_validate_video_direction"),
        "--project-dir",
        str(deps.project_dir),
        "--fix",
        label="phase5_review_graph_validate_video_direction",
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
