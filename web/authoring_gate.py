"""Read-only authoring authority before approvals, pricing, or queue writes."""
from pathlib import Path

from fastapi import HTTPException


def require_authoring_gate(
    project_dir: Path,
    gate: str,
    completed_job_revision: str | None = None,
) -> str:
    from pipeline.storyatom.consumption import resolve_presentation_revision
    from pipeline.storyatom.readiness import inspect_project
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        readiness = inspect_project(project_dir)
        try:
            revision, _, available = resolve_presentation_revision(
                project_dir,
                completed_job_revision=completed_job_revision,
            )
        except TypeError:
            revision, _, available = resolve_presentation_revision(project_dir)
        if not readiness.outline.complete or not available or not revision:
            raise HTTPException(status_code=409, detail={
                "error": "authoring_incomplete",
                "gate": gate,
                "required_fact": "outline_authored",
                "resolutionAction": "repair_authoring",
                "jobKey": "atom_outline",
                "message": "Story authoring needs repair. Automatic continuation stopped. Resume story authoring before continuing.",
            })
        # Ensemble parks preproduction_build (no scene/beat purchase). Beats are
        # authored later by script_generation after references. Entity/references
        # therefore require outline only — matching operation_contracts /
        # GATE_CONTRACTS. Script review still needs readiness.script.complete.
        if gate in {"script", "script_review"} and not readiness.script.complete:
            raise HTTPException(status_code=409, detail={
                "error": "authoring_incomplete", "gate": gate,
                "required_fact": "stage3_authored", "jobKey": "script_generation",
                "resolutionAction": "repair_authoring",
                "message": "Script authoring is incomplete. Resume script generation before continuing.",
            })
        return revision
