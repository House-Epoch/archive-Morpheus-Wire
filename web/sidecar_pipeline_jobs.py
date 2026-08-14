"""Pipeline job utility helpers used by the sidecar app."""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_OPERATIONS


def pipeline_status_for_phase(phase_number: int, job_name: str = "") -> str:
    if job_name == "script_generation":
        return "generating_script"
    if phase_number <= 3:
        return "generating_assets"
    if phase_number == 4:
        return "generating_references"
    if phase_number == 5:
        return "generating_frames"
    return "generating_video"


def _is_atom_outline_job(job_name: str) -> bool:
    return job_name in {"atom_outline", "skeleton_generation"}


def atom_outline_phase_list(scopes: Sequence[str] | None) -> str:
    """The stage-1 waves this scope actually runs, as display text.

    Story Atom v1.5 runs a different stage-1 wave plan per scope
    (``pipeline.storyatom.adapter._SCOPE_STAGE_WAVES``): trailer and comic stop
    after wave 3.5 (containers land in stage 3 as cuts/pages); film includes
    wave 4 (scenes). The progress line must not invent a film-shaped plan for
    a non-film scope — that read as a lost scope during the checks meant to
    catch one.

    Returns "" when the scope is unknown, so the caller can stay silent about
    the phase list rather than guess the film one.
    """
    from pipeline.storyatom.adapter import map_scope, stage_phases

    names = [str(scope or "").strip().lower() for scope in (scopes or [])]
    primary = next((name for name in names if name), "")
    if not primary:
        return ""
    return " → ".join(stage_phases(map_scope(primary))[0])


def default_job_name(job_name: str, target_phase: int) -> str:
    if _is_atom_outline_job(job_name):
        return "Atom Outline"
    if job_name == "preproduction_build" or target_phase == 3:
        return "Spatial Scene Plan"
    if job_name == "reference_build" or target_phase == 4:
        return "Entity Reference Rendering"
    if job_name == "script_generation":
        return "Script Authoring"
    if job_name == "frame_generation" or target_phase == 5:
        return "Story Atom Frame Images"
    if job_name == "video_generation" or target_phase == 6:
        return "Film Render"
    return job_name.replace("_", " ").title()


def default_job_running_message(
    job_name: str,
    target_phase: int,
    active_phase: int,
    scopes: Sequence[str] | None = None,
) -> str:
    if _is_atom_outline_job(job_name):
        phases = atom_outline_phase_list(scopes)
        return (
            f"Running Story Atom outline ({phases})..."
            if phases
            else "Running Story Atom outline..."
        )
    if job_name == "preproduction_build" or target_phase == 3:
        if active_phase <= 0:
            return "Preparing the spatial scene plan..."
        if active_phase == 1:
            return "Drafting the scene outline..."
        if active_phase == 2:
            return "Building the spatial scene plan..."
        return "Validating the spatial scene graph..."
    if job_name == "reference_build" or target_phase == 4:
        return "Rendering entity reference images..."
    if job_name == "script_generation":
        return "Authoring per-scene beats for script review..."
    if job_name == "frame_generation" or target_phase == 5:
        return "Rendering Story Atom frame images..."
    if job_name == "video_generation" or target_phase == 6:
        return "Rendering film clips from approved frames..."
    return f"Running pipeline phase {active_phase}"


def default_job_complete_message(job_name: str, target_phase: int) -> str:
    if _is_atom_outline_job(job_name):
        return "Atom outline completed (Story Atom stages 1–4)"
    if job_name == "preproduction_build" or target_phase == 3:
        return "Spatial scene plan completed"
    if job_name == "reference_build" or target_phase == 4:
        return "Entity reference rendering completed"
    if job_name == "script_generation":
        return "Script authoring completed"
    if job_name == "frame_generation" or target_phase == 5:
        return "Story Atom frame images completed"
    if job_name == "video_generation" or target_phase == 6:
        return "Film render completed"
    if target_phase >= 0:
        return f"Phase {target_phase} completed"
    return "Pipeline phases completed"


# The ONLY diagnostics that may be appended to a persisted job row, and only
# off GraphSchemaDriftError. Each is structural, never project content:
# `schema_class` is a model name, `field_path` a dotted graph field path
# ("project.frame_budget"), `error_msg` pydantic's own static message. The
# offending *input value* is deliberately not among them -- graph/store.py
# never captures it, and it is the one field that could hold user data.
_DRIFT_DIAGNOSTIC_FIELDS = ("schema_class", "field_path", "error_msg")


def prelaunch_failure_detail(exc: BaseException) -> str:
    """Render a prelaunch exception, adding the drift diagnostics it carries.

    ``GraphSchemaDriftError`` knows the exact field that drifted, but ``str(exc)``
    is only the summary line -- so the job row read "NarrativeGraph schema drift
    during GraphStore.load" and nothing else, and root-causing it took a live
    database session (2026-07-27).

    Deliberately an allowlist against one exception type rather than duck-typing
    on ``to_dict``: the result is persisted to both the job message and
    ``payload.prelaunchError``, so an unrelated exception that happened to expose
    a ``to_dict`` -- an HTTP or storage client carrying a token, endpoint, or
    email -- would have had it copied into the row and shown to the user.
    """
    text = str(exc) or exc.__class__.__name__
    try:
        from pipeline.graph.errors import GraphSchemaDriftError
    except Exception:  # noqa: BLE001 - diagnostics must never mask the real failure
        return text
    if not isinstance(exc, GraphSchemaDriftError):
        return text
    parts = [
        f"{field}={value}"
        for field in _DRIFT_DIAGNOSTIC_FIELDS
        if isinstance(value := getattr(exc, field, None), str) and value.strip()
    ]
    return f"{text} ({', '.join(parts)})" if parts else text


#: First phase a user may stop. Every phase the pipeline runs is interruptible:
#: a run the user no longer wants is wasted wall-clock and wasted spend
#: whichever phase it is in, and phase 1 (the Story Atom outline) is one of the
#: longest single stretches in the ladder.
#:
#: This used to be 4, on the reasoning that phase 4 is the first pass to spend
#: real money on image generation. That confused "expensive to let run" with
#: "allowed to stop": phases 1-3 got no Stop button at all
#: (``WorkerStopButton`` hides itself when nothing reports ``cancellable``), so
#: an outline that had gone wrong could only be waited out. It also made the
#: Studio's bridge fallback unreachable for exactly those phases, because that
#: fallback only fires from the button the gate had already hidden.
USER_STOPPABLE_MIN_TARGET_PHASE = 1


def target_phase_is_user_stoppable(target_phase: int, operation: str = "") -> bool:
    """Whether Stop is offered for a job — and honoured when pressed.

    One rule, read by the button and by the endpoint behind it. They used to
    disagree. The worker payload marked every running job from phase 4 up
    ``cancellable``, while the cancel route acted only on the phases that also
    have an approval rollback (5, 6, script authoring). Entity reference
    rendering is phase 4, so Stop was offered for the whole image-generation
    pass, the route skipped the job, and the endpoint answered 200 with an
    empty ``cancelled`` list — no error for the client to fall back on, and the
    render carried on to completion with the button reporting success.

    Stopping and rolling approvals back are separate questions.
    :func:`stop_phase_and_approvals_for_target_phase` answers the second, and
    it is allowed to say "nothing to roll back" about a phase that is still
    perfectly stoppable — a phase-1..4 stop kills the run and keeps whatever
    was produced, because there is no gate above it to retract.
    """
    if operation == "script_generation":
        return True
    return int(target_phase or 0) >= USER_STOPPABLE_MIN_TARGET_PHASE


def stop_phase_and_approvals_for_target_phase(
    target_phase: int,
    operation: str = "",
) -> tuple[int, tuple[str, ...]] | None:
    """Which phase a stop rewinds to, and the approvals it retracts.

    ``None`` means "stop it, but there is nothing to invalidate" — not "this
    cannot be stopped". See :func:`target_phase_is_user_stoppable`.
    """
    if operation == "script_generation":
        return 5, ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt")
    if target_phase >= 6:
        return 6, ("videoApprovedAt",)
    if target_phase == 5:
        return 5, ("timelineApprovedAt", "videoApprovedAt")
    return None


def _graph_dict(project_dir: Path) -> dict[str, Any]:
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        graph = {}
    return graph if isinstance(graph, dict) else {}


def _video_render_scope_active(project_dir: Path, config: dict[str, Any]) -> bool:
    """Whether the active scope mix renders video (and so ships a final export).

    Mirrors ``sidecar_app._video_render_scope_active``: the primary scope is
    the graph-v5 scalar, extra passes come from the onboarding ``projectScopes``
    list. A missing/unreadable graph defaults the primary to film, keeping the
    export step for legacy-shaped projects.
    """
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    if open_story_atom_graph(project_dir).ready:
        from pipeline.project_runtime_config import project_scopes_from_config

        return bool(
            set(project_scopes_from_config(config)) & {"film", "short_story", "trailer"}
        )
    from web.workspace_progress_v5 import ensemble_renders_video

    return ensemble_renders_video(_graph_dict(project_dir), config)


def _comic_render_scope_active(project_dir: Path, config: dict[str, Any]) -> bool:
    """Whether the active scope mix ships the comic deliverable (pages + PDF).

    Same scope derivation as :func:`_video_render_scope_active`; a missing
    graph defaults the primary to film, so legacy-shaped projects never
    schedule the pages render.
    """
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    if open_story_atom_graph(project_dir).ready:
        from pipeline.project_runtime_config import project_scopes_from_config

        return "comic" in project_scopes_from_config(config)
    from pipeline.project_runtime_config import active_project_scopes

    graph = _graph_dict(project_dir)
    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    return "comic" in active_project_scopes(config, str(project.get("scope") or ""))


def build_pipeline_job_command(
    *,
    executable: str,
    project_id: str,
    target_phase: int,
    operation: str = "",
    skeleton_only: bool = False,
    project_dir: Path | None = None,
) -> list[str]:
    if project_dir is None:
        raise ValueError("project_dir is required to build a pipeline job command")
    config_path = project_dir / "source_files" / "onboarding_config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    command = [
        executable,
        "-m",
        "pipeline.ensemble.worker_bridge",
        "--project-dir",
        str(project_dir),
        "--project-id",
        project_id,
        "--target-phase",
        str(target_phase),
    ]
    if operation in PIPELINE_OPERATIONS:
        command.extend(["--operation", operation])
    if skeleton_only:
        command.append("--skeleton-only")
    # Per-scope phase-6 ladder: video scopes render clips and ship the
    # final export; the comic scope renders pages and ships the comic
    # export. worker_bridge derives the child plan from these flags —
    # comic-only mixes drop the clip render but keep the export
    # (render_export assembles the pages zip + PDF).
    if target_phase == 6:
        if _video_render_scope_active(project_dir, config):
            command.append("--compat-through-export")
        if _comic_render_scope_active(project_dir, config):
            command.append("--comic-pages")
    return command


def pipeline_job_status_from_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    status = str(row.get("status") or "").strip().lower()
    if not status:
        return None
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    return {
        "status": status,
        "updated_at": str(row.get("updated_at") or ""),
        "message": str(row.get("message") or ""),
        "payload": payload,
        "cancel_requested": bool(row.get("cancel_requested")),
    }


def parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def queue_completion_covers_dirty_state(
    row: dict[str, Any] | None,
    *,
    target_phase: int,
    invalidations: dict[str, Any],
) -> bool:
    if str((row or {}).get("status") or "").strip().lower() != "complete":
        return False
    try:
        completed_target = int((row or {}).get("target_phase") or 0)
    except (TypeError, ValueError):
        completed_target = 0
    if completed_target < target_phase:
        return False

    completed_at = parse_utc_datetime(
        (row or {}).get("updated_at")
        or (row or {}).get("completed_at")
        or (row or {}).get("created_at")
    )
    if completed_at is None:
        return False

    for key, payload in (invalidations or {}).items():
        text_key = str(key)
        if not text_key.startswith("phase_") or not text_key[6:].isdigit():
            continue
        phase_number = int(text_key.split("_", 1)[1])
        if phase_number > target_phase:
            continue
        dirty_at = parse_utc_datetime((payload or {}).get("dirtyAt"))
        if dirty_at is None or dirty_at > completed_at:
            return False
    return True
