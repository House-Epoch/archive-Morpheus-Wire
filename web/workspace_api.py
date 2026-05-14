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
from web.workspace_phase_status import (
    CHECKPOINT_PROGRESS,
    PHASE_SEGMENTS,
    PHASE_WEIGHTS,
    _active_phase_detail,
    _compute_active_phase_detail,
    _frame_has_core_enrichment,
    _lookup_nested,
    _manifest_export_path,
    _phase_1_progress_value,
    _phase_1_scene_state,
    _phase_checkpoint_path,
    _phase_progress_value,
    _phase_weight_cumulative,
    _pipeline_job_stalled_seconds,
    _safe_ratio,
    _status_from_phase_files,
    _sub_progress,
    derive_pipeline_blocked,
    is_phase_artifact_complete,
    load_phase_checkpoint,
    phase_completion_state,
    pipeline_artifact_progress,
    pipeline_runtime_progress,
    resolve_clean_phase_status,
    resolve_dirty_phase_status,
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
