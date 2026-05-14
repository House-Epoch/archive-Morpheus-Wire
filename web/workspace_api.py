"""UI-facing workspace snapshot helpers for Morpheus runtime projects."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from media.paths import (
    cast_composite_path,
    cast_composites_dir,
    frame_composed_dir,
    frame_video_path,
    location_primary_dir,
    location_primary_path,
    prop_generated_dir,
    prop_image_path,
    video_clips_dir,
)
from web.workspace_state import (
    _WORKSPACE_SNAPSHOT_CACHE,
    _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE,
    _WORKSPACE_SNAPSHOT_TTL_SECONDS,
    _normalize_pipeline_invalidations,
    _workspace_snapshot_cache_key,
    _workspace_snapshot_signature,
    append_ui_event,
    clear_pipeline_invalidations,
    dirty_pipeline_phases,
    invalidate_workspace_snapshot_cache,
    load_json,
    load_pipeline_invalidations,
    load_timeline_overrides,
    load_ui_events,
    load_workspace_state,
    mark_pipeline_invalidation,
    mark_project_file_change,
    read_text,
    rewind_manifest_phases,
    save_timeline_overrides,
    save_workspace_state,
    timeline_overrides_path,
    ui_event_log_path,
    ui_phase_report_path,
    workspace_state_path,
)
from web.workspace_sources import (
    _build_source_documents,
    _read_source_document_text,
)
from web.workspace_utils import (
    _graph_registry,
    _safe_float,
    _safe_int,
    _sentence_limited_summary,
)
from web.workspace_dialogue import (
    _build_dialogue_blocks,
    _frame_dialogue_records_from_graph,
    _graph_dialogue_lines,
)
from web.workspace_chat import _build_chat_history
from web.workspace_schema import detect_schema_staleness, refresh_schema
from web.workspace_cover import (
    _PROJECT_COVER_IMAGE_REL,
    _PROJECT_COVER_META_REL,
    _PROJECT_COVER_SUMMARY_REL,
    _load_project_cover_meta,
    _manifest_phase_complete,
    _manifest_project_cover,
    _project_cover_known,
    _project_cover_rel,
)
from web.workspace_context_review import (
    _context_review_entity_image,
    _context_review_field,
    write_context_review_from_graph,
)
from web.workspace_entities import (
    _build_cast_state_variants,
    _build_cast_variant_entities,
    _build_entities,
    _completed_reference_entity_count,
    _entity_story_summary,
    _expected_reference_entity_count,
    _graph_entity_records,
)
from web.workspace_frame_context import build_frame_context
from web.workspace_concept import _build_creative_concept
from web.workspace_media import (
    _IMAGE_ASSET_SUFFIXES,
    _annotate_timeline_video_pushes,
    _asset_available,
    _build_expanded_frame,
    _entity_path_candidates,
    _manifest_frame_map,
    _relative_image_path_from_url,
    _resolve_entity_image_display_rel,
    _resolve_entity_image_rel,
    _resolve_existing_rel_path,
    _resolve_frame_image_display_rel,
    _resolve_frame_image_rel,
    _resolve_frame_video_rel,
    _resolve_path_with_variants,
    _video_push_base_id,
)
from web.workspace_timeline import (
    _build_storyboard_frames,
    _build_timeline_frames,
    _materialized_manifest_frames,
    _prompt_path,
    _prop_ids_for_frame,
    _sequence_for_frame,
    _visible_cast_ids_for_frame,
)
from web.workspace_outline import (
    _build_outline_bible,
    _build_outline_scene_packs,
    _build_outline_sections,
    _build_skeleton_plan,
    _camel_summary,
    _graph_outline_frames_by_beat,
    _legacy_outline_beat_lines,
    _location_name_map_from_bible,
    _merge_outline_main_fields,
    _outline_block_after_tag,
    _outline_bool,
    _outline_cam,
    _outline_csv,
    _outline_entity_cards,
    _outline_entity_cards_from_graph,
    _outline_frame_child_block_after_tag,
    _outline_frame_dialogue_line,
    _outline_frame_dialogue_records,
    _outline_frame_dialogue_text,
    _outline_scene_blocks,
    _outline_section_text,
    _outline_summary_conditions,
    _parse_outline_embedded_fields,
    _parse_outline_frames,
    _parse_outline_slash_fields,
    _parse_outline_tag_fields,
    _parse_scene_drafts,
    _scene_items_from_scene_packs,
    _unique_warnings,
)
from web.workspace_assets import (
    entity_upload_path,
    frame_upload_path,
    project_file_url as _project_file_url,
)
from web.workspace_graph import (
    attach_entity_image,
    clear_review_entity_changes,
    create_graph_node,
    delete_graph_node,
    get_graph_node,
    graph_collection_name,
    load_graph,
    load_review_entity_changes,
    patch_graph_node,
    record_review_entity_change,
    save_graph,
)
from web.workspace_graph_data import load_workspace_graph_data as _graph_data


def _manifest_export_path(manifest: dict[str, Any]) -> str | None:
    project = manifest.get("project") if isinstance(manifest.get("project"), dict) else {}
    value = project.get("exportPath") or manifest.get("exportPath")
    text = str(value or "").strip()
    return text or None


def pipeline_artifact_progress(
    project_dir: Path,
    manifest: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    graph_data = graph if graph is not None else _graph_data(project_dir)
    manifest_frames = _materialized_manifest_frames(manifest, graph_data)
    expected_frame_count = len(manifest_frames)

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
        clip_rel = _resolve_frame_video_rel(
            project_dir,
            frame_id,
            frame.get("videoPath"),
            storage_object_path=frame.get("video_storage_object_path"),
        )
        if clip_rel:
            clip_count += 1

    return {
        "expectedFrameCount": expected_frame_count,
        "composedFrameCount": composed_frame_count,
        "clipCount": clip_count,
        "hasAnyComposedFrames": composed_frame_count > 0,
        "hasAnyClips": clip_count > 0,
        "allComposedFramesReady": expected_frame_count > 0 and composed_frame_count >= expected_frame_count,
        "allClipsReady": expected_frame_count > 0 and clip_count >= expected_frame_count,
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
# phase 6   video clips      -> 75-95%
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
    "timeline_review": 75,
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
    action_summary = _lookup_nested(frame, ("action_summary",), ("actionSummary",))
    if not str(action_summary or "").strip():
        return False

    prompt_block = _lookup_nested(
        frame,
        ("video_optimized_prompt_block",),
        ("videoOptimizedPromptBlock",),
    )
    if not str(prompt_block or "").strip():
        return False

    visual_flow = _lookup_nested(frame, ("visual_flow_element",), ("visualFlowElement",))
    if not visual_flow:
        return False

    required_flat_fields = (
        _lookup_nested(frame, ("shot_description",), ("shotDescription",)),
        _lookup_nested(frame, ("background_visual_description",), ("backgroundVisualDescription",)),
        _lookup_nested(frame, ("sfx_description",), ("sfxDescription",)),
        _lookup_nested(frame, ("atmospheric_sound_description",), ("atmosphericSoundDescription",)),
        _lookup_nested(frame, ("lighting",)),
    )
    return all(str(value or "").strip() for value in required_flat_fields)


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
    `screenwire_pipeline_jobs` row, or None when it can't be parsed.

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
    the function honours `screenwire_pipeline_jobs.status` per Pillar 2.4B
    of `docs/operational_symmetry_and_observability_plan.md` and Fix 1 of
    `docs/inspections/graph_state_persistence_2026-04-23.md`:

    * ``status == "error"`` → progress pinned at end-of-active-phase,
      message set to ``payload.failure_cause`` (or ``"Build failed"``),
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
        message = str(status_hint.get("message") or "").strip()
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
                message or "Paused by user",
                {
                    "kind": "paused",
                    "retryable": True,
                    "lastMessage": message,
                },
            )
        if status_value == "error":
            payload = status_hint.get("payload")
            payload = payload if isinstance(payload, dict) else {}
            failure_cause = str(payload.get("failure_cause") or "").strip() or "Build failed"
            return (
                _phase_progress_value(active_phase, 1.0),
                failure_cause,
                {
                    "kind": "failure",
                    "retryable": True,
                    "lastFailureMessage": message,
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
    `pipeline_job_status` gate (Fix 1 — graph_state_persistence
    2026-04-23) can wrap this pure on-disk pass without churning the
    existing per-phase early-return ladder. Behaviour must match the
    pre-Fix-1 implementation byte-for-byte when the workspace is not
    consulting `screenwire_pipeline_jobs`.
    """
    graph_data = graph if graph is not None else _graph_data(project_dir)

    if active_phase == 0:
        return _phase_progress_value(0, 0.5), "Verifying project scaffold...", None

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
            return _phase_progress_value(1, 0.98), "Creative outline ready for review.", None
        if skeleton_exists or stage == "skeleton_complete":
            return _phase_progress_value(1, 0.75), "Extracting Bible and Scene Packs...", None
        if stage == "phase_1_start":
            return _phase_progress_value(1, 0.08), "Building creative outline...", None
        return _phase_progress_value(1, 0.15), "Building creative outline...", None

    if active_phase == 2:
        checkpoint = load_phase_checkpoint(project_dir, 2) or load_phase_checkpoint(project_dir, 1)
        stage = str(checkpoint.get("stage") or "").strip().lower()
        manifest_doc = project_dir / "creative_output" / "manifest.md"
        if manifest_doc.exists() and manifest_doc.stat().st_size > 0:
            return _phase_progress_value(2, 0.9), "Validating manifest checkpoint...", None
        expected_scene_count, completed_scene_count, skeleton_exists, creative_output_exists = _phase_1_scene_state(
            project_dir,
            checkpoint,
        )
        ratio = _safe_ratio(completed_scene_count, expected_scene_count)
        sub = _sub_progress(2, completed_scene_count, expected_scene_count)

        if stage in {"assembly_complete", "assembly_rebuilt"} or (
            creative_output_exists and expected_scene_count > 0 and completed_scene_count >= expected_scene_count
        ):
            return _phase_progress_value(2, 0.95), "Assembling creative output...", sub
        if skeleton_exists and expected_scene_count > 0:
            if completed_scene_count < expected_scene_count:
                return (
                    _phase_progress_value(2, ratio),
                    f"Writing scene prose ({completed_scene_count}/{expected_scene_count} scenes complete)...",
                    sub,
                )
            return _phase_progress_value(2, 0.9), "Assembling creative output...", sub
        return _phase_progress_value(2, 0.12), "Writing scene prose with REP coordination...", sub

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
                    f"Resolving frame contracts ({enriched_count}/{frame_count})...",
                    sub,
                )
            # All frames carry core writer/schema contract fields. The
            # remaining graphing steps (tagging, continuity, prompt materialization)
            # used to share one "Finalizing..." label and go silent for
            # 35-80s; fan them out from filesystem + graph signals so the
            # UI can narrate which sub-step is running.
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
                    f"Resolving frame shot descriptions ({direction_count}/{frame_count})...",
                    sub,
                )
            if not dialogue_ready:
                return _phase_progress_value(3, 0.9), "Validating continuity...", sub
            if not prompts_ready:
                return _phase_progress_value(3, 0.94), "Assembling prompts and materializing graph...", sub
            return _phase_progress_value(3, 0.97), "Assembling prompts and materializing graph...", sub
        # No frames yet — scene count is not a progress signal during
        # Phase 3 (scenes were written in Phase 2); don't imply it is.
        return _phase_progress_value(3, 0.12), "Building narrative graph...", None

    if active_phase == 4:
        reference_expected = _expected_reference_entity_count(project_dir, manifest, graph_data)
        reference_ready = _completed_reference_entity_count(project_dir, manifest, graph_data)
        sub = _sub_progress(4, reference_ready, reference_expected)
        if reference_expected > 0:
            ratio = _safe_ratio(reference_ready, reference_expected)
            return (
                _phase_progress_value(4, ratio),
                f"Populating reference images ({reference_ready}/{reference_expected} complete)...",
                sub,
            )
        return _phase_progress_value(4, 0.6), "Populating reference images...", None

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
                # Phase 5 was already approved/advanced once and we're healing
                # partial artifacts. Keep the progress bar in the late-phase
                # band instead of snapping back to the start of frame compose.
                ratio = 0.6 + (0.4 * ratio)
            return (
                _phase_progress_value(5, ratio),
                f"Generating approved frames ({composed_frame_count}/{expected_frame_count} complete)...",
                sub,
            )
        return _phase_progress_value(5, 0.4), "Generating approved frames...", None

    if active_phase == 6:
        clip_count = _safe_int(artifact_progress.get("clipCount"), 0)
        sub = _sub_progress(6, clip_count, expected_frame_count)
        if expected_frame_count > 0:
            ratio = _safe_ratio(clip_count, expected_frame_count)
            return (
                _phase_progress_value(6, ratio),
                f"Generating approved video clips ({clip_count}/{expected_frame_count} complete)...",
                sub,
            )
        return _phase_progress_value(6, 0.4), "Generating approved video clips...", None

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
        return _phase_progress_value(7, 1.0), "Final export completed.", None
    return _phase_progress_value(7, 0.55), "Exporting final sequence...", None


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
    `screenwire_pipeline_jobs` row (or an equivalent dict shape) that
    matches the active phase. When supplied, `_active_phase_detail`
    will surface failure / stalled sentinels via `subProgress.kind`
    per graph_state_persistence 2026-04-23 Fix 1 (Pillar 2.4B). The
    caller is responsible for looking the row up at most once per
    workspace snapshot and forwarding it here — the function itself
    performs no Supabase I/O.
    """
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
    # copy — while the DB graph snapshot and `screenwire_project_assets`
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
    # (run_pipeline.py Phase 3a uses the same "graph has content" signal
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
    dirty_keys = set(dirty_phases) if dirty_phases else set()
    if not dirty_keys:
        return None

    dirty_preproduction = any(key in dirty_keys for key in ("phase_1", "phase_2", "phase_3"))
    dirty_phase_4 = "phase_4" in dirty_keys
    dirty_phase_5 = "phase_5" in dirty_keys
    dirty_phase_6 = "phase_6" in dirty_keys

    if dirty_preproduction:
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        if has_skeleton:
            return "skeleton_review"
        if has_submitted_concept or phase_1_started:
            return "generating_assets"
        return "onboarding"

    if dirty_phase_6:
        if approvals.get("timelineApprovedAt"):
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
        if approvals.get("referencesApprovedAt"):
            return "generating_frames"
        if has_reference_assets:
            return "reference_review"
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    if dirty_phase_5:
        if approvals.get("referencesApprovedAt"):
            return "generating_frames"
        if has_reference_assets:
            return "reference_review"
        # B3: same fall-through bug as phase_5. A dirty phase_4
        # without referencesApprovedAt and without ready reference
        # assets means we're back at asset generation/review — not at
        # any later stage even if stale frames/clips are on disk.
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    if dirty_phase_4:
        if has_reference_assets:
            return "reference_review"
        if pre_assets_approved or approvals.get("referencesApprovedAt"):
            return "generating_references"
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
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
    if artifact_progress.get("allClipsReady"):
        return "complete"
    if approvals.get("timelineApprovedAt"):
        if not artifact_progress.get("allComposedFramesReady"):
            return "generating_frames"
        return "generating_video"
    if artifact_progress.get("hasAnyClips"):
        return "generating_video"
    if artifact_progress.get("allComposedFramesReady"):
        return "timeline_review"
    if approvals.get("referencesApprovedAt") or artifact_progress.get("hasAnyComposedFrames"):
        return "generating_frames"
    if has_reference_assets:
        return "reference_review"
    if approvals.get("skeletonApprovedAt"):
        if phase_3_complete and not pre_assets_approved:
            return "entity_review"
        if phase_3_complete and pre_assets_approved:
            return "generating_references"
        return "generating_assets"
    if has_skeleton:
        return "skeleton_review"
    if has_submitted_concept or phase_1_started:
        return "generating_assets"
    return "onboarding"


def _status_from_phase_files(
    project_dir: Path,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> tuple[str, int]:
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
    onboarding_cfg = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    has_submitted_concept = bool(str(onboarding_cfg.get("conceptSubmittedAt") or "").strip())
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
    1: "Creative Outline",
    2: "Creative Writer Parallel (REP)",
    3: "Graphing",
    4: "Reference Image Populate",
    5: "Frame Generation",
    6: "Video Generation",
    7: "Video Export",
}


def derive_pipeline_blocked(
    manifest: dict[str, Any],
    artifact_progress: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Surface a "phase N blocked" record from the manifest, or ``None``.

    Two paths feed this surface:

    1. **Explicit block** — ``run_pipeline.block_phase`` writes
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
        return {
            "phase": phase_number,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS.get(phase_number, f"Phase {phase_number}"),
            "reason": str(phase.get("blockedReason") or "").strip() or "unknown",
            "blockedAt": phase.get("blockedAt") or None,
            "details": details,
            "source": "manifest",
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
        }
    return None


def classify_ui_gate(path: str) -> str:
    text = str(path or "").lower()
    if "/concept" in text:
        return "onboarding"
    if "/skeleton" in text:
        return "skeleton"
    if "/entities" in text or "/storyboard" in text:
        return "references"
    if "/timeline" in text:
        return "timeline"
    if "/chat" in text or "/graph" in text or "/workspace" in text:
        return "workspace"
    if "/video" in text:
        return "video"
    return "workspace"


def _artifact_stats(project_dir: Path, graph: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    count = lambda pattern: len(list(pattern))
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)

    def _graph_storage_count(registry_name: str) -> int:
        return sum(
            1
            for record in _graph_registry(graph, registry_name).values()
            if str(record.get("storage_object_path") or "").strip()
        )

    cast_reference_count = max(
        count((project_dir / "cast" / "composites").glob("*.png")),
        _graph_storage_count("cast"),
    )
    location_reference_count = max(
        count((project_dir / "locations" / "primary").glob("*.png")),
        _graph_storage_count("locations"),
    )
    prop_reference_count = max(
        count((project_dir / "props" / "generated").glob("*.png")),
        _graph_storage_count("props"),
    )
    project_cover_present = _project_cover_known(
        project_dir,
        manifest=manifest,
    )
    frame_count = len(graph.get("frames") or {}) if isinstance(graph.get("frames"), dict) else len(manifest.get("frames") or [])
    image_prompt_count = count((project_dir / "frames" / "prompts").glob("*_image.json"))
    video_prompt_count = count((project_dir / "video" / "prompts").glob("*_video.json"))
    if frame_count and _manifest_phase_complete(manifest, 3):
        # Railway web hydrates media/prompt artifacts cloud-first, so the local
        # sidecar often has the graph/manifest but not prompt JSON files. Once
        # Phase 3 is complete, those prompts are part of the graph build
        # contract and can be signed from Storage even when local glob counts
        # are zero.
        image_prompt_count = max(image_prompt_count, frame_count)
        video_prompt_count = max(video_prompt_count, frame_count)

    return {
        "hasOnboardingConfig": (project_dir / "source_files" / "onboarding_config.json").exists(),
        "hasSkeleton": (
            (project_dir / "creative_output" / "outline_skeleton.md").exists()
            or (project_dir / "creative_output" / "manifest.md").exists()
        ),
        "hasCreativeOutput": (project_dir / "creative_output" / "creative_output.md").exists(),
        "hasGraph": (project_dir / "graph" / "narrative_graph.json").exists(),
        "hasDialogue": (project_dir / "dialogue.json").exists(),
        "castReferenceCount": cast_reference_count,
        "locationReferenceCount": location_reference_count,
        "locationVariantCount": count((project_dir / "locations" / "variants").glob("*.png")),
        "propReferenceCount": prop_reference_count,
        "imagePromptCount": image_prompt_count,
        "videoPromptCount": video_prompt_count,
        "composedFrameCount": artifact_progress["composedFrameCount"],
        "clipCount": artifact_progress["clipCount"],
        "projectCoverPresent": project_cover_present,
        "sceneCount": len(graph.get("scenes") or {}) if isinstance(graph.get("scenes"), dict) else 0,
        "frameCount": frame_count,
        "expectedFrameCount": artifact_progress["expectedFrameCount"],
        "dialogueNodeCount": len(graph.get("dialogue") or {}) if isinstance(graph.get("dialogue"), dict) else 0,
    }


def _route_stats(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "route": "",
            "gate": "workspace",
            "total": 0,
            "success": 0,
            "errors": 0,
            "avgDurationMs": 0.0,
            "lastStatus": None,
            "lastError": None,
            "lastAt": None,
        }
    )
    duration_sums: dict[str, float] = defaultdict(float)
    for event in events:
        route = str(event.get("path") or "")
        bucket = buckets[route]
        bucket["route"] = route
        bucket["gate"] = str(event.get("gate") or classify_ui_gate(route))
        bucket["total"] += 1
        status_code = _safe_int(event.get("statusCode"), 0)
        if status_code < 400:
            bucket["success"] += 1
        else:
            bucket["errors"] += 1
            if event.get("error"):
                bucket["lastError"] = event.get("error")
        duration_sums[route] += _safe_float(event.get("durationMs"), 0.0)
        bucket["lastStatus"] = status_code
        bucket["lastAt"] = event.get("timestamp")
    rows = []
    for route, bucket in buckets.items():
        total = max(1, _safe_int(bucket["total"], 1))
        bucket["avgDurationMs"] = round(duration_sums[route] / total, 2)
        rows.append(bucket)
    rows.sort(key=lambda item: (-_safe_int(item["errors"]), -_safe_int(item["total"]), str(item["route"])))
    return rows


def _ui_break_findings(workflow: dict[str, Any], artifacts: dict[str, Any], route_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    approvals = workflow.get("approvals") or {}
    findings: list[dict[str, Any]] = []

    def add(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    if not artifacts["hasOnboardingConfig"]:
        add("error", "missing_onboarding", "Onboarding config is missing.")
    if approvals.get("skeletonApprovedAt") and not artifacts["hasSkeleton"]:
        add("error", "approved_without_skeleton", "Skeleton was approved but outline_skeleton.md is missing.")
    if approvals.get("skeletonApprovedAt") and not artifacts["hasCreativeOutput"]:
        add("warning", "approved_without_creative_output", "Skeleton was approved but creative_output.md is missing.")
    if artifacts["hasCreativeOutput"] and not artifacts["hasGraph"]:
        add("error", "creative_output_without_graph", "Creative output exists but the narrative graph is missing.")
    if approvals.get("referencesApprovedAt") and (
        artifacts["castReferenceCount"] + artifacts["locationReferenceCount"] + artifacts["propReferenceCount"] == 0
    ):
        add("error", "approved_without_references", "References were approved but no cast/location/prop reference images exist.")
    expected_frames = _safe_int(artifacts.get("expectedFrameCount") or artifacts.get("frameCount"), 0)
    if approvals.get("timelineApprovedAt") and expected_frames and artifacts["composedFrameCount"] < expected_frames:
        add(
            "error",
            "approved_without_frames",
            f"Timeline was approved but only {artifacts['composedFrameCount']} of {expected_frames} composed frames exist.",
        )
    if approvals.get("videoApprovedAt") and expected_frames and artifacts["clipCount"] < expected_frames:
        add(
            "error",
            "approved_without_clips",
            f"Video was approved but only {artifacts['clipCount']} of {expected_frames} rendered clips exist.",
        )
    if artifacts["frameCount"] and artifacts["imagePromptCount"] < artifacts["frameCount"]:
        add("warning", "missing_image_prompts", "Image prompt count is lower than graph frame count.")
    if artifacts["frameCount"] and artifacts["videoPromptCount"] < artifacts["frameCount"]:
        add("warning", "missing_video_prompts", "Video prompt count is lower than graph frame count.")
    if artifacts["hasGraph"] and artifacts["sceneCount"] == 0:
        add("error", "empty_scene_graph", "Narrative graph exists but contains no scenes.")

    failing_routes = [row for row in route_rows if _safe_int(row.get("errors"), 0) > 0]
    if failing_routes:
        top = failing_routes[0]
        add(
            "warning",
            "ui_route_failures",
            f"UI route failures detected. Worst route: {top.get('route')} ({top.get('errors')} errors).",
        )

    return findings


def build_ui_phase_report(project_id: str, project_dir: Path) -> dict[str, Any]:
    manifest = load_json(project_dir / "project_manifest.json", {})
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    graph = load_graph(project_dir)
    workflow = load_workspace_state(project_dir)
    status, progress = _status_from_phase_files(project_dir, manifest)
    events = load_ui_events(project_dir)
    routes = _route_stats(events)
    artifacts = _artifact_stats(project_dir, graph, manifest)
    findings = _ui_break_findings(workflow, artifacts, routes)

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "projectId": project_id,
        "projectName": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "status": status,
        "progress": progress,
        "approvals": workflow.get("approvals") or {},
        "changeRequests": workflow.get("changeRequests") or [],
        "artifacts": artifacts,
        "eventSummary": {
            "totalEvents": len(events),
            "errorEvents": sum(1 for event in events if _safe_int(event.get("statusCode"), 0) >= 400),
            "lastEventAt": events[-1].get("timestamp") if events else None,
        },
        "routes": routes,
        "breakFindings": findings,
    }


def write_ui_phase_report(project_id: str, project_dir: Path) -> Path:
    report = build_ui_phase_report(project_id, project_dir)
    path = ui_phase_report_path(project_dir)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    return path


def load_ui_phase_report(project_dir: Path) -> dict[str, Any]:
    data = load_json(ui_phase_report_path(project_dir), {})
    return data if isinstance(data, dict) else {}


def _project_selection_description(project_dir: Path, onboarding: dict[str, Any]) -> str:
    graph = _graph_data(project_dir)
    world = graph.get("world") if isinstance(graph, dict) else {}
    if isinstance(world, dict):
        world_description = _sentence_limited_summary(
            world.get("world_description"),
            world.get("culture"),
            world.get("era"),
        )
        if world_description:
            return world_description

    bible_summary = load_json(project_dir / "bible" / "bible_summary.json", {})
    if isinstance(bible_summary, dict):
        bible_description = _sentence_limited_summary(
            bible_summary.get("story_premise"),
            bible_summary.get("foundation_excerpt"),
        )
        if bible_description:
            return bible_description

    cover_meta = _load_project_cover_meta(project_dir)
    cover_description = _sentence_limited_summary(cover_meta.get("summary"))
    if cover_description:
        return cover_description

    return _sentence_limited_summary(onboarding.get("extraDetails"))


def _build_project_summary(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    onboarding: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> dict[str, Any]:
    status, progress = _status_from_phase_files(project_dir, manifest, completion_state=completion_state)
    phase0 = (manifest.get("phases") or {}).get("phase_0", {}) or {}
    created_at = phase0.get("completedAt") or datetime.now(timezone.utc).isoformat()
    updated_at = manifest.get("updatedAt") or created_at
    cover_meta = _load_project_cover_meta(project_dir)
    manifest_cover = _manifest_project_cover(manifest)
    cover_rel = _project_cover_rel(project_dir, manifest=manifest, completion_state=completion_state)
    return {
        "id": project_id,
        "name": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "description": _project_selection_description(project_dir, onboarding),
        "status": status,
        "createdAt": created_at,
        "updatedAt": updated_at,
        "creativityLevel": onboarding.get("creativeFreedom", "balanced"),
        "generationMode": "assisted",
        "progress": progress,
        "coverImageUrl": _project_file_url(project_dir, cover_rel),
        "coverSummary": cover_meta.get("summary") or manifest_cover.get("summary"),
    }


def _build_workspace_snapshot_uncached(project_id: str, project_dir: Path) -> dict[str, Any]:
    try:
        manifest = load_json(project_dir / "project_manifest.json", {})
        onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
        completion_state = phase_completion_state(project_dir, manifest)
        graph_for_artifacts = _graph_data(project_dir)
        artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph_for_artifacts)
        project = _build_project_summary(project_id, project_dir, manifest, onboarding, completion_state=completion_state)
        creative_concept = _build_creative_concept(project_dir, manifest, onboarding)
        skeleton_plan = _build_skeleton_plan(project_dir)
        entities = _build_entities(project_dir, manifest)
        timeline_frames = _build_timeline_frames(project_dir, manifest)
        dialogue_blocks = _build_dialogue_blocks(project_dir, timeline_frames)
        storyboard_frames = _build_storyboard_frames(project_dir, manifest)
        creative_output = read_text(project_dir / "creative_output" / "creative_output.md")
        report_path = project_dir / "reports" / "project_report.md"
        video_projection = project_dir / "reports" / "video_prompt_projection.md"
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
        cover_summary = project_dir / "reports" / "project_cover_summary.md"
        cover_meta = project_dir / "reports" / "project_cover_meta.json"
        manifest_cover = _manifest_project_cover(manifest)
        cover_known = _project_cover_known(project_dir, manifest=manifest, completion_state=completion_state)
        cover_image_rel = _project_cover_rel(project_dir, manifest=manifest, completion_state=completion_state)
        cover_summary_rel = Path(str(manifest_cover.get("summaryPath") or _PROJECT_COVER_SUMMARY_REL)).as_posix().lstrip("./")
        cover_meta_rel = Path(str(manifest_cover.get("metaPath") or _PROJECT_COVER_META_REL)).as_posix().lstrip("./")
        ui_phase_report = ui_phase_report_path(project_dir)
        workspace_state = load_workspace_state(project_dir)

        return {
            "project": project,
            "creativeConcept": creative_concept,
            "skeletonPlan": skeleton_plan,
            "scriptText": creative_output,
            "entities": entities,
            "storyboardFrames": storyboard_frames,
            "timelineFrames": timeline_frames,
            "dialogueBlocks": dialogue_blocks,
            "workers": [],
            "messages": _build_chat_history(project_dir),
            "workflow": workspace_state,
            # Surface manifest.phase_N.status='blocked' as a top-level field so
            # the UI can render an actionable "Phase X blocked: <reason>" banner
            # instead of parking on a stale RENDERING pill. Centralised in
            # derive_pipeline_blocked so the gateway, sidecar, and any future
            # consumer agree on the shape — see also CONCURRENCY_ROADMAP B3.
            "pipelineBlocked": derive_pipeline_blocked(manifest, artifact_progress),
            # AUDIT-2 follow-up: surface stale-schema notification so the
            # Morpheus chat / studio can render an "Update" callout. Empty
            # when the project is fully on-spec; carries counts + summary
            # text when fields exist in the outline but aren't lifted onto
            # the structured graph nodes.
            "schemaUpdate": detect_schema_staleness(project_dir),
            "reports": {
                "projectReport": _project_file_url(project_dir, report_path.relative_to(project_dir)) if report_path.exists() else None,
                "videoPromptProjection": _project_file_url(project_dir, video_projection.relative_to(project_dir)) if video_projection.exists() else None,
                "finalExport": _project_file_url(project_dir, final_export),
                "projectCover": _project_file_url(project_dir, cover_image_rel) if cover_known else None,
                "projectCoverSummary": _project_file_url(project_dir, cover_summary_rel) if cover_known or cover_summary.exists() else None,
                "projectCoverMeta": _project_file_url(project_dir, cover_meta_rel) if cover_known or cover_meta.exists() else None,
                "greenlightReport": _project_file_url(project_dir, ui_phase_report.relative_to(project_dir)) if ui_phase_report.exists() else None,
                "uiPhaseReport": _project_file_url(project_dir, ui_phase_report.relative_to(project_dir)) if ui_phase_report.exists() else None,
            },
        }
    except Exception:
        logger.exception(
            "workspace_snapshot_failed project_id=%s dir=%s",
            project_id,
            project_dir,
        )
        return {
            "project": {"id": project_id, "title": "", "status": "initializing"},
            "creativeConcept": None,
            "skeletonPlan": None,
            "scriptText": None,
            "entities": {"cast": [], "locations": [], "props": []},
            "storyboardFrames": [],
            "timelineFrames": [],
            "dialogueBlocks": [],
            "workers": [],
            "messages": [],
            "workflow": None,
            "pipelineBlocked": None,
            "schemaUpdate": {"stale": False},
            "reports": {
                "projectReport": None,
                "videoPromptProjection": None,
                "finalExport": None,
                "projectCover": None,
                "projectCoverSummary": None,
                "projectCoverMeta": None,
                "greenlightReport": None,
                "uiPhaseReport": None,
            },
            "_incomplete": True,
        }


def build_workspace_snapshot(project_id: str, project_dir: Path) -> dict[str, Any]:
    try:
        cache_key = _workspace_snapshot_cache_key(project_dir)
        signature = _workspace_snapshot_signature(project_dir)
        cached = _WORKSPACE_SNAPSHOT_CACHE.get(cache_key)
        now = time.monotonic()
        if cached is not None:
            cached_at, cached_signature, snapshot = cached
            if cached_signature == signature and (now - cached_at) < _WORKSPACE_SNAPSHOT_TTL_SECONDS:
                return snapshot
            if cached_signature == signature:
                _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (now, cached_signature, snapshot)
                return snapshot
    except Exception as exc:
        logger.warning(
            "build_workspace_snapshot cache lookup failed for project %s: %s",
            project_id,
            exc,
        )
        now = time.monotonic()
        cache_key = None

    snapshot = _build_workspace_snapshot_uncached(project_id, project_dir)

    if cache_key is not None:
        try:
            _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (now, signature, snapshot)
            if len(_WORKSPACE_SNAPSHOT_CACHE) > _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE:
                oldest = sorted(_WORKSPACE_SNAPSHOT_CACHE, key=lambda k: _WORKSPACE_SNAPSHOT_CACHE[k][0])
                for k in oldest[: len(_WORKSPACE_SNAPSHOT_CACHE) - _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE]:
                    _WORKSPACE_SNAPSHOT_CACHE.pop(k, None)
        except Exception as exc:
            logger.warning(
                "build_workspace_snapshot cache store failed for project %s: %s",
                project_id,
                exc,
            )

    return snapshot
