"""Runtime adapter for sidecar review finalization and project scripts."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web import sidecar_project_scripts as _project_scripts
from web import sidecar_review_finalization as _review_finalization


@dataclass(frozen=True)
class SidecarReviewRuntime:
    project_dir: Callable[[], Path]
    skills_dir: Path
    app_dir: Path
    load_review_entity_changes: Callable[[Path], list[dict[str, Any]]]
    load_pipeline_invalidations: Callable[[Path], dict[str, Any]]
    current_run_id: Callable[[], Any]
    clear_review_entity_changes: Callable[[Path], Any]
    current_project_id: Callable[[], str]
    current_request_id: Callable[[], str | None]
    tail_text: Callable[[str | bytes | None], str]
    log: Callable[..., None]
    log_event: Callable[..., None]

    async def run_project_script(
        self,
        *args: str,
        label: str,
        job: dict[str, Any] | None = None,
    ) -> None:
        await _project_scripts.run_project_script(
            *args,
            label=label,
            app_dir=self.app_dir,
            current_project_id=self.current_project_id,
            current_request_id=self.current_request_id,
            tail_text=self.tail_text,
            log=self.log,
            log_event=self.log_event,
            job=job,
        )

    def review_finalization_deps(self) -> _review_finalization.ReviewFinalizationDependencies:
        return _review_finalization.ReviewFinalizationDependencies(
            project_dir=self.project_dir(),
            load_review_entity_changes=self.load_review_entity_changes,
            load_pipeline_invalidations=self.load_pipeline_invalidations,
            clear_review_entity_changes=self.clear_review_entity_changes,
        )

    async def finalize_review_and_resume_phase4(self, job: dict[str, Any] | None = None) -> None:
        await _review_finalization.finalize_review_and_resume_phase4(
            job,
            deps=self.review_finalization_deps(),
        )

    async def finalize_entity_edits_before_phase5(self, job: dict[str, Any] | None = None) -> None:
        await _review_finalization.finalize_entity_edits_before_phase5(
            job,
            deps=self.review_finalization_deps(),
        )
