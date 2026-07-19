"""Pipeline gate decision helpers for sidecar catch-up and approval flow."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import uses_ensemble_engine
from web.workspace_graph_v5 import direct_script_status, load_graph_v5

PhaseComplete = Callable[[dict[str, Any], int], bool]


def manifest_phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    phase = phases.get(f"phase_{phase_number}") if isinstance(phases, dict) else {}
    return str((phase or {}).get("status") or "").strip().lower() == "complete"


def phase_ready_for_downstream(
    manifest: dict[str, Any],
    phase_number: int,
    *,
    phase_complete: PhaseComplete,
) -> bool:
    # Trust the manifest as the authoritative completion signal.
    # The previous dual-check (manifest AND artifact evidence) caused
    # approval-gate loops when storage pointers lagged the manifest
    # (observed on references gate and frame-generation gate).
    return manifest_phase_complete(manifest, phase_number)


def video_approval_readiness_error(
    manifest: dict[str, Any],
    approvals: dict[str, Any],
    *,
    phase_complete: PhaseComplete,
) -> str | None:
    """Return why final video review cannot be approved yet, if anything."""
    if not approvals.get("timelineApprovedAt"):
        return "Timeline approval is required before video approval"
    if not manifest_phase_complete(manifest, 6):
        return "Video approval is not ready because Phase 6 is not complete"
    if not phase_complete(manifest, 6):
        return "Video approval is not ready because rendered clip evidence is incomplete"
    return None


def phases_complete_through(
    manifest: dict[str, Any],
    target_phase: int,
    *,
    phase_complete: PhaseComplete,
) -> bool:
    # Trust manifest completion for routing decisions.  The artifact-
    # evidence check (phase_complete callback) caused catchup loops
    # when composed-frame or clip counts lagged the manifest on cold
    # web pods.  The manifest is stamped by the worker at phase end
    # and is the authoritative record.
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    start_phase = 0 if "phase_0" in phases else 1
    return all(
        manifest_phase_complete(manifest, phase_number)
        for phase_number in range(start_phase, target_phase + 1)
    )


def phase_blocked(manifest: dict[str, Any], phase_number: int) -> bool:
    phases = (manifest or {}).get("phases") or {}
    phase = phases.get(f"phase_{phase_number}") or {}
    return str(phase.get("status") or "").strip().lower() == "blocked"


def dirty_phases_from_invalidations(invalidations: dict[str, Any] | None) -> set[int]:
    dirty: set[int] = set()
    for key in invalidations or {}:
        text = str(key)
        if text.startswith("phase_") and text[6:].isdigit():
            dirty.add(int(text.split("_", 1)[1]))
    return dirty


def next_pipeline_target(
    project_dir: Path,
    manifest: dict[str, Any],
    approvals: dict[str, Any],
    artifact_progress: dict[str, Any] | None = None,
    invalidations: dict[str, Any] | None = None,
    *,
    phase_complete: PhaseComplete,
) -> tuple[str, int] | None:
    for blocked_phase in range(8):
        if phase_blocked(manifest, blocked_phase):
            return None

    # Direct v0.2.1 ensemble projects: progression derives from the graph-v5
    # gate ladder + native artifact fields, never from manifest phase rows.
    from pipeline.project_runtime_config import read_onboarding_config
    from web.workspace_graph_v5 import is_direct_graph
    from web.workspace_progress_v5 import ensemble_next_operation, ensemble_renders_video

    graph_v5 = load_graph_v5(project_dir)
    if is_direct_graph(graph_v5):
        return ensemble_next_operation(
            graph_v5,
            approvals,
            renders_video=ensemble_renders_video(graph_v5, read_onboarding_config(project_dir)),
        )

    dirty_phases = dirty_phases_from_invalidations(invalidations)
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc_path = project_dir / "creative_output" / "manifest.md"
    has_skeleton = skeleton_path.exists() or manifest_doc_path.exists()

    skeleton_gate_approved = (
        approvals.get("skeletonApprovedAt")
        or approvals.get("preAssetsApprovedAt")
        or approvals.get("referencesApprovedAt")
        or approvals.get("scriptApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )
    pre_assets_gate_approved = (
        approvals.get("preAssetsApprovedAt")
        or approvals.get("referencesApprovedAt")
        or approvals.get("scriptApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )
    references_gate_approved = (
        approvals.get("referencesApprovedAt")
        or approvals.get("scriptApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )
    timeline_gate_approved = approvals.get("timelineApprovedAt") or approvals.get("videoApprovedAt")
    script_gate_approved = (
        approvals.get("scriptApprovedAt")
        or approvals.get("timelineApprovedAt")
        or approvals.get("videoApprovedAt")
    )

    if not phase_complete(manifest, 1) or 1 in dirty_phases:
        if has_skeleton and not skeleton_gate_approved:
            return None
        if not has_skeleton:
            return ("skeleton_generation", 1)
        if skeleton_gate_approved:
            return ("preproduction_build", 3)
        return None

    if not phase_complete(manifest, 2) or 2 in dirty_phases:
        if skeleton_gate_approved:
            return ("preproduction_build", 3)
        return None

    if not phase_complete(manifest, 3) or 3 in dirty_phases:
        if skeleton_gate_approved:
            return ("preproduction_build", 3)
        return None

    if not phase_ready_for_downstream(manifest, 4, phase_complete=phase_complete) or 4 in dirty_phases:
        if pre_assets_gate_approved or references_gate_approved:
            return ("reference_build", 4)
        return None

    try:
        onboarding = json.loads(
            (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        onboarding = {}
    if references_gate_approved and uses_ensemble_engine(onboarding) and not script_gate_approved:
        script_status = direct_script_status(load_graph_v5(project_dir), approvals)
        if script_status != "script_review":
            return ("script_generation", 5)
        return None

    if references_gate_approved and (
        5 in dirty_phases
        or not phases_complete_through(manifest, 5, phase_complete=phase_complete)
    ):
        return ("frame_generation", 5)
    if timeline_gate_approved and (
        6 in dirty_phases
        or not phases_complete_through(manifest, 6, phase_complete=phase_complete)
    ):
        return ("video_generation", 6)
    return None
