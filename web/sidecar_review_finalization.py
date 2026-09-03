"""Review finalization orchestration for sidecar pipeline prelaunch steps.

Story Atom re-authors prompts from its own packaged graph on the phase it
resumes into, so a reviewed entity edit needs no prompt-assembly pass here. The
review-change ledger is a compatibility surface for exactly these two
finalizers and has no other reader, so it is drained rather than left to
re-trigger on every later prelaunch.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ReviewFinalizationDependencies:
    project_dir: Path
    load_review_entity_changes: Callable[[Path], list[dict[str, Any]]]
    load_pipeline_invalidations: Callable[[Path], dict[str, Any]]
    clear_review_entity_changes: Callable[[Path], Any]


_PHASE4_PROMPT_REFRESH_REASONS = {
    "entity_graph_updated",
    "graph_downstream_updated",
    "entity_created",
    "entity_deleted",
    "entity_image_attached",
    "reference_asset_updated",
    "graph_artifact_updated",
}


def _drain_review_changes(
    deps: ReviewFinalizationDependencies, *, changes: list[dict[str, Any]]
) -> None:
    if changes:
        deps.clear_review_entity_changes(deps.project_dir)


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
    _drain_review_changes(deps, changes=changes)


async def finalize_entity_edits_before_phase5(
    job: dict[str, Any] | None = None,
    *,
    deps: ReviewFinalizationDependencies,
) -> None:
    changes = deps.load_review_entity_changes(deps.project_dir)
    if not changes:
        return
    _drain_review_changes(deps, changes=changes)
