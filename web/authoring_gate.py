"""Read-only authoring authority before approvals, pricing, or queue writes."""
from pathlib import Path

from fastapi import HTTPException


def require_authoring_gate(project_dir: Path, gate: str) -> str:
    from pipeline.storyatom.consumption import resolve_presentation_revision
    from pipeline.storyatom.readiness import inspect_project
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        readiness = inspect_project(project_dir)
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
        if gate in {"entity", "entity_review", "pre_asset", "pre_assets", "references", "reference"} and not readiness.script.complete:
            raise HTTPException(status_code=409, detail={
                "error": "authoring_incomplete", "gate": gate,
                "required_fact": "stage3_authored", "jobKey": "preproduction_build",
                "resolutionAction": "repair_authoring",
                "message": "Production preparation is incomplete. Resume the preserved preparation before generating references.",
            })
        return revision
