"""Workspace pipeline phase status and progress helpers."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.frame_contract import frame_is_ready
from web.workspace_entities import (
    _completed_reference_entity_count,
    _expected_reference_entity_count,
)
from web.workspace_graph_data import load_workspace_graph_data as _graph_data
from web.workspace_media import (
    _resolve_existing_rel_path,
    _resolve_frame_image_rel,
    _resolve_frame_video_rel,
)
from web.workspace_state import (
    _normalize_pipeline_invalidations,
    dirty_pipeline_phases,
    load_json,
    load_workspace_state,
    read_text,
)
from web.workspace_timeline import _materialized_manifest_frames
from web.workspace_utils import _safe_int


# Workflow-status copy and phase bands. Generic to the product ladder (not to
# any one story model); moved here verbatim when the graph-v5 progress reader
# was retired.
STATUS_MESSAGES = {
    "onboarding": "Setting up your project...",
    "skeleton_review": "Story outline ready for review.",
    "generating_assets": "Building spatial world and preparing references...",
    "entity_review": "Upload your own reference images, or continue to auto-generate the missing ones.",
    "generating_references": "Rendering cast, prop, and location references...",
    "reference_review": "References ready for review.",
    "generating_script": "Authoring scene beats...",
    "script_review": "Script ready for review.",
    "generating_frames": "Rendering Story Atom frame images...",
    "timeline_review": "Frame images ready for review.",
    "generating_video": "Rendering video clips...",
    "video_review": "Video ready for review.",
    "generating_export": "Assembling final deliverables...",
    "complete": "Production complete.",
}

# Statuses whose default copy describes work only a frame-rendering scope does.
# A comic's phase 5 lays out pages and draws nothing, and its phase 6 renders
# pages rather than clips, so the shared strings named a pass the scope never
# runs ("Rendering Story Atom frame images..." while it was laying out an
# issue). Only the statuses that actually differ are overridden.
COMIC_STATUS_MESSAGES = {
    "generating_script": "Laying out the issue...",
    "generating_frames": "Composing pages and panels...",
    "timeline_review": "Page layout ready for review.",
    "generating_video": "Drawing comic pages...",
    "video_review": "Pages ready for review.",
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
    "video_review": 6,
    "generating_export": 7,
    "complete": 7,
}


def status_message(status: str, *, renders_comic: bool = False, renders_video: bool = True) -> str:
    """The lane message for one status, in the vocabulary of the active scope.

    Comic-only mixes take COMIC_STATUS_MESSAGES; a mix that also ships film or
    a trailer keeps the shared copy, because those passes really do run.
    """
    if renders_comic and not renders_video:
        return COMIC_STATUS_MESSAGES.get(status, STATUS_MESSAGES[status])
    return STATUS_MESSAGES[status]


def _project_scopes(project_dir: Path) -> set[str]:
    from pipeline.project_runtime_config import (
        project_scopes_from_config,
        read_onboarding_config,
    )

    try:
        return set(project_scopes_from_config(read_onboarding_config(project_dir)))
    except Exception:  # noqa: BLE001 - status copy must survive a damaged config
        return set()


def _project_renders_comic(project_dir: Path) -> bool:
    return "comic" in _project_scopes(project_dir)


def _project_renders_video(project_dir: Path) -> bool:
    scopes = _project_scopes(project_dir)
    # An unreadable/absent scope list keeps the shared film copy, which is what
    # every scope but comic-only wants.
    return not scopes or bool(scopes & {"film", "short_story", "trailer"})


def _manifest_export_path(manifest: dict[str, Any]) -> str | None:
    project = manifest.get("project") if isinstance(manifest.get("project"), dict) else {}
    value = project.get("exportPath") or manifest.get("exportPath")
    text = str(value or "").strip()
    return text or None


def _frame_intent_count(project_dir: Path) -> int:
    payload = load_json(project_dir / "creative_output" / "frame_intent.json", {})
    if not isinstance(payload, dict):
        return 0
    return sum(1 for key, value in payload.items() if str(key).strip() and isinstance(value, dict))


def pipeline_artifact_progress(
    project_dir: Path,
    manifest: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        if story_atom.ready:
            facts = story_atom.gate_facts()
            expected = len(story_atom.frames())
            composed = sum(
                1 for picture in story_atom.frames() if story_atom.image_available(picture.cid)
            )
            return {
                "expectedFrameCount": expected,
                "composedFrameCount": composed,
                "clipCount": int(facts["rendered_clip_count"]),
                "expectedTransitionCount": 0,
                "transitionCount": 0,
                "hasAnyComposedFrames": composed > 0,
                "hasAnyClips": bool(facts["clips_started"]),
                "allComposedFramesReady": expected > 0 and composed >= expected,
                "allClipsReady": bool(facts["clips_complete"]),
                "allTransitionsTracked": True,
            }
    except Exception:  # noqa: BLE001 - legacy projects retain the old reader
        pass
    graph_data = graph if graph is not None else _graph_data(project_dir)
    manifest_frames = _materialized_manifest_frames(manifest, graph_data)
    # Skeleton-era projects materialize frames into frame_intent.json before
    # the graph / project_manifest.frames list exists. Once the runtime graph
    # has a materialized frame list, it is canonical: frame_intent contains
    # planning alternates and must not double the delivery denominator.
    expected_frame_count = len(manifest_frames) or _frame_intent_count(project_dir)

    composed_frame_count = 0
    clip_count = 0
    for frame in manifest_frames:
        frame_id = str(frame.get("frameId") or "").strip()
        if not frame_id:
            continue
        if _resolve_frame_image_rel(
            project_dir,
            frame_id,
            frame.get("generatedImagePath"),
            storage_object_path=frame.get("storage_object_path"),
        ):
            composed_frame_count += 1
        video_path_declared = frame.get("videoPath")
        clip_rel = _resolve_frame_video_rel(
            project_dir,
            frame_id,
            video_path_declared,
            storage_object_path=frame.get("video_storage_object_path"),
        )
        if clip_rel or str(video_path_declared or "").strip():
            clip_count += 1

    # Legacy phase6 transition tracking is retired with the manifest lineage;
    # the graph-v5 clip plan carries no separate transition ledger. Keys stay
    # for read-model compatibility with zeroed/neutral values.
    return {
        "expectedFrameCount": expected_frame_count,
        "composedFrameCount": composed_frame_count,
        "clipCount": clip_count,
        "expectedTransitionCount": 0,
        "transitionCount": 0,
        "hasAnyComposedFrames": composed_frame_count > 0,
        "hasAnyClips": clip_count > 0,
        "allComposedFramesReady": expected_frame_count > 0 and composed_frame_count >= expected_frame_count,
        "allClipsReady": expected_frame_count > 0 and clip_count >= expected_frame_count,
        "allTransitionsTracked": True,
    }


def _phase_checkpoint_path(project_dir: Path, phase_number: int) -> Path:
    return project_dir / "logs" / "pipeline" / f"phase_{int(phase_number)}_checkpoint.json"


def load_phase_checkpoint(project_dir: Path, phase_number: int) -> dict[str, Any]:
    data = load_json(_phase_checkpoint_path(project_dir, phase_number), {})
    return data if isinstance(data, dict) else {}


def _safe_ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return max(0.0, min(1.0, numerator / denominator))


# User-facing progress bands. These are aligned to approval checkpoints,
# not raw wall-clock minutes:
# phase 0   onboard        ->  0-5%
# phase 1   creative outline ->  5-20%   (creative outline review parks here)
# phase 2   REP writing      -> 20-30%
# phase 3   graphing         -> 30-42%   (graph review parks here)
# phase 4   references       -> 42-58%   (reference image review parks here)
# phase 5   frames           -> 58-75%   (frame review parks here)
# phase 6   video clips + transitions -> 75-95%
# phase 7   export           -> 95-100%
PHASE_SEGMENTS: tuple[dict[str, Any], ...] = (
    {"key": "0", "phase": 0, "weight": 5},
    {"key": "1", "phase": 1, "weight": 15},
    {"key": "2", "phase": 2, "weight": 10},
    {"key": "3", "phase": 3, "weight": 12},
    {"key": "4", "phase": 4, "weight": 16},
    {"key": "5", "phase": 5, "weight": 17},
    {"key": "6", "phase": 6, "weight": 20},
    {"key": "7", "phase": 7, "weight": 5},
)
PHASE_WEIGHTS: dict[int, int] = {
    phase: sum(int(segment["weight"]) for segment in PHASE_SEGMENTS if int(segment["phase"]) == phase)
    for phase in range(8)
}
CHECKPOINT_PROGRESS = {
    "skeleton_review": 20,
    "entity_review": 42,
    "reference_review": 58,
    "script_review": 66,
    "timeline_review": 75,
    "video_review": 92,
    "complete": 100,
}


def _phase_weight_cumulative(phase_number: int) -> tuple[int, int]:
    """Return the (low, high) cumulative % bound for `phase_number`.

    low = sum of weights of all phases strictly before this one
    high = low + this phase's weight

    Each phase has one segment in the 8-phase pipeline.
    """
    phase = int(phase_number)
    matching_indexes = [
        idx for idx, segment in enumerate(PHASE_SEGMENTS) if int(segment["phase"]) == phase
    ]
    if not matching_indexes:
        return 0, 0
    low = sum(int(segment["weight"]) for segment in PHASE_SEGMENTS[: matching_indexes[0]])
    high = sum(int(segment["weight"]) for segment in PHASE_SEGMENTS[: matching_indexes[-1] + 1])
    return low, high


def _phase_1_progress_value(subprogress: float) -> int:
    """Legacy helper for the prose band, now Phase 2 (20-30)."""
    clamped = max(0.0, min(1.0, float(subprogress)))
    return int(round(CHECKPOINT_PROGRESS["skeleton_review"] + (10 * clamped)))


def _phase_progress_value(phase_number: int, subprogress: float) -> int:
    """Project-level 0-100 progress given which phase is active and
    how far through it we are. `subprogress` in [0.0, 1.0]."""
    low, high = _phase_weight_cumulative(phase_number)
    clamped = max(0.0, min(1.0, float(subprogress)))
    return int(round(low + (high - low) * clamped))


# CONCURRENCY_ROADMAP F3 — structured sub-progress. Exposed alongside
# the 0-100 progress integer so the UI can render "17/26 frames" next
# to the bar without string-parsing the `message` field. Kinds map 1:1
# to the artifact counters in _active_phase_detail.
_SUB_PROGRESS_KIND_BY_PHASE: dict[int, str] = {
    2: "scenes_written",
    3: "frame_contracts",
    4: "reference_entities",
    5: "frames_composed",
    6: "clips_rendered",
}


def _phase_1_scene_state(project_dir: Path, checkpoint: dict[str, Any]) -> tuple[int, int, bool, bool]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    scenes_dir = project_dir / "creative_output" / "scenes"

    expected_scene_count = _safe_int(checkpoint.get("expected_scene_count"), 0)
    if expected_scene_count <= 0 and skeleton_path.exists():
        skeleton_text = read_text(skeleton_path, "")
        header_matches = {
            int(match)
            for match in re.findall(r"^\s*(?:#+\s*)?(?:SCENE|Scene)\s+(\d+)\b", skeleton_text, re.MULTILINE)
        }
        if header_matches:
            expected_scene_count = len(header_matches)
        else:
            expected_scene_count = len(re.findall(r"^///(?:BEAT|SCENE):\s*", skeleton_text, re.MULTILINE))

    completed_scene_count = _safe_int(checkpoint.get("completed_scene_count"), 0)
    if completed_scene_count <= 0 and scenes_dir.exists():
        completed_scene_count = len(
            [
                path
                for path in scenes_dir.glob("scene_*_draft.md")
                if path.is_file() and path.stat().st_size >= 200
            ]
        )

    skeleton_exists = bool(checkpoint.get("skeleton_exists")) or (
        skeleton_path.exists() and skeleton_path.stat().st_size > 0
    )
    creative_output_exists = bool(checkpoint.get("creative_output_exists")) or (
        creative_output_path.exists() and creative_output_path.stat().st_size > 1000
    )
    return expected_scene_count, completed_scene_count, skeleton_exists, creative_output_exists


def _lookup_nested(data: dict[str, Any], *paths: tuple[str, ...]) -> Any:
    for path in paths:
        current: Any = data
        matched = True
        for segment in path:
            if not isinstance(current, dict) or segment not in current:
                matched = False
                break
            current = current.get(segment)
        if matched:
            return current
    return None


def _frame_has_core_enrichment(frame: dict[str, Any]) -> bool:
    # Single source of truth for "frame is ready" lives in
    # `pipeline.frame_contract`. The previous local implementation gated on
    # `action_summary`, `video_optimized_prompt_block`, and
    # `visual_flow_element`, which are `exclude=True` on the FrameNode model
    # and therefore never survive a graph save/load cycle. That guaranteed
    # any cached graph would fail this check and roll the workspace back,
    # producing an infinite loop with the pipeline fast-path.
    return frame_is_ready(frame)


def _sub_progress(phase_number: int, done: int, expected: int) -> dict[str, Any] | None:
    """Return the structured sub-progress dict for an enumerable phase.

    None when the phase isn't enumerable (phase 0 verify, phase 7 export
    without per-item subdivision) or when `expected <= 0` (kicks before
    we know the target count). Frontend uses this to render "17/26
    frames" next to the bar — no more string-parsing the message.
    """
    kind = _SUB_PROGRESS_KIND_BY_PHASE.get(int(phase_number))
    if not kind or int(expected) <= 0:
        return None
    return {
        "kind": kind,
        "done": max(0, int(done)),
        "expected": int(expected),
    }


def _pipeline_job_stalled_seconds(status_hint: dict[str, Any]) -> int | None:
    """Return the age in seconds of the `updated_at` field on a
    `morpheuswire_pipeline_jobs` row, or None when it can't be parsed.

    Used by `_active_phase_detail` to decide whether a running job has
    gone silent for so long that the workspace should render a
    "stalled — investigating" indicator instead of the frozen progress
    bar. Graph-state-persistence 2026-04-23 / Fix 1.
    """
    raw = status_hint.get("updated_at")
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        updated_dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if updated_dt.tzinfo is None:
        updated_dt = updated_dt.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - updated_dt).total_seconds()
    if age < 0:
        return 0
    return int(age)


def _active_phase_detail(
    project_dir: Path,
    manifest: dict[str, Any],
    active_phase: int,
    graph: dict[str, Any] | None = None,
    pipeline_job_status: dict[str, Any] | None = None,
) -> tuple[int, str, dict[str, Any] | None]:
    """Return (progress, message, sub_progress) for the active phase.

    `sub_progress` is a structured {kind, done, expected} dict for
    enumerable phases (1/2/3/4/5 — scenes, frames, references, composed
    frames, clips) or None otherwise. Frontend reads this instead of
    regexing the message string.

    When `pipeline_job_status` is provided (expected shape:
    ``{"status": str, "updated_at": str, "message": str,
    "payload": {"failure_cause": str | None, "circuit_breaker": {...}}}``)
    the function honours `morpheuswire_pipeline_jobs.status` per Pillar 2.4B
    of `docs/03-runbooks/Deploy.md` and the workflow ledger
    contract in `docs/01-architecture/Observability.md`:

    * ``status == "error"`` → progress pinned at end-of-active-phase,
      message set to the structured execution contract's safe display copy,
      and a structured ``{"kind": "failure", "retryable": True,
      "lastFailureMessage": <message>}`` sentinel so the workspace can
      swap the frozen progress bar for a red failure badge + Retry CTA.
    * ``status == "running"`` with ``updated_at`` older than 60 s → keep
      the computed progress but override the message with
      ``"Build appears stalled — investigating..."`` and a
      ``{"kind": "stalled", "stalledForSeconds": ...}`` sentinel so the
      UI can render an amber pulsing indicator.

    When `pipeline_job_status` is None (default) the behaviour is
    identical to the pre-Fix-1 implementation — every existing caller
    that passes no job-status dict sees zero change.
    """
    status_hint = pipeline_job_status if isinstance(pipeline_job_status, dict) else None
    if status_hint is not None:
        status_value = str(status_hint.get("status") or "").strip().lower()
        cancel_flag = bool(status_hint.get("cancel_requested"))
        execution = (
            status_hint.get("execution")
            if isinstance(status_hint.get("execution"), dict)
            else {}
        )
        safe_message = str(execution.get("displayMessage") or "").strip()
        # Pause-vs-fail split. A user cancel can land on the row in two
        # shapes:
        #   1. status="cancel_requested" (mid-flight — worker hasn't
        #      finalized yet)
        #   2. status="error" + cancel_requested=True (finalized — see
        #      workers/supabase_pipeline_worker.py ~L2007)
        # Both are user-initiated and should render yellow Paused with
        # a Resume CTA, NOT red Failed with Retry.
        if status_value == "cancel_requested" or (status_value == "error" and cancel_flag):
            return (
                _phase_progress_value(active_phase, 1.0),
                safe_message or "Generation is paused.",
                {
                    "kind": "paused",
                    "retryable": True,
                    "lastMessage": safe_message or "Generation is paused.",
                },
            )
        if status_value == "error":
            failure_message = safe_message or "This step stopped before it finished."
            return (
                _phase_progress_value(active_phase, 1.0),
                failure_message,
                {
                    "kind": "failure",
                    "retryable": bool(execution.get("retryable", True)),
                    "lastFailureMessage": failure_message,
                },
            )

    progress, message, sub = _compute_active_phase_detail(
        project_dir, manifest, active_phase, graph
    )

    if status_hint is not None:
        status_value = str(status_hint.get("status") or "").strip().lower()
        if status_value == "running":
            stalled_seconds = _pipeline_job_stalled_seconds(status_hint)
            if stalled_seconds is not None and stalled_seconds > 60:
                return (
                    progress,
                    "Build appears stalled — investigating...",
                    {
                        "kind": "stalled",
                        "stalledForSeconds": int(stalled_seconds),
                    },
                )

    return progress, message, sub


def _compute_active_phase_detail(
    project_dir: Path,
    manifest: dict[str, Any],
    active_phase: int,
    graph: dict[str, Any] | None = None,
) -> tuple[int, str, dict[str, Any] | None]:
    """Deterministic-from-disk progress computation.

    Factored out of `_active_phase_detail` so the new
    `pipeline_job_status` gate defined by the workflow ledger contract can
    wrap this pure on-disk pass without churning the
    existing per-phase early-return ladder. Behaviour must match the
    pre-Fix-1 implementation byte-for-byte when the workspace is not
    consulting `morpheuswire_pipeline_jobs`.
    """
    graph_data = graph if graph is not None else _graph_data(project_dir)

    if active_phase == 0:
        return _phase_progress_value(0, 0.5), "Setting up your project...", None

    if active_phase == 1:
        checkpoint = load_phase_checkpoint(project_dir, 1)
        stage = str(checkpoint.get("stage") or "").strip().lower()
        skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
        manifest_doc = project_dir / "creative_output" / "manifest.md"
        skeleton_exists = (
            (skeleton_path.exists() and skeleton_path.stat().st_size > 0)
            or (manifest_doc.exists() and manifest_doc.stat().st_size > 0)
        )
        bible_ready = all(
            (project_dir / "bible" / name).exists()
            for name in ("bible_cast.json", "bible_locations.json", "bible_props.json", "bible_summary.json")
        )
        scene_packs_ready = (project_dir / "scene_packs" / "manifest.json").exists()
        if skeleton_exists and bible_ready and scene_packs_ready:
            return _phase_progress_value(1, 0.98), "Story outline ready for review.", None
        if skeleton_exists or stage == "skeleton_complete":
            return _phase_progress_value(1, 0.75), "Organizing characters and scenes...", None
        if stage == "phase_1_start":
            return _phase_progress_value(1, 0.08), "Drafting the story outline...", None
        return _phase_progress_value(1, 0.15), "Drafting the story outline...", None

    if active_phase == 2:
        checkpoint = load_phase_checkpoint(project_dir, 2) or load_phase_checkpoint(project_dir, 1)
        stage = str(checkpoint.get("stage") or "").strip().lower()
        manifest_doc = project_dir / "creative_output" / "manifest.md"
        if manifest_doc.exists() and manifest_doc.stat().st_size > 0:
            return _phase_progress_value(2, 0.9), "Running Stage 2 frame contracts...", None
        expected_scene_count, completed_scene_count, skeleton_exists, creative_output_exists = _phase_1_scene_state(
            project_dir,
            checkpoint,
        )
        ratio = _safe_ratio(completed_scene_count, expected_scene_count)
        sub = _sub_progress(2, completed_scene_count, expected_scene_count)

        if stage in {"assembly_complete", "assembly_rebuilt"} or (
            creative_output_exists and expected_scene_count > 0 and completed_scene_count >= expected_scene_count
        ):
            return _phase_progress_value(2, 0.95), "Stitching scenes together...", sub
        if skeleton_exists and expected_scene_count > 0:
            if completed_scene_count < expected_scene_count:
                return (
                    _phase_progress_value(2, ratio),
                    f"Writing scene {completed_scene_count + 1} of {expected_scene_count}...",
                    sub,
                )
            return _phase_progress_value(2, 0.9), "Stitching scenes together...", sub
        return _phase_progress_value(2, 0.12), "Writing scenes...", sub

    if active_phase == 3:
        frames = graph_data.get("frames") if isinstance(graph_data.get("frames"), dict) else {}
        frame_count = len(frames)
        enriched_count = sum(1 for frame in frames.values() if isinstance(frame, dict) and _frame_has_core_enrichment(frame))
        sub = _sub_progress(3, enriched_count, frame_count)
        if frame_count > 0:
            ratio = _safe_ratio(enriched_count, frame_count)
            if enriched_count < frame_count:
                return (
                    _phase_progress_value(3, 0.2 + (0.65 * ratio)),
                    f"Detailing shots ({enriched_count} of {frame_count})...",
                    sub,
                )
            # All frames carry the canonical fields. The remaining graphing
            # steps (tagging, continuity, prompt materialization) used to
            # share one "Finalizing..." label and go silent for 35-80s;
            # fan them out from filesystem + graph signals so the UI can
            # narrate which sub-step is running.
            direction_count = sum(
                1
                for frame in frames.values()
                if isinstance(frame, dict)
                and str(frame.get("shot_description") or "").strip()
            )
            dialogue_ready = (project_dir / "dialogue.json").exists()
            prompts_dir = project_dir / "frames" / "prompts"
            prompts_ready = prompts_dir.is_dir() and any(prompts_dir.glob("*_image.json"))
            if direction_count < frame_count:
                return (
                    _phase_progress_value(3, 0.86),
                    f"Refining shot direction ({direction_count} of {frame_count})...",
                    sub,
                )
            if not dialogue_ready:
                return _phase_progress_value(3, 0.9), "Checking continuity...", sub
            if not prompts_ready:
                return _phase_progress_value(3, 0.94), "Preparing visuals...", sub
            return _phase_progress_value(3, 0.97), "Preparing visuals...", sub
        # No frames yet — scene count is not a progress signal during
        # Phase 3 (scenes were written in Phase 2); don't imply it is.
        return _phase_progress_value(3, 0.12), "Building the shot list...", None

    if active_phase == 4:
        reference_expected = _expected_reference_entity_count(project_dir, manifest, graph_data)
        reference_ready = _completed_reference_entity_count(project_dir, manifest, graph_data)
        sub = _sub_progress(4, reference_ready, reference_expected)
        if reference_expected > 0:
            ratio = _safe_ratio(reference_ready, reference_expected)
            return (
                _phase_progress_value(4, ratio),
                f"Generating references ({reference_ready} of {reference_expected})...",
                sub,
            )
        return _phase_progress_value(4, 0.6), "Generating references...", None

    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph_data)
    expected_frame_count = _safe_int(artifact_progress.get("expectedFrameCount"), 0)

    if active_phase == 5:
        composed_frame_count = _safe_int(artifact_progress.get("composedFrameCount"), 0)
        sub = _sub_progress(5, composed_frame_count, expected_frame_count)
        if expected_frame_count > 0:
            ratio = _safe_ratio(composed_frame_count, expected_frame_count)
            phase_five = ((manifest.get("phases") or {}).get("phase_5") or {})
            phase_five_complete = str(phase_five.get("status") or "").strip().lower() == "complete"
            if phase_five_complete and composed_frame_count < expected_frame_count:
                # Phase 5 was already approved/advanced once and we're
                # healing partial artifacts. Keep the progress bar in the
                # late-phase band instead of snapping back to the start.
                ratio = 0.6 + (0.4 * ratio)
            return (
                _phase_progress_value(5, ratio),
                f"Composing frames ({composed_frame_count} of {expected_frame_count})...",
                sub,
            )
        return _phase_progress_value(5, 0.4), "Composing frames...", None

    if active_phase == 6:
        clip_count = _safe_int(artifact_progress.get("clipCount"), 0)
        expected_transition_count = _safe_int(artifact_progress.get("expectedTransitionCount"), 0)
        transition_count = _safe_int(artifact_progress.get("transitionCount"), 0)
        if expected_frame_count > 0:
            if clip_count < expected_frame_count:
                ratio = _safe_ratio(clip_count, expected_frame_count)
                sub = _sub_progress(6, clip_count, expected_frame_count)
                return (
                    _phase_progress_value(6, ratio),
                    f"Rendering video clips ({clip_count} of {expected_frame_count})...",
                    sub,
                )
            if expected_transition_count > 0:
                total_units = expected_frame_count + expected_transition_count
                completed_units = expected_frame_count + transition_count
                sub = {
                    "kind": "clip_transitions_rendered",
                    "done": transition_count,
                    "expected": expected_transition_count,
                }
                return (
                    _phase_progress_value(6, _safe_ratio(completed_units, total_units)),
                    f"Rendering clip transitions ({transition_count} of {expected_transition_count})...",
                    sub,
                )
            sub = _sub_progress(6, clip_count, expected_frame_count)
            return (
                _phase_progress_value(6, 1.0),
                f"Rendering video clips ({clip_count} of {expected_frame_count})...",
                sub,
            )
        return _phase_progress_value(6, 0.4), "Rendering video clips...", None

    final_export = _resolve_existing_rel_path(
        project_dir,
        [
            "video/export/*_final.mp4",
            "video/export/*_final.mov",
            "video/export/*_final.webm",
            "video/export/*.mp4",
            "video/export/*.mov",
            "video/export/*.webm",
        ],
        _manifest_export_path(manifest),
    )
    if final_export:
        return _phase_progress_value(7, 1.0), "Export complete.", None
    return _phase_progress_value(7, 0.55), "Exporting your film...", None


def pipeline_runtime_progress(
    project_dir: Path,
    manifest: dict[str, Any],
    target_phase: int,
    pipeline_job_status: dict[str, Any] | None = None,
    completion_state: dict[int, bool] | None = None,
) -> dict[str, Any]:
    """Canonical 0-100 project progress + active phase + sub-progress.

    CONCURRENCY_ROADMAP F1/F2/F3:
      - Uses monotonic cumulative phase bands that match the review
        gates users see in the product. A half-written narrative pass
        reads materially underway instead of ~5%, while later repair
        runs stay in their late-phase bands rather than snapping back
        to the start of the pipeline.
      - Keeps the true 0-100 range. A fully-exported project reads
        100%.
      - Returns a structured `subProgress: {kind, done, expected}` so
        the UI can render "17/26 frames" without string-parsing the
        `message`.

    `pipeline_job_status` is the optional
    `morpheuswire_pipeline_jobs` row (or an equivalent dict shape) that
    matches the active phase. When supplied, `_active_phase_detail`
    will surface failure / stalled sentinels via `subProgress.kind`
    per the workflow ledger contract. The
    caller is responsible for looking the row up at most once per
    workspace snapshot and forwarding it here — the function itself
    performs no Supabase I/O.
    """
    from web.workspace_progress_storyatom import derive_storyatom_status

    # This helper describes the requested execution, not the furthest artifact
    # left by a prior run. A repaired outline cannot be rendering references.
    if int(target_phase) == 1:
        job = pipeline_job_status or {}
        if str(job.get("status") or "").lower() == "complete":
            return {"activePhase": 1, "progress": 20,
                    "message": "Story outline ready for review.", "subProgress": None}
        terminal = str(job.get("status") or "").lower() in {"error", "failed", "cancelled"}
        return {
            "activePhase": 1,
            "progress": min(19, max(0, int(job.get("progress") or 5))),
            "message": str(job.get("message") or "Story authoring stopped.") if terminal else "Authoring your story...",
            "subProgress": {"kind": "failure"} if terminal else None,
        }

    workspace_state = load_workspace_state(project_dir)
    story_atom_status = derive_storyatom_status(
        project_dir, workspace_state.get("approvals") or {}
    )
    if story_atom_status is not None:
        status, progress = story_atom_status
        return {
            "activePhase": STATUS_ACTIVE_PHASE[status],
            "progress": progress,
            "message": status_message(
                status,
                renders_comic=_project_renders_comic(project_dir),
                renders_video=_project_renders_video(project_dir),
            ),
            "subProgress": None,
        }

    completion_state = completion_state or phase_completion_state(project_dir, manifest)
    dirty_phases = set(phase for phase in dirty_pipeline_phases(project_dir) if phase <= int(target_phase))
    active_phase = int(target_phase)

    for phase_number in range(int(target_phase) + 1):
        if phase_number not in dirty_phases and completion_state.get(phase_number):
            continue
        active_phase = phase_number
        break
    else:
        # All phases through target are complete.
        progress, message, sub_progress = _active_phase_detail(
            project_dir,
            manifest,
            active_phase,
            pipeline_job_status=pipeline_job_status,
        )
        if int(target_phase) >= 7:
            # Pipeline's done end-to-end; expose a clean 100%.
            progress = 100
            message = message or "Pipeline complete."
        return {
            "activePhase": active_phase,
            "progress": int(max(0, min(100, progress))),
            "message": message,
            "subProgress": sub_progress,
        }

    progress, message, sub_progress = _active_phase_detail(
        project_dir,
        manifest,
        active_phase,
        pipeline_job_status=pipeline_job_status,
    )
    return {
        "activePhase": active_phase,
        "progress": int(max(0, min(100, progress))),
        "message": message,
        "subProgress": sub_progress,
    }


def phase_completion_state(project_dir: Path, manifest: dict[str, Any]) -> dict[int, bool]:
    phases = manifest.get("phases") or {}
    graph = _graph_data(project_dir)
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)
    reference_expected = _expected_reference_entity_count(project_dir, manifest, graph)
    reference_ready = _completed_reference_entity_count(project_dir, manifest, graph)
    final_export = _resolve_existing_rel_path(
        project_dir,
        [
            "video/export/*_final.mp4",
            "video/export/*_final.mov",
            "video/export/*_final.webm",
            "video/export/*.mp4",
            "video/export/*.mov",
            "video/export/*.webm",
        ],
        _manifest_export_path(manifest),
    )

    # The manifest file is one of two independent sources of truth about
    # phase completion (the other is the graph + Supabase Storage asset
    # set). In production, the web pod's scaffold rehydrate can pull a
    # stale `_fs/project_manifest.json` — e.g. the stub written right
    # after create_project, before the worker managed to flush an updated
    # copy — while the DB graph snapshot and `morpheuswire_project_assets`
    # rows already prove every phase has landed. In that window,
    # strictly requiring `manifest.phase_N.status == 'complete'` caused
    # `_next_pipeline_target` to return ("preproduction_build", 3) on
    # every project open, respawning Phase 3 and thrashing the worker.
    #
    # Trust the artifact evidence from the graph as a second, authoritative
    # proof. For each phase we compute a pair of signals:
    #   - manifest says complete?  (the fast path when the file is fresh)
    #   - do the artifacts on Supabase Storage prove completion?
    # A phase is considered complete if either is true. Implicit-complete
    # phases (0/1 proven by Phase 2 artifacts existing; 2 proven by the
    # graph being non-empty) mirror the pipeline's own resume logic
    # (pipeline/orchestrator.py Phase 3a uses the same "graph has content" signal
    # to skip the parser).
    has_graph_content = bool(
        (graph.get("frames") if isinstance(graph, dict) else None)
        or (graph.get("cast") if isinstance(graph, dict) else None)
        or (graph.get("locations") if isinstance(graph, dict) else None)
    )
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc_path = project_dir / "creative_output" / "manifest.md"
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    bible_complete_via_artifacts = all(
        (project_dir / "bible" / name).exists()
        for name in ("bible_cast.json", "bible_locations.json", "bible_props.json", "bible_summary.json")
    )
    scene_packs_complete_via_artifacts = (project_dir / "scene_packs" / "manifest.json").exists()
    phase1_outline_via_artifacts = (
        (
            skeleton_path.exists()
            and skeleton_path.stat().st_size > 0
            and bible_complete_via_artifacts
            and scene_packs_complete_via_artifacts
        )
        or (manifest_doc_path.exists() and manifest_doc_path.stat().st_size > 0)
    )
    phase2_prose_via_artifacts = (
        creative_output_path.exists()
        and creative_output_path.stat().st_size > 1000
    )

    # Phase-3 completion requires every frame to carry direct shot prose.
    # The cinematic tag wrapper was legacy; the canonical enrichment signal is
    # now FrameNode.shot_description.
    phase3_enriched_via_graph = False
    if isinstance(graph, dict):
        frames_dict = graph.get("frames")
        if isinstance(frames_dict, dict) and frames_dict:
            phase3_enriched_via_graph = all(
                bool(
                    isinstance(frame, dict)
                    and str(frame.get("shot_description") or "").strip()
                )
                for frame in frames_dict.values()
            )
    refs_complete_via_artifacts = (
        reference_expected > 0 and reference_ready >= reference_expected
    )
    frames_complete_via_artifacts = (
        int(artifact_progress["expectedFrameCount"] or 0) > 0
        and artifact_progress["allComposedFramesReady"]
    )
    clips_complete_via_artifacts = (
        int(artifact_progress["expectedFrameCount"] or 0) > 0
        and artifact_progress["allClipsReady"]
    )

    state: dict[int, bool] = {}
    for phase_number in range(8):
        phase = phases.get(f"phase_{phase_number}", {}) or {}
        manifest_complete = str(phase.get("status") or "").strip().lower() == "complete"

        if phase_number == 0:
            state[phase_number] = manifest_complete or has_graph_content
        elif phase_number == 1:
            # Phase 1 produces the outline skeleton plus Bible and Scene Packs.
            state[phase_number] = manifest_complete or phase1_outline_via_artifacts or has_graph_content
        elif phase_number == 2:
            # Phase 2 writes the scene drafts and assembled creative output.
            state[phase_number] = manifest_complete or phase2_prose_via_artifacts or has_graph_content
        elif phase_number == 3:
            # Phase 3 fills and enriches the graph.
            state[phase_number] = manifest_complete or phase3_enriched_via_graph
        elif phase_number == 4:
            if reference_expected <= 0:
                # Nothing to produce — whatever the manifest says wins.
                state[phase_number] = manifest_complete
            else:
                state[phase_number] = (
                    manifest_complete and reference_ready >= reference_expected
                ) or refs_complete_via_artifacts
        elif phase_number == 5:
            if int(artifact_progress["expectedFrameCount"] or 0) <= 0:
                state[phase_number] = manifest_complete
            else:
                state[phase_number] = (
                    manifest_complete and artifact_progress["allComposedFramesReady"]
                ) or frames_complete_via_artifacts
        elif phase_number == 6:
            if int(artifact_progress["expectedFrameCount"] or 0) <= 0:
                state[phase_number] = manifest_complete
            else:
                state[phase_number] = (
                    manifest_complete and artifact_progress["allClipsReady"]
                ) or clips_complete_via_artifacts
        elif phase_number == 7:
            state[phase_number] = manifest_complete or bool(final_export)
        else:
            state[phase_number] = manifest_complete

    return state


def is_phase_artifact_complete(project_dir: Path, manifest: dict[str, Any], phase_number: int) -> bool:
    return bool(phase_completion_state(project_dir, manifest).get(int(phase_number), False))


def _approval_ladder_flags(approvals: dict[str, Any]) -> dict[str, bool]:
    approvals = approvals or {}
    video = bool(approvals.get("videoApprovedAt"))
    timeline = bool(approvals.get("timelineApprovedAt") or video)
    script = bool(approvals.get("scriptApprovedAt") or timeline)
    references = bool(approvals.get("referencesApprovedAt") or script)
    pre_assets = bool(approvals.get("preAssetsApprovedAt") or references)
    skeleton = bool(approvals.get("skeletonApprovedAt") or pre_assets)
    return {
        "skeleton": skeleton,
        "pre_assets": pre_assets,
        "references": references,
        "script": script,
        "timeline": timeline,
        "video": video,
    }


def resolve_dirty_phase_status(
    approvals: dict[str, Any],
    dirty_phases: dict[str, Any] | set[str] | list[str] | tuple[str, ...],
    artifact_progress: dict[str, Any],
    *,
    has_skeleton: bool = False,
    has_reference_assets: bool = False,
    phase_2_complete: bool = False,
    phase_3_complete: bool = False,
    pre_assets_approved: bool = False,
    has_submitted_concept: bool = False,
    phase_1_started: bool = False,
) -> str | None:
    """Resolve a project's status purely from dirty-phase + approval state.

    This is the canonical dirty-phase decision used by BOTH
    `_status_from_phase_files` (sidecar) and `derive_workflow_status`
    (web_gateway). When `pipelineInvalidations` marks a phase dirty,
    the caller must NEVER fall through to the non-dirty status logic —
    a dirty phase signals the project is being reworked, so reporting
    a stale "complete"/"timeline_review" status from leftover artifacts
    is wrong (audit finding B3).

    `dirty_phases` accepts any iterable yielding phase keys
    ("phase_1".."phase_7"); typically a normalized invalidations dict.

    Returns the status string, or None if no dirty phase applies (the
    caller should then run its normal non-dirty status logic).
    """
    approvals = approvals or {}
    approval_flags = _approval_ladder_flags(approvals)
    skeleton_gate_approved = approval_flags["skeleton"]
    pre_assets_gate_approved = bool(pre_assets_approved or approval_flags["pre_assets"])
    references_gate_approved = approval_flags["references"]
    timeline_gate_approved = approval_flags["timeline"]
    dirty_keys = set(dirty_phases) if dirty_phases else set()
    if not dirty_keys:
        return None

    dirty_preproduction = any(key in dirty_keys for key in ("phase_1", "phase_2", "phase_3"))
    dirty_phase_4 = "phase_4" in dirty_keys
    dirty_phase_5 = "phase_5" in dirty_keys
    dirty_phase_6 = "phase_6" in dirty_keys

    if dirty_preproduction:
        if skeleton_gate_approved:
            if phase_3_complete and not pre_assets_gate_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_gate_approved:
                return "generating_references"
            return "generating_assets"
        if has_skeleton:
            return "skeleton_review"
        if has_submitted_concept or phase_1_started:
            return "generating_assets"
        return "onboarding"

    if dirty_phase_6:
        if timeline_gate_approved:
            return "generating_video"
        if artifact_progress.get("allComposedFramesReady"):
            return "timeline_review"
        # B3: previously fell through to non-dirty logic, which could
        # return a stale "complete"/"generating_video" from leftover
        # clips on disk. A dirty phase MUST resolve to a status that
        # reflects the rework. If composed frames aren't ready yet
        # we walk back the gate ladder. The intermediate
        # entity_review/generating_references/generating_assets cases
        # mirror the original (correct) fall-through into the
        # skeletonApproved branch — preserving that behavior is
        # intentional; what we MUST avoid is leaking through to
        # `complete` or `generating_video`.
        if references_gate_approved:
            return "generating_frames"
        if has_reference_assets:
            return "reference_review"
        if phase_3_complete:
            if not pre_assets_gate_approved:
                return "entity_review"
            return "generating_references"
        if skeleton_gate_approved:
            if phase_3_complete and not pre_assets_gate_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_gate_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    if dirty_phase_5:
        if references_gate_approved:
            return "generating_frames"
        if has_reference_assets:
            return "reference_review"
        # B3: same fall-through bug as phase_5. A dirty phase_4
        # without referencesApprovedAt and without ready reference
        # assets means we're back at asset generation/review — not at
        # any later stage even if stale frames/clips are on disk.
        if phase_3_complete:
            if not pre_assets_gate_approved:
                return "entity_review"
            return "generating_references"
        if skeleton_gate_approved:
            if phase_3_complete and not pre_assets_gate_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_gate_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    if dirty_phase_4:
        if has_reference_assets:
            return "reference_review"
        if pre_assets_gate_approved or references_gate_approved:
            return "generating_references"
        if phase_3_complete:
            return "entity_review"
        if skeleton_gate_approved:
            if phase_3_complete and not pre_assets_gate_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_gate_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    # phase_7 (export) or other dirty phases: no specialized handling
    # yet — let the caller's normal logic decide.
    return None


def resolve_clean_phase_status(
    approvals: dict[str, Any],
    artifact_progress: dict[str, Any],
    *,
    has_skeleton: bool,
    has_reference_assets: bool,
    phase_2_complete: bool,
    phase_3_complete: bool,
    pre_assets_approved: bool,
    has_submitted_concept: bool = False,
    phase_1_started: bool = False,
) -> str:
    """Status string when no pipeline phase is dirty.

    Companion to ``resolve_dirty_phase_status`` (audit finding I1). Both
    `_status_from_phase_files` (sidecar) and `web_gateway.derive_workflow_status`
    (gateway HTTP) call this helper so the home-screen card and the
    in-project navbar always derive the same status from the same inputs.

    Without the shared helper the gateway returned ``"generating_video"``
    whenever ``timelineApprovedAt`` was set, even if the composed frames
    weren't on disk yet — observed live on ``frame_budget_test_*`` where
    the home card said "Rendering Film" but the project workspace
    correctly read "Generating Frames" because the sidecar rolled back
    when ``allComposedFramesReady`` was false. Routing both surfaces
    through this function eliminates that drift.

    The two optional kwargs (``has_submitted_concept`` / ``phase_1_started``)
    are gateway-only signals used to surface a nascent project as
    ``"generating_assets"`` before any artifacts land. The sidecar leaves
    them at the False default and falls through to ``"onboarding"`` for
    the same case, which matches its previous behaviour.
    """
    approval_flags = _approval_ladder_flags(approvals)
    skeleton_gate_approved = approval_flags["skeleton"]
    pre_assets_gate_approved = bool(pre_assets_approved or approval_flags["pre_assets"])
    references_gate_approved = approval_flags["references"]
    timeline_gate_approved = approval_flags["timeline"]

    if artifact_progress.get("allClipsReady"):
        return "complete"
    if timeline_gate_approved:
        if not artifact_progress.get("allComposedFramesReady"):
            return "generating_frames"
        return "generating_video"
    if artifact_progress.get("hasAnyClips"):
        return "generating_video"
    if artifact_progress.get("allComposedFramesReady"):
        return "timeline_review"
    if references_gate_approved or artifact_progress.get("hasAnyComposedFrames"):
        return "generating_frames"
    if has_reference_assets:
        return "reference_review"
    if phase_3_complete:
        if pre_assets_gate_approved:
            return "generating_references"
        return "entity_review"
    if skeleton_gate_approved:
        if phase_3_complete and not pre_assets_gate_approved:
            return "entity_review"
        if phase_3_complete and pre_assets_gate_approved:
            return "generating_references"
        return "generating_assets"
    if has_skeleton:
        return "skeleton_review"
    if phase_1_started or has_submitted_concept:
        return "generating_assets"
    return "onboarding"


def _status_from_phase_files(
    project_dir: Path,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> tuple[str, int]:
    state = load_workspace_state(project_dir)
    from web.workspace_progress_storyatom import derive_storyatom_status

    story_atom_status = derive_storyatom_status(project_dir, state.get("approvals") or {})
    if story_atom_status is not None:
        return story_atom_status

    # Story Atom has not authored anything yet (pre-stage-1). The onboarding /
    # manifest ladder below is the only thing that can describe such a project.
    onboarding_cfg = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    has_submitted_concept = bool(str(onboarding_cfg.get("conceptSubmittedAt") or "").strip())

    completion_state = completion_state or phase_completion_state(project_dir, manifest)
    try:
        runtime = pipeline_runtime_progress(project_dir, manifest, 7, completion_state=completion_state)
        progress = int(runtime.get("progress") or 0)
    except Exception:
        completed = sum(1 for idx in range(8) if completion_state.get(idx))
        progress = round((completed / 8) * 100)

    creative_output = project_dir / "creative_output" / "creative_output.md"
    skeleton = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc = project_dir / "creative_output" / "manifest.md"
    graph = _graph_data(project_dir)
    state = load_workspace_state(project_dir)
    approvals = state.get("approvals") or {}
    invalidations = _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)

    has_skeleton = skeleton.exists() or creative_output.exists() or manifest_doc.exists()
    reference_expected = _expected_reference_entity_count(project_dir, manifest, graph)
    reference_ready = _completed_reference_entity_count(project_dir, manifest, graph)
    has_reference_assets = reference_expected > 0 and reference_ready >= reference_expected
    phase_2_complete = bool(completion_state.get(2))
    phase_3_complete = bool(completion_state.get(3))
    pre_assets_approved = bool(approvals.get("preAssetsApprovedAt") or approvals.get("referencesApprovedAt"))
    phase_1_started = (manifest.get("phases") or {}).get("phase_1", {}).get("status") in {
        "running",
        "in_progress",
        "complete",
    }

    # Dirty-phase resolution is delegated to the shared helper so the
    # web_gateway and sidecar produce identical statuses for the same
    # project (audit finding I1).
    dirty_status = resolve_dirty_phase_status(
        approvals,
        invalidations,
        artifact_progress,
        has_skeleton=has_skeleton,
        has_reference_assets=has_reference_assets,
        phase_2_complete=phase_2_complete,
        phase_3_complete=phase_3_complete,
        pre_assets_approved=pre_assets_approved,
        has_submitted_concept=has_submitted_concept,
        phase_1_started=phase_1_started,
    )
    if dirty_status is not None:
        return dirty_status, progress

    return resolve_clean_phase_status(
        approvals,
        artifact_progress,
        has_skeleton=has_skeleton,
        has_reference_assets=has_reference_assets,
        phase_2_complete=phase_2_complete,
        phase_3_complete=phase_3_complete,
        pre_assets_approved=pre_assets_approved,
    ), progress


_PIPELINE_BLOCKED_PHASE_LABELS = {
    1: "Outline",
    2: "Spatial Scene Plan",
    3: "Spatial Scene Graph",
    4: "Entity References",
    5: "Story Atom Frame Images",
    6: "Film Render",
    7: "Film Export",
}


def _blocked_reason_code(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if re.fullmatch(r"[a-z][a-z0-9_]{1,79}", text) else "pipeline_blocked"


def _blocked_execution(reason: str, *, retryable: bool = True) -> dict[str, Any]:
    reason_code = _blocked_reason_code(reason)
    return {
        "state": "blocked",
        "readiness": None,
        "reasonCode": reason_code,
        "displayMessage": "This step is waiting for required output before it can continue.",
        "action": "retry" if retryable else "wait",
        "retryable": retryable,
    }


def derive_pipeline_blocked(
    manifest: dict[str, Any],
    artifact_progress: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Surface a "phase N blocked" record from the manifest, or ``None``.

    Two paths feed this surface:

    1. **Explicit block** — ``pipeline.legacy_runner.block_phase`` writes
       ``manifest.phases.phase_N.status = "blocked"`` plus ``blockedReason`` /
       ``blockedDetails`` / ``blockedAt`` when a phase ran to its natural end
       without producing the expected artifacts (zero references uploaded,
       zero video clips generated, etc.). This is the new Phase-5 guard added
       2026-04-27 mirroring the existing Phase-3 partial-checkpoint pattern.

    2. **Implicit block** — older projects that ran before the explicit guards
       landed can sit at ``phase_N.status = "complete"`` in the manifest
       while ``allComposedFramesReady`` / ``allClipsReady`` are still ``False``.
       The status-derivation logic correctly holds them at
       ``generating_frames`` / ``generating_video`` because the artifact floor
       is unmet, but the UI parks on a "RENDERING …" pill forever (see the
       live "FEED STALLED" report on the Frame Budget Test project — phase 5
       worker reported complete with ``failedCount=192, completedCount=0``,
       leaving the project stuck for ~16 h before the staleness banner kicked
       in). When ``artifact_progress`` is passed, infer the block from the
       phase=complete + artifacts-missing combination so the UI surfaces the
       correct error without waiting for a manifest backfill.

    Pick the highest-numbered blocked phase (the one closest to the export
    side of the pipeline) so the surfaced reason matches what the user was
    most recently trying to do. Returns ``None`` when nothing is blocked.

    Pure / read-only — no side effects, no I/O. Safe to call inside the
    workspace snapshot cache hot path.
    """
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    if not isinstance(phases, dict):
        return None

    # 1. Explicit block first — operator-actionable record wins over inference.
    for phase_number in range(7, -1, -1):
        phase = phases.get(f"phase_{phase_number}")
        if not isinstance(phase, dict):
            continue
        status = str(phase.get("status") or "").strip().lower()
        if status != "blocked":
            continue
        details = phase.get("blockedDetails")
        if not isinstance(details, dict):
            details = None
        reason = _blocked_reason_code(phase.get("blockedReason"))
        return {
            "phase": phase_number,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS.get(phase_number, f"Phase {phase_number}"),
            "reason": reason,
            "blockedAt": phase.get("blockedAt") or None,
            "details": details,
            "source": "manifest",
            "execution": _blocked_execution(reason),
        }

    # 2. Implicit block — phase says complete, artifacts say not.
    if not isinstance(artifact_progress, dict):
        return None
    expected_frames = int(artifact_progress.get("expectedFrameCount") or 0)
    if expected_frames <= 0:
        return None

    def _phase_complete(num: int) -> bool:
        phase = phases.get(f"phase_{num}")
        if not isinstance(phase, dict):
            return False
        return str(phase.get("status") or "").strip().lower() == "complete"

    # Phase 6 inferred: video phase claims complete, no clips on disk.
    if _phase_complete(6) and not artifact_progress.get("allClipsReady"):
        clip_count = int(artifact_progress.get("clipCount") or 0)
        return {
            "phase": 6,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS[6],
            "reason": "video_clips_incomplete",
            "blockedAt": None,
            "details": {
                "expected_clips": expected_frames,
                "produced_clips": clip_count,
            },
            "source": "inferred_from_artifacts",
            "execution": _blocked_execution("video_clips_incomplete"),
        }
    # Phase 5 inferred: frame phase claims complete, no composed frames on disk.
    if _phase_complete(5) and not artifact_progress.get("allComposedFramesReady"):
        composed = int(artifact_progress.get("composedFrameCount") or 0)
        return {
            "phase": 5,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS[5],
            "reason": "composed_frames_incomplete",
            "blockedAt": None,
            "details": {
                "expected_frames": expected_frames,
                "produced_frames": composed,
            },
            "source": "inferred_from_artifacts",
            "execution": _blocked_execution("composed_frames_incomplete"),
        }
    return None
