"""Progress + progression for v0.2.1 ensemble projects, derived from graph-v5.

The legacy percent/label engine reads REP checkpoints, ``manifest.md`` and the
v3/v4 graph — none of which exist for direct ensemble projects. This module
derives workspace status, progress, and the next pipeline operation purely
from the graph-v5 gate ladder (``outline → entity → references → script →
timeline → video``), graph content, and the native media artifact fields
(``reference_artifact_ids`` / ``camera_views.asset_path`` /
``image_artifact_id`` / ``clip.status``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import GATE_APPROVAL_KEYS, continue_contract_for_status
from web.workspace_graph_v5 import is_direct_graph, load_graph_v5

# Established checkpoint parks — kept so the Studio percent bands are stable.
STATUS_PROGRESS = {
    "onboarding": 2,
    "skeleton_review": 20,
    "generating_assets": 30,
    "entity_review": 42,
    "generating_references": 50,
    "reference_review": 58,
    "generating_script": 62,
    "script_review": 66,
    "generating_frames": 70,
    "timeline_review": 75,
    "generating_video": 85,
    "complete": 100,
}

STATUS_MESSAGES = {
    "onboarding": "Setting up your project...",
    "skeleton_review": "Story outline ready for review.",
    "generating_assets": "Building entities and the spatial world...",
    "entity_review": "Entities ready for review.",
    "generating_references": "Rendering entity references...",
    "reference_review": "References ready for review.",
    "generating_script": "Authoring scene beats...",
    "script_review": "Script ready for review.",
    "generating_frames": "Generating spatial camera frames...",
    "timeline_review": "Timeline ready for review.",
    "generating_video": "Rendering video clips...",
    "complete": "Production complete.",
}

# Worker/runtime phase bands per status (drives job active_phase display).
STATUS_ACTIVE_PHASE = {
    "onboarding": 0,
    "skeleton_review": 1,
    "generating_assets": 2,
    "entity_review": 3,
    "generating_references": 4,
    "reference_review": 4,
    "generating_script": 5,
    "script_review": 5,
    "generating_frames": 5,
    "timeline_review": 5,
    "generating_video": 6,
    "complete": 7,
}


def _gate_approved(graph: dict[str, Any], approvals: dict[str, Any], gate: str) -> bool:
    """A gate counts approved via the graph ledger OR the Studio approval
    ladder (higher approvals imply lower ones, matching the legacy cascade)."""
    gates = {
        str(item.get("name") or ""): str(item.get("status") or "")
        for item in (graph.get("project") or {}).get("gates") or []
    }
    if gates.get(gate) == "approved":
        return True
    ordered = [name for name, _ in GATE_APPROVAL_KEYS]
    keys = dict(GATE_APPROVAL_KEYS)
    for name in ordered[ordered.index(gate):]:
        if str(approvals.get(keys[name]) or "").strip():
            return True
    return False


def _graph_facts(graph: dict[str, Any]) -> dict[str, bool]:
    scenes = graph.get("scenes") or []
    beats = graph.get("beats") or []
    cast = graph.get("cast") or []
    locations = graph.get("locations") or []
    frames = {
        str(item.get("frame_id") or ""): item for item in graph.get("frames") or []
    }

    spatial_status = str((graph.get("spatial_world") or {}).get("status") or "")
    spatial_built = spatial_status == "built"
    spatial_ready = spatial_status in {"built", "failed"}

    beats_compiled = bool(beats) and all(
        str((item.get("act") or {}).get("status") or "") == "compiled"
        or (
            spatial_status == "failed"
            and str((item.get("act") or {}).get("status") or "") == "failed"
        )
        for item in beats
    )

    cast_refs = bool(cast) and all(
        (item.get("states") or [{}])[0].get("reference_artifact_ids")
        for item in cast
    )

    def _location_reference_ready(item: dict[str, Any]) -> bool:
        """A location is ready when every camera view is stamped, or the
        primary grid artifact was recorded (covers healed / degraded spatial
        graphs where cell paths were lost after a successful render)."""
        if not isinstance(item, dict):
            return False
        views = item.get("camera_views") or []
        if views and all(str(view.get("asset_path") or "").strip() for view in views if isinstance(view, dict)):
            return True
        spatial = item.get("spatial") if isinstance(item.get("spatial"), dict) else {}
        grid_ids = spatial.get("grid_artifact_ids") or []
        if any(str(value or "").strip() for value in grid_ids):
            return True
        return False

    location_refs = bool(locations) and all(_location_reference_ready(item) for item in locations)
    # First-class sublocations also receive reference grids. When present they
    # must be stamped too; empty sublocation lists pass vacuously.
    sublocations = graph.get("sublocations") or []
    sublocation_refs = all(
        _location_reference_ready(item) for item in sublocations if isinstance(item, dict)
    )
    # MediaRuntime.render_references() renders prop references too and
    # back-fills states[0].reference_artifact_ids (media_runtime.py), so the
    # gate must not open while a prop reference is missing. Props without
    # states can never carry refs (the runtime skips the back-fill), so they
    # don't gate; projects with no props pass vacuously.
    props = graph.get("props") or []
    prop_refs = all(
        (item.get("states") or [{}])[0].get("reference_artifact_ids")
        for item in props
        if item.get("states")
    )
    references_rendered = cast_refs and location_refs and sublocation_refs and prop_refs

    selections = [
        selection
        for beat in beats
        for selection in (beat.get("timeline_slot") or {}).get("frames") or []
    ]
    frames_rendered = bool(selections) and all(
        str(
            (frames.get(str(selection.get("frame_id") or "")) or {}).get("image_artifact_id")
            or ""
        ).strip()
        for selection in selections
    )

    clips_done = bool(beats) and all(
        str((beat.get("clip") or {}).get("status") or "") == "complete" for beat in beats
    )

    return {
        "has_scenes": bool(scenes),
        "spatial_built": spatial_built,
        "spatial_ready": spatial_ready,
        "spatial_degraded": spatial_status == "failed",
        "beats_compiled": beats_compiled,
        "references_rendered": references_rendered,
        "frames_rendered": frames_rendered,
        "clips_done": clips_done,
    }


def ensemble_references_rendered(graph: dict[str, Any]) -> bool:
    """Readiness signal for the references gate on direct projects: every
    cast base state carries a reference artifact and every location camera
    view carries a rendered cell."""
    if not is_direct_graph(graph):
        return False
    return _graph_facts(graph)["references_rendered"]


def ensemble_phase_status(
    graph: dict[str, Any],
    approvals: dict[str, Any],
) -> tuple[str, int] | None:
    """Return (status, progress) for a direct graph-v5 project, else None."""
    if not is_direct_graph(graph):
        return None
    facts = _graph_facts(graph)

    def approved(gate: str) -> bool:
        return _gate_approved(graph, approvals, gate)

    if not facts["has_scenes"]:
        status = "onboarding"
    elif not approved("outline"):
        status = "skeleton_review"
    elif not facts["spatial_ready"]:
        status = "generating_assets"
    elif not approved("entity"):
        status = "entity_review"
    elif not facts["references_rendered"]:
        status = "generating_references"
    elif not approved("references"):
        status = "reference_review"
    elif not facts["beats_compiled"]:
        status = "generating_script"
    elif not approved("script"):
        status = "script_review"
    elif not facts["frames_rendered"]:
        status = "generating_frames"
    elif not approved("timeline"):
        status = "timeline_review"
    elif not facts["clips_done"]:
        status = "generating_video"
    else:
        status = "complete"
    return status, STATUS_PROGRESS[status]


def ensemble_runtime_progress(
    project_dir: Path,
    approvals: dict[str, Any],
) -> dict[str, Any] | None:
    """Runtime-progress payload for ensemble projects (worker + snapshot)."""
    graph = load_graph_v5(project_dir)
    resolved = ensemble_phase_status(graph, approvals)
    if resolved is None:
        return None
    status, progress = resolved
    spatial_degraded = str((graph.get("spatial_world") or {}).get("status") or "") == "failed"
    return {
        "activePhase": STATUS_ACTIVE_PHASE[status],
        "progress": progress,
        "message": STATUS_MESSAGES[status],
        "subProgress": None,
        "status": status,
        "spatialDegraded": spatial_degraded,
        "continueContract": continue_contract_for_status(status),
    }


def ensemble_next_operation(
    graph: dict[str, Any],
    approvals: dict[str, Any],
) -> tuple[str, int] | None:
    """Progression check: the next pipeline operation per the gate ladder.

    Returns (operation, ui_target_phase) or None when the project is either
    complete or parked at a review gate awaiting the user.
    """
    if not is_direct_graph(graph):
        return None
    facts = _graph_facts(graph)

    def approved(gate: str) -> bool:
        return _gate_approved(graph, approvals, gate)

    if not facts["has_scenes"]:
        return ("skeleton_generation", 1)
    if approved("outline") and not facts["spatial_ready"]:
        return ("preproduction_build", 3)
    if approved("entity") and not facts["references_rendered"]:
        return ("reference_build", 4)
    if approved("references") and not facts["beats_compiled"]:
        return ("script_generation", 5)
    if approved("script") and not facts["frames_rendered"]:
        return ("frame_generation", 5)
    if approved("timeline") and not facts["clips_done"]:
        return ("video_generation", 6)
    return None


__all__ = [
    "GATE_APPROVAL_KEYS",
    "STATUS_ACTIVE_PHASE",
    "STATUS_MESSAGES",
    "STATUS_PROGRESS",
    "ensemble_next_operation",
    "ensemble_phase_status",
    "ensemble_references_rendered",
    "ensemble_runtime_progress",
]
