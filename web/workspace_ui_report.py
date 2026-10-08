"""Workspace UI phase report helpers."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from web.workspace_cover import _manifest_phase_complete, _project_cover_known
from web.workspace_graph import load_graph
from web.workspace_phase_status import _status_from_phase_files, pipeline_artifact_progress
from web.workspace_state import (
    invalidate_workspace_snapshot_cache,
    load_json,
    load_ui_events,
    load_workspace_state,
    read_text,
    ui_phase_report_path,
)
from web.workspace_utils import _graph_registry, _safe_float, _safe_int


def _count_frame_intent_frames(project_dir: Path) -> int:
    """Count hermetic phase-1 frames from creative_output/frame_intent.json."""
    payload = load_json(project_dir / "creative_output" / "frame_intent.json", {})
    if not isinstance(payload, dict):
        return 0
    return sum(1 for key, value in payload.items() if str(key).strip() and isinstance(value, dict))


def _count_manifest_marker_blocks(project_dir: Path, marker: str) -> int:
    """Count top-level ///Marker blocks in creative_output/manifest.md."""
    text = read_text(project_dir / "creative_output" / "manifest.md") or ""
    if not text.strip():
        text = read_text(project_dir / "creative_output" / "outline_skeleton.md") or ""
    if not text.strip():
        return 0
    # Match both `///Beats` and `///Beat` style headers at line start.
    needle = str(marker or "").strip()
    if not needle:
        return 0
    count = 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == needle or stripped.startswith(needle + " ") or stripped.startswith(needle + "/"):
            count += 1
    return count


def _story_atom_graph_authoritative(project_dir: Path, graph: dict[str, Any]) -> bool:
    if any(
        isinstance(graph.get(key), dict) and bool(graph[key])
        for key in ("world", "cast", "locations", "props", "scenes", "beats", "frames", "dialogue")
    ):
        return True
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        return bool(open_story_atom_graph(project_dir).ready)
    except Exception:  # noqa: BLE001 - legacy projects still use their manifest fallback
        return False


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
    graph_frame_count = (
        len(graph.get("frames") or {}) if isinstance(graph.get("frames"), dict) else 0
    )
    manifest_frame_count = len(manifest.get("frames") or []) if isinstance(manifest.get("frames"), list) else 0
    frame_intent_count = _count_frame_intent_frames(project_dir)
    # Pre-graph (phase 1 skeleton) projects have frames only in frame_intent.json.
    # Without this fallback the UI/admin counters stay at 0 despite a valid skeleton.
    frame_count = max(graph_frame_count, manifest_frame_count, frame_intent_count)
    # Story Atom owns the authored frame count. Do not retain a stale
    # legacy six-per-beat expectation after Story Atom phase 3 clears frames.
    expected_frame_count = (
        frame_count
        if isinstance(graph.get("frames"), dict)
        else max(int(artifact_progress.get("expectedFrameCount") or 0), frame_count)
    )
    graph_scene_count = len(graph.get("scenes") or {}) if isinstance(graph.get("scenes"), dict) else 0
    graph_beats = graph.get("beats") if isinstance(graph.get("beats"), dict) else {}
    graph_authoritative = _story_atom_graph_authoritative(project_dir, graph)
    # Hermetic skeleton uses ///Beats blocks before a graph exists.
    beat_count = (
        len(graph_beats)
        if graph_authoritative
        else max(len(graph_beats), _count_manifest_marker_blocks(project_dir, "///Beats"))
    )
    beat_records = list(graph_beats.values())
    script_ready = bool(beat_records) and all(
        isinstance(record, dict)
        and isinstance(record.get("act"), dict)
        and str(record["act"].get("status") or "") == "compiled"
        for record in beat_records
    )
    scene_count = max(graph_scene_count, beat_count)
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
        # A Story Atom graph the projection could actually read, not a file on
        # disk: the graph lives inside the vendor sandbox, not at a fixed path.
        "hasGraph": bool(graph.get("cast") or graph.get("scenes") or graph.get("frames")),
        "scriptReady": script_ready,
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
        "sceneCount": scene_count,
        "beatCount": beat_count,
        "frameCount": frame_count,
        "frameIntentCount": frame_intent_count,
        "expectedFrameCount": expected_frame_count,
        "dialogueNodeCount": len(graph.get("dialogue") or {}) if isinstance(graph.get("dialogue"), dict) else 0,
        "skeletonCastCount": (
            len(_graph_registry(graph, "cast"))
            if graph_authoritative else _count_manifest_marker_blocks(project_dir, "///Cast")
        ),
        "skeletonLocationCount": (
            len(_graph_registry(graph, "locations"))
            if graph_authoritative else _count_manifest_marker_blocks(project_dir, "///Locations")
        ),
        "skeletonPropCount": (
            len(_graph_registry(graph, "props"))
            if graph_authoritative else _count_manifest_marker_blocks(project_dir, "///Props")
        ),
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
    if approvals.get("scriptApprovedAt") and not artifacts.get("scriptReady"):
        add("error", "approved_without_script", "Script was approved but no compiled Beat-owned spatial acts exist.")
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


def _production_errors(project_dir: Path) -> list[dict[str, Any]]:
    """Expose canonical media failures, independently of HTTP route health."""
    state = load_json(project_dir / "graph" / "production_state.json", {})
    production_artifacts = state.get("artifacts") if isinstance(state, dict) else {}
    if not isinstance(production_artifacts, dict):
        return []
    errors: list[dict[str, Any]] = []
    for artifact_id, record in production_artifacts.items():
        if not isinstance(record, dict):
            continue
        if str(record.get("artifact_alias_of") or "").strip():
            continue
        if str(record.get("status") or "").strip().lower() != "failed":
            continue
        errors.append(
            {
                "artifactId": str(artifact_id),
                "packageId": str(record.get("package_id") or artifact_id),
                "kind": str(record.get("package_kind") or record.get("kind") or ""),
                "entityId": str(record.get("entity_id") or ""),
                "error": str(record.get("error") or "unknown production failure"),
                "authoringRevision": str(
                    record.get("input_authoring_revision")
                    or record.get("authoring_revision")
                    or ""
                ),
            }
        )
    return errors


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
    production_errors = _production_errors(project_dir)
    if production_errors:
        first = production_errors[0]
        findings.append(
            {
                "severity": "error",
                "code": "production_artifact_failed",
                "message": (
                    f"{len(production_errors)} production artifact(s) failed. "
                    f"{first['packageId']}: {first['error']}"
                ),
            }
        )
    route_error_count = sum(
        1 for event in events if _safe_int(event.get("statusCode"), 0) >= 400
    )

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
            "errorEvents": route_error_count + len(production_errors),
            "routeErrorEvents": route_error_count,
            "productionErrorCount": len(production_errors),
            "lastEventAt": events[-1].get("timestamp") if events else None,
        },
        "productionErrors": production_errors,
        "routes": routes,
        "breakFindings": findings,
    }


def write_ui_phase_report(project_id: str, project_dir: Path) -> Path:
    report = build_ui_phase_report(project_id, project_dir)
    path = ui_phase_report_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    return path


def load_ui_phase_report(project_dir: Path) -> dict[str, Any]:
    data = load_json(ui_phase_report_path(project_dir), {})
    return data if isinstance(data, dict) else {}
