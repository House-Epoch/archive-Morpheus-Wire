from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.windows_path import path_for_io, path_is_dir, path_is_file, path_stat
from pipeline.project_runtime_config import (
    project_scopes_from_config,
    reconcile_project_selection,
)
from web.workspace_graph_v5 import direct_script_status, load_graph_v5

from fastapi import HTTPException

from web.workspace_api import (
    _normalize_pipeline_invalidations,
    phase_completion_state,
    pipeline_artifact_progress,
    pipeline_runtime_progress,
    resolve_clean_phase_status,
    resolve_dirty_phase_status,
)


@dataclass(frozen=True)
class GatewayProjectSummaryDependencies:
    projects_root: Path
    user_project_approval_columns: Mapping[str, str]
    user_project_dir: Callable[[str, str], Path]
    gateway_log: Callable[..., None]


def read_json_if_exists(path: Path, fallback: Any) -> Any:
    if not path_is_file(path):
        return fallback
    try:
        return json.loads(path_for_io(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def should_force_cloud_scaffold() -> bool:
    from core.storage_policy import should_force_cloud_scaffold as _policy

    return _policy()


def slugify_project_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]", "", re.sub(r"\s+", "_", name.lower()))
    slug = slug.strip("_") or "project"
    return f"{slug}_{int(time.time() * 1000)}"


def normalize_creativity(value: str | None) -> str:
    if value == "unbounded":
        return "creative"
    if value in {"strict", "balanced", "creative"}:
        return value
    return "balanced"


def normalize_project_scope(value: str | None) -> str:
    normalized = str(value or "film").strip().lower()
    return normalized if normalized in {"film", "short_story", "comic", "trailer"} else "film"


def normalize_beat_budget(value: Any, *, legacy_frame_budget: Any = None) -> str | int:
    raw = value if value not in (None, "") else None
    if raw is None and legacy_frame_budget not in (None, "", "auto"):
        try:
            return max(1, (int(legacy_frame_budget) + 5) // 6)
        except (TypeError, ValueError):
            return "auto"
    if raw in (None, "", "auto"):
        return "auto"
    try:
        return max(1, int(raw))
    except (TypeError, ValueError):
        return "auto"


def latest_completed_at(manifest: dict[str, Any]) -> str | None:
    latest = None
    for phase in (manifest.get("phases") or {}).values():
        completed_at = phase.get("completedAt")
        if isinstance(completed_at, str) and completed_at:
            if latest is None or completed_at > latest:
                latest = completed_at
    return latest


def count_registry_items(graph: dict[str, Any], key: str) -> int:
    registry = graph.get(key)
    if isinstance(registry, dict):
        return len(registry)
    return 0


def isoformat_from_timestamp(timestamp: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))


def update_onboarding_description(project_dir: Path, description: str) -> None:
    normalized = description.strip()
    if not normalized:
        return

    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding = read_json_if_exists(onboarding_path, {})
    if isinstance(onboarding, dict):
        onboarding["initialDescription"] = normalized
        path_for_io(onboarding_path).write_text(
            json.dumps(onboarding, indent=2) + "\n", encoding="utf-8"
        )


def count_completed_reference_assets(manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    cast_items = manifest.get("cast") or []
    location_items = manifest.get("locations") or []
    prop_items = manifest.get("props") or []

    cast_ready = len([item for item in cast_items if item.get("compositePath") or item.get("compositeStatus") == "complete"])
    location_ready = len([item for item in location_items if item.get("primaryImagePath") or item.get("imagePath") or item.get("imageStatus") == "complete"])
    prop_ready = len([item for item in prop_items if item.get("imagePath") or item.get("imageStatus") == "complete"])

    return cast_ready + location_ready + prop_ready


def expected_reference_entity_count(manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    cast_expected = len(manifest.get("cast") or []) or count_registry_items(graph, "cast")
    location_expected = len(manifest.get("locations") or []) or count_registry_items(graph, "locations")
    prop_expected = len(manifest.get("props") or []) or count_registry_items(graph, "props")
    return cast_expected + location_expected + prop_expected


def derive_workflow_status(
    project_dir: Path,
    manifest: dict[str, Any],
    graph: dict[str, Any],
    workspace_state: dict[str, Any],
    *,
    deps: GatewayProjectSummaryDependencies,
) -> dict[str, Any]:
    phases = manifest.get("phases") or {}

    approvals = workspace_state.get("approvals") or {}
    from web.workspace_progress_storyatom import derive_storyatom_status

    story_atom_status = derive_storyatom_status(project_dir, approvals)
    if story_atom_status is not None:
        return {"status": story_atom_status[0], "progress": story_atom_status[1]}
    creative_output = project_dir / "creative_output" / "creative_output.md"
    skeleton = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc = project_dir / "creative_output" / "manifest.md"
    has_skeleton = skeleton.exists() or creative_output.exists() or manifest_doc.exists()
    reference_expected = expected_reference_entity_count(manifest, graph)
    reference_ready = count_completed_reference_assets(manifest, graph)
    has_reference_assets = reference_expected > 0 and reference_ready >= reference_expected
    completion = phase_completion_state(project_dir, manifest)
    phase_2_complete = bool(completion.get(2))
    phase_3_complete = bool(completion.get(3))
    pre_assets_approved = bool(approvals.get("preAssetsApprovedAt") or approvals.get("referencesApprovedAt"))

    try:
        runtime = pipeline_runtime_progress(project_dir, manifest, target_phase=7)
        progress = int(runtime.get("progress") or 0)
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "pipeline_runtime_progress_fallback",
            project_dir=str(project_dir),
            error=str(exc)[:300],
        )
        completed = sum(1 for idx in range(8) if completion.get(idx))
        progress = round((completed / 8) * 100)

    onboarding_cfg = read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {})
    has_submitted_concept = bool((onboarding_cfg.get("conceptSubmittedAt") or "").strip())
    phase_1_started = (phases.get("phase_1") or {}).get("status") in {"running", "in_progress", "complete"}

    # Direct v0.2.1 ensemble projects derive workflow status from the
    # graph-v5 gate ladder + native artifact fields.
    from web.workspace_progress_v5 import (
        ensemble_phase_status,
        ensemble_renders_comic,
        ensemble_renders_video,
    )

    graph_v5 = load_graph_v5(project_dir)
    v5_status = ensemble_phase_status(
        graph_v5,
        approvals,
        concept_submitted=has_submitted_concept,
        renders_video=ensemble_renders_video(graph_v5, onboarding_cfg),
        renders_comic=ensemble_renders_comic(graph_v5, onboarding_cfg),
        project_dir=project_dir,
    )
    if v5_status is not None:
        return {"status": v5_status[0], "progress": v5_status[1]}

    invalidations = _normalize_pipeline_invalidations(workspace_state.get("pipelineInvalidations"))
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)
    script_status = direct_script_status(load_graph_v5(project_dir), approvals)
    if script_status is not None:
        return {
            "status": script_status,
            "progress": max(progress, 58 if script_status == "generating_script" else 66),
        }
    if invalidations:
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
            return {"status": dirty_status, "progress": progress}

    clean_status = resolve_clean_phase_status(
        approvals,
        artifact_progress,
        has_skeleton=has_skeleton,
        has_reference_assets=has_reference_assets,
        phase_2_complete=phase_2_complete,
        phase_3_complete=phase_3_complete,
        pre_assets_approved=pre_assets_approved,
        has_submitted_concept=has_submitted_concept,
        phase_1_started=phase_1_started,
    )
    return {"status": clean_status, "progress": progress}


def current_gate_for_status(status: str) -> str | None:
    mapping = {
        "skeleton_review": "skeleton",
        "entity_review": "entity_review",
        "reference_review": "references",
        "script_review": "script",
        "timeline_review": "timeline",
        "video_review": "video",
    }
    return mapping.get(str(status or "").strip().lower())


def workspace_state_with_user_project_row(
    workspace_state: dict[str, Any],
    row: dict[str, Any] | None,
    *,
    deps: GatewayProjectSummaryDependencies,
) -> dict[str, Any]:
    if not isinstance(row, dict):
        return workspace_state
    state = dict(workspace_state or {})
    # The database row is the durable approval authority.  A hydrated scaffold
    # can still contain an older ui_workspace_state.json whose higher approvals
    # were explicitly revoked on another pod.  Merging only truthy row values
    # preserved those revoked approvals and let the dashboard jump forward
    # again (live canary: Skeleton was the only durable approval, while the
    # local cache still carried References + Script).
    approvals: dict[str, Any] = {}
    for approval_key, column_name in deps.user_project_approval_columns.items():
        value = row.get(column_name)
        if value:
            approvals[approval_key] = value
    state["approvals"] = approvals
    return state


def project_cover_url(project_id: str, cover_path: Path) -> str | None:
    """Bridge cover URL, without requiring the PNG on THIS pod's disk.

    The worker renders the cover on its own pod and syncs it to Supabase
    Storage; the web pod normally only hydrates the scaffold, so the local
    reports/project_cover.png usually does not exist here. Gating the URL on
    that local file meant a cover that existed in Storage never reached the
    dashboard -- observed live on railway-dev 2026-07-24, where
    reports/project_cover.png was present in the asset index (80KB) while
    user_projects.cover_image_url stayed NULL and the card rendered the
    "Cover art / Coming soon" placeholder.

    GET /bridge/projects/{id}/cover already resolves Storage first and returns
    204 when there is genuinely no cover, so emitting the URL on the strength
    of the cover sidecar is safe and self-healing. We still require SOME local
    evidence of a cover (the PNG or its meta sidecar) so projects that have
    never produced one do not trigger a pointless request per dashboard card.
    """
    # One stat() per candidate rather than exists()-then-stat(): a worker can
    # replace or remove the file between the two calls, and the second call
    # would then raise FileNotFoundError out of the summary build.
    candidates = (
        cover_path,
        # Cover sidecars are small and hydrate with the scaffold even when the
        # PNG itself stays remote; use one as the cache-busting version token.
        cover_path.parent / "project_cover_meta.json",
        cover_path.parent / "project_cover_summary.md",
    )
    for candidate in candidates:
        try:
            mtime_ns = path_stat(candidate).st_mtime_ns
        except OSError:
            continue
        return f"/bridge/projects/{project_id}/cover?v={mtime_ns}"
    return None


def build_project_summary_scoped(
    owner_user_id: str,
    project_id: str,
    *,
    user_project_row: dict[str, Any] | None = None,
    deps: GatewayProjectSummaryDependencies,
) -> dict[str, Any]:
    project_dir = deps.user_project_dir(owner_user_id, project_id)
    if not path_is_dir(project_dir):
        raise HTTPException(status_code=404, detail="Project not found.")
    return build_project_summary_from_dir(project_id, project_dir, user_project_row=user_project_row, deps=deps)


def sentence_limited_summary(*parts: Any) -> str:
    fragments: list[str] = []
    for part in parts:
        text = str(part or "").strip()
        if text:
            fragments.append(text)
    if not fragments:
        return ""
    summary = " ".join(fragments)
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", summary) if item.strip()]
    if not sentences:
        sentences = [summary]
    return " ".join(sentences[:2]).strip()


def project_selection_description_from_dir(
    project_dir: Path,
    *,
    onboarding: dict[str, Any],
    cover_meta: dict[str, Any],
    graph: dict[str, Any],
) -> str:
    world = graph.get("world") if isinstance(graph, dict) else {}
    if isinstance(world, dict):
        world_description = sentence_limited_summary(
            world.get("world_description"),
            world.get("culture"),
            world.get("era"),
        )
        if world_description:
            return world_description

    bible_summary = read_json_if_exists(project_dir / "bible" / "bible_summary.json", {})
    if isinstance(bible_summary, dict):
        bible_description = sentence_limited_summary(
            bible_summary.get("story_premise"),
            bible_summary.get("foundation_excerpt"),
        )
        if bible_description:
            return bible_description

    cover_description = sentence_limited_summary(cover_meta.get("summary"))
    if cover_description:
        return cover_description

    return sentence_limited_summary(onboarding.get("initialDescription") or onboarding.get("extraDetails"))


def build_project_summary_from_dir(
    project_id: str,
    project_dir: Path,
    *,
    user_project_row: dict[str, Any] | None = None,
    deps: GatewayProjectSummaryDependencies,
) -> dict[str, Any]:
    manifest = read_json_if_exists(project_dir / "project_manifest.json", {})
    # This pod's replica may predate the wizard; the durable row does not. See
    # reconcile_project_selection — without this a comic whose row reads comic
    # is summarized as film and gets the film tab strip.
    onboarding = reconcile_project_selection(
        read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {}),
        (user_project_row or {}).get("concept"),
    )
    cover_meta = read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
    graph = read_json_if_exists(project_dir / "graph" / "narrative_graph.json", {})
    workspace_state = workspace_state_with_user_project_row(
        read_json_if_exists(project_dir / "logs" / "ui_workspace_state.json", {}),
        user_project_row,
        deps=deps,
    )
    phase_summary = derive_workflow_status(project_dir, manifest, graph, workspace_state, deps=deps)
    project_stat = path_stat(project_dir)
    created_at = (
        ((manifest.get("phases") or {}).get("phase_0") or {}).get("completedAt")
        or latest_completed_at(manifest)
        or isoformat_from_timestamp(project_stat.st_ctime)
    )
    updated_at = (
        manifest.get("updatedAt")
        or cover_meta.get("generatedAt")
        or latest_completed_at(manifest)
        or isoformat_from_timestamp(project_stat.st_mtime)
        or created_at
    )
    cover_path = project_dir / "reports" / "project_cover.png"
    description = project_selection_description_from_dir(
        project_dir,
        onboarding=onboarding,
        cover_meta=cover_meta,
        graph=graph,
    )
    return {
        "id": project_id,
        "name": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "description": description,
        "status": phase_summary["status"],
        "createdAt": created_at,
        "updatedAt": updated_at,
        "creativityLevel": normalize_creativity(onboarding.get("creativeFreedom")),
        "projectScope": normalize_project_scope(onboarding.get("projectScope")),
        # Full ordered scope list (primary first) so wizard re-entry never
        # collapses a multi-scope selection back to the scalar mirror.
        "projectScopes": project_scopes_from_config(onboarding),
        "beatBudget": normalize_beat_budget(
            onboarding.get("beatBudget"),
            legacy_frame_budget=onboarding.get("frameBudget"),
        ),
        "generationMode": "assisted",
        "progress": phase_summary["progress"],
        "currentGate": current_gate_for_status(phase_summary["status"]),
        "coverImageUrl": project_cover_url(project_id, cover_path),
        "coverSummary": cover_meta.get("summary") if isinstance(cover_meta.get("summary"), str) else None,
        "coverGenerationStatus": (
            cover_meta.get("generationStatus")
            if isinstance(cover_meta.get("generationStatus"), str)
            else None
        ),
    }


def build_project_summary(project_id: str, *, deps: GatewayProjectSummaryDependencies) -> dict[str, Any]:
    project_dir = deps.projects_root / project_id
    if not path_is_dir(project_dir):
        raise HTTPException(status_code=404, detail="Project not found.")
    return build_project_summary_from_dir(project_id, project_dir, deps=deps)


def list_projects(*, deps: GatewayProjectSummaryDependencies) -> list[dict[str, Any]]:
    if not path_is_dir(deps.projects_root):
        return []

    projects = []
    for project_dir in deps.projects_root.iterdir():
        if not path_is_dir(project_dir) or project_dir.name == "_template":
            continue
        try:
            projects.append(build_project_summary(project_dir.name, deps=deps))
        except HTTPException:
            continue

    projects.sort(
        key=lambda item: (
            item.get("createdAt") or "",
            item.get("updatedAt") or "",
        ),
        reverse=True,
    )
    return projects
