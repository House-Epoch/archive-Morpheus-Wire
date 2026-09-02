"""Pipeline gate decision helpers for sidecar catch-up and approval flow."""
from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from web.workspace_graph_v5 import load_graph_v5

LOGGER = logging.getLogger(__name__)

PhaseComplete = Callable[[dict[str, Any], int], bool]


def manifest_phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    phase = phases.get(f"phase_{phase_number}") if isinstance(phases, dict) else {}
    return str((phase or {}).get("status") or "").strip().lower() == "complete"


def should_route_frames_through_references(
    *,
    requested_job_name: str,
    references_downstream_ready: bool,
    retry_targets: Sequence[str] | None = None,
    references_approved: bool = False,
    script_approved: bool = False,
) -> bool:
    """Whether a phase-5 spawn should become a reference_build first.

    Script approval authorizes *frames*. After script, a progressive
    handoff often looks reference-incomplete (new packaged families plus
    future ``clip_plan_missing`` gaps). Remapping then spends a frames
    grant as ``stage=references`` and dies. Live 2026-08-22 on
    readiness_live_0822_1753. Once references or script is already
    approved, keep the requested stills job.
    """
    if references_downstream_ready or retry_targets:
        return False
    if requested_job_name == "frame_generation" and (
        script_approved or references_approved
    ):
        return False
    return True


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
) -> dict[str, Any] | None:
    """Return a convertible gate problem when final review is not ready."""
    if not approvals.get("timelineApprovedAt"):
        return {
            "code": "gate_prerequisite_missing",
            "message": "Approve the timeline before approving the final video.",
            "state": "awaiting_user_gate",
            "readiness": "awaiting_user_gate",
            "action": "review_gate",
            "retryable": False,
            "gate": "timeline",
        }
    if not manifest_phase_complete(manifest, 6):
        return {
            "code": "video_generation_incomplete",
            "message": "The video is still being generated.",
            "state": "generating",
            "readiness": "generating",
            "action": "wait",
            "retryable": False,
            "gate": "video",
        }
    if not phase_complete(manifest, 6):
        return {
            "code": "video_clips_incomplete",
            "message": "Some video clips still need to finish before final approval.",
            "state": "blocked",
            "readiness": "waiting_for_parent",
            "action": "retry",
            "retryable": True,
            "gate": "video",
        }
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


def submitted_outline_source_ready(project_dir: Path) -> bool:
    """Whether Morpheus may autonomously start the first authoring job.

    Lifecycle intent belongs to the website wrapper, not the Story Atom
    authoring service.  Require both the durable submit marker and a non-empty
    source so opening an empty project never starts provider work.
    """
    from pipeline.project_runtime_config import read_onboarding_config

    try:
        config = read_onboarding_config(project_dir)
    except Exception:  # noqa: BLE001 - wrapper recovery fails closed
        return False
    if not str(config.get("conceptSubmittedAt") or "").strip():
        return False

    declared = config.get("sourceFiles")
    if isinstance(declared, (list, tuple)):
        for raw_path in declared:
            relative = str(raw_path or "").strip()
            if not relative:
                continue
            candidate = project_dir / relative
            try:
                if candidate.is_file() and candidate.stat().st_size > 0:
                    return True
            except OSError:
                continue

    for relative in ("source_files/story_seed.txt", "source_files/pitch.md"):
        candidate = project_dir / relative
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return True
        except OSError:
            continue
    return False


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

    from pipeline.storyatom.legacy_v5 import story_atom_owns_project
    from pipeline.storyatom.progression import next_pipeline_job
    from web.workspace_progress_storyatom import derive_storyatom_status

    owned = story_atom_owns_project(project_dir)
    native = derive_storyatom_status(project_dir, approvals)
    if owned or native is not None:
        try:
            job = next_pipeline_job(project_dir, approvals)
            if job is not None:
                return job
        except Exception:
            if owned:
                LOGGER.exception(
                    "storyatom_next_pipeline_job_failed project_dir=%s",
                    project_dir,
                )
                return None
        # Story Atom owns authoring truth; Morpheus owns service lifecycle.
        # The first operation has no prior approval gate, so recover a missing
        # queue row from the website's durable concept/source facts here.
        if (
            (native is None or native[0] == "onboarding")
            and submitted_outline_source_ready(project_dir)
        ):
            return "atom_outline", 1
        if native is None:
            return None
        return {
            "generating_references": ("reference_build", 4),
            "generating_script": ("script_generation", 5),
            "generating_frames": ("frame_generation", 5),
            "generating_video": ("video_generation", 6),
            "generating_export": ("export", 7),
        }.get(native[0])

    # Pre-migration progression retains the graph-v5 gate ladder.
    from pipeline.project_runtime_config import read_onboarding_config
    from web.workspace_progress_v5 import (
        ensemble_next_operation,
        ensemble_renders_comic,
        ensemble_renders_video,
    )

    graph_v5 = load_graph_v5(project_dir)
    onboarding_cfg = read_onboarding_config(project_dir)
    return ensemble_next_operation(
        graph_v5,
        approvals,
        renders_video=ensemble_renders_video(graph_v5, onboarding_cfg),
        renders_comic=ensemble_renders_comic(graph_v5, onboarding_cfg),
        project_dir=project_dir,
    )
