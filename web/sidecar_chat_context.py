"""Morpheus chat context summary helpers for the sidecar app."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.llm.operation_plan import plan_output_operations


@dataclass(frozen=True)
class ChatContextDependencies:
    project_dir: Path
    build_frame_context: Callable[[Path, str], dict[str, Any] | None]
    frame_image_path: Callable[[str], str]
    frame_video_path: Callable[[str], str]
    load_json: Callable[[Path, Any], Any]
    workspace_state: Callable[[], dict[str, Any]]
    status_from_phase_files: Callable[[Path, dict[str, Any]], tuple[str, Any]]


PHASE_NAMES = {
    0: "Project Setup",
    1: "Outline",
    2: "Spatial Scene Plan",
    3: "Spatial Scene Graph",
    4: "Entity References",
    5: "Story Atom Frame Images",
    6: "Film Render",
    7: "Film Export",
}

USER_FACING_PROJECT_STATUSES = {
    "draft",
    "onboarding",
    "skeleton_review",
    "generating_assets",
    "entity_review",
    "generating_references",
    "reference_review",
    "generating_script",
    "script_review",
    "generating_frames",
    "timeline_review",
    "video_review",
    "generating_video",
    "complete",
}


def focus_target_context_summary(target: dict[str, Any], deps: ChatContextDependencies) -> str:
    target_type = str(target.get("type") or "").strip().lower()
    target_id = str(target.get("id") or "").strip()
    outline_context = str(target.get("context") or target.get("focusContext") or "").strip()
    edit_section_type = str(target.get("editSectionType") or target.get("edit_section_type") or "").strip()
    edit_entity_id = str(target.get("editEntityId") or target.get("edit_entity_id") or "").strip()
    if outline_context or edit_section_type or edit_entity_id:
        edit_hint = ""
        if edit_section_type and edit_entity_id:
            edit_hint = (
                f" For execute-mode outline edits, prefer edit_skeleton_section("
                f"section_type={edit_section_type!r}, entity_id={edit_entity_id!r}, new_content=...)."
            )
        return f" Outline focus context: {outline_context or target_id}.{edit_hint}"
    if target_type not in {"frame", "storyboard"} or not target_id:
        return ""
    try:
        context = deps.build_frame_context(deps.project_dir, target_id)
    except Exception:
        context = None
    if not context:
        return ""

    frame = context.get("frame") or {}
    image_path = str(frame.get("composed_image_path") or deps.frame_image_path(target_id))
    video_path = str(frame.get("video_path") or deps.frame_video_path(target_id))
    beat_id = str(frame.get("beat_id") or frame.get("parent_beat_id") or frame.get("scene_id") or "")
    dialogue_ids = ", ".join(str(item) for item in frame.get("dialogue_ids") or [] if str(item).strip()) or "none"
    action_summary = str(frame.get("action_summary") or frame.get("narrative_beat") or frame.get("source_text") or "").strip()
    if len(action_summary) > 220:
        action_summary = action_summary[:220].rstrip() + "..."
    return (
        f" Focused frame asset context for {target_id}: "
        f"image_path={image_path}; video_path={video_path}; "
        f"image_prompt=frames/prompts/{target_id}_image.json; "
        f"video_prompt=video/prompts/{target_id}_video.json; "
        f"beat_id={beat_id or 'unknown'}; dialogue_ids={dialogue_ids}; "
        f"action_summary={action_summary or 'n/a'}."
    )


def focus_summary(
    focus_target: dict[str, Any] | None,
    focus_targets: list[dict[str, Any]] | None,
    deps: ChatContextDependencies,
) -> str:
    focus_targets = [item for item in (focus_targets or []) if isinstance(item, dict) and item.get("id")]
    if focus_targets:
        ordered = [f"{item.get('type')}::{item.get('id')} ({item.get('name')})" for item in focus_targets]
        frame_context = ""
        for item in focus_targets:
            context_summary = focus_target_context_summary(item, deps)
            if context_summary:
                frame_context = context_summary
                break
        return " Current focus selection: " + "; ".join(ordered) + ". Prioritize these items together." + frame_context
    if focus_target:
        return (
            f" Current focus target: {focus_target.get('type')}::{focus_target.get('id')} "
            f"({focus_target.get('name')}). Prioritize that context."
            f"{focus_target_context_summary(focus_target, deps)}"
        )
    return ""


def stage_context_summary(deps: ChatContextDependencies) -> str:
    manifest = deps.load_json(deps.project_dir / "project_manifest.json", {})
    onboarding = deps.load_json(deps.project_dir / "source_files" / "onboarding_config.json", {})
    state = deps.workspace_state()
    manifest_status = str(manifest.get("status") or "").strip()
    try:
        derived_status, derived_progress = deps.status_from_phase_files(deps.project_dir, manifest)
    except Exception:
        derived_status = manifest_status or "unknown"
        derived_progress = None
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}

    if manifest_status in USER_FACING_PROJECT_STATUSES:
        status_line = f"Current project pipeline status: {manifest_status}."
        if derived_status != manifest_status and derived_progress is not None:
            status_line += f" Derived workflow status: {derived_status} ({derived_progress}% complete)."
    else:
        status_line = f"Current project pipeline status: {derived_status}."
        if derived_progress is not None:
            status_line = f"Current project pipeline status: {derived_status} ({derived_progress}% complete)."
    lines = ["", "", status_line]
    approvals = state.get("approvals") if isinstance(state.get("approvals"), dict) else {}
    conversation_context = onboarding.get("conversationContext") if isinstance(onboarding, dict) else None
    if isinstance(conversation_context, dict) and conversation_context:
        lines.append("Project context learned in conversation:")
        for key, value in conversation_context.items():
            if isinstance(value, (str, int, float)) and str(value).strip():
                lines.append(f"- {key}: {value}")
            elif isinstance(value, list) and value:
                lines.append(f"- {key}: {', '.join(str(item) for item in value)}")
        bible_ready = bool(phases.get("phase_1", {}).get("status") in {"complete", "completed", "approved"}) if isinstance(phases.get("phase_1"), dict) else False
        references_ready = bool(
            phases.get("phase_4", {}).get("status") in {"complete", "completed", "approved"}
            or approvals.get("referencesApprovedAt")
        ) if isinstance(phases.get("phase_4"), dict) else bool(approvals.get("referencesApprovedAt"))
        operation_plan = plan_output_operations(
            project_context=conversation_context,
            bible_ready=bible_ready,
            references_ready=references_ready,
        )
        lines.append(f"Agent operation readiness: {operation_plan.get('status')}.")
        if operation_plan.get("operations"):
            lines.append("Available operation sequence: " + ", ".join(operation_plan["operations"]) + ".")
    for phase_num in range(8):
        phase = phases.get(f"phase_{phase_num}") if isinstance(phases, dict) else None
        if not isinstance(phase, dict):
            continue
        phase_status = str(phase.get("status") or "pending")
        if phase_status == "pending":
            continue
        lines.append(f"Phase {phase_num} ({PHASE_NAMES.get(phase_num, 'Unknown')}): {phase_status}.")

    approval_labels = {
        "skeletonApprovedAt": "Creative outline",
        "preAssetsApprovedAt": "Entities",
        "referencesApprovedAt": "Reference images",
        "scriptApprovedAt": "Script",
        "timelineApprovedAt": "Frames",
        "videoApprovedAt": "Video",
    }
    for key, label in approval_labels.items():
        value = approvals.get(key) if isinstance(approvals, dict) else None
        if value:
            lines.append(f"{label} approved at {value}.")

    change_requests = state.get("changeRequests")
    if isinstance(change_requests, list) and change_requests:
        latest = change_requests[-1]
        if isinstance(latest, dict):
            lines.append(
                "Latest review change request: "
                f"{latest.get('gate') or 'unknown gate'} at {latest.get('timestamp') or 'unknown time'}."
            )

    lines.append(
        "Use this stage context when answering operational questions. "
        "Do not announce it proactively unless the user asks."
    )
    return "\n".join(lines)
