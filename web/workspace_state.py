from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from media.paths import (
    cast_composites_dir,
    frame_composed_dir,
    location_primary_dir,
    prop_generated_dir,
    video_clips_dir,
)


_WORKSPACE_SNAPSHOT_TTL_SECONDS = max(
    0.5,
    float(os.environ.get("MORPHEUSWIRE_WORKSPACE_SNAPSHOT_TTL_SECONDS", "5") or 5.0),
)
_WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE = 200
_WORKSPACE_SNAPSHOT_CACHE: dict[str, tuple[float, tuple[tuple[str, int, int, int], ...], dict[str, Any]]] = {}
_WORKSPACE_SNAPSHOT_KEY_FILES = (
    "project_manifest.json",
    "source_files/onboarding_config.json",
    "creative_output/outline_skeleton.md",
    "creative_output/creative_output.md",
    "bible/bible_cast.json",
    "bible/bible_locations.json",
    "bible/bible_props.json",
    "bible/bible_summary.json",
    "scene_packs/manifest.json",
    "graph/narrative_graph.json",
    # Direct/ensemble projects persist phase and rendered-artifact state here.
    # Reference writes must invalidate any pre-build workspace projection.
    "graph/narrative_graph.v5.json",
    "graph/production_state.json",
    "logs/ui_workspace_state.json",
    "logs/ui_timeline_overrides.json",
    "logs/ui_chat_history.json",
    "logs/pipeline/ui_phase_report.json",
    "reports/project_report.md",
    "reports/video_prompt_projection.md",
    "reports/project_cover_summary.md",
    "reports/project_cover.png",
    "reports/project_cover_meta.json",
    # The snapshot reads this into `reports.dialogueCoverage`, so it has to be
    # able to invalidate the snapshot. A signature match refreshes the cache
    # timestamp (see build_workspace_snapshot), so a project whose watched
    # paths have stopped changing keeps its cached copy indefinitely — a
    # finished comic served `dialogueCoverage: null` forever while the report
    # sat on disk beside it (live 2026-08-05).
    "reports/storyatom_dialogue_coverage.json",
)
_WORKSPACE_SNAPSHOT_KEY_DIRS = (
    "source_files",
    cast_composites_dir(),
    location_primary_dir(),
    prop_generated_dir(),
    frame_composed_dir(),
    "frames/prompts",
    video_clips_dir(),
    "video/export",
    "bible",
    "scene_packs",
    "story_atom",
)


def load_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def read_text(path: Path, fallback: str = "") -> str:
    if not path.exists():
        return fallback
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return fallback


def workspace_state_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "ui_workspace_state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ui_event_log_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "pipeline" / "ui_events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ui_phase_report_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "pipeline" / "ui_phase_report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _workspace_snapshot_cache_key(project_dir: Path) -> str:
    return str(project_dir.resolve())


def invalidate_workspace_snapshot_cache(project_dir: Path) -> None:
    _WORKSPACE_SNAPSHOT_CACHE.pop(_workspace_snapshot_cache_key(project_dir), None)


def _path_signature(path: Path) -> tuple[int, int, int]:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return (0, 0, 0)

    if path.is_file():
        return (1, stat.st_mtime_ns, stat.st_size)

    try:
        child_count = sum(1 for _ in path.iterdir())
    except Exception:
        child_count = 0
    return (child_count, stat.st_mtime_ns, 0)


def _workspace_snapshot_signature(project_dir: Path) -> tuple[tuple[str, int, int, int], ...]:
    parts: list[tuple[str, int, int, int]] = []
    for rel_path in _WORKSPACE_SNAPSHOT_KEY_FILES:
        exists_or_count, mtime_ns, size_or_total = _path_signature(project_dir / rel_path)
        parts.append((rel_path, exists_or_count, mtime_ns, size_or_total))
    for rel_path in _WORKSPACE_SNAPSHOT_KEY_DIRS:
        file_count, mtime_ns, total_size = _path_signature(project_dir / rel_path)
        parts.append((rel_path, file_count, mtime_ns, total_size))
    return tuple(parts)


def load_workspace_state(project_dir: Path) -> dict[str, Any]:
    data = load_json(
        workspace_state_path(project_dir),
        {
            "approvals": {},
            "changeRequests": [],
            "reviewEntityChanges": [],
            "pipelineInvalidations": {},
        },
    )
    if not isinstance(data, dict):
        data = {}
    return {
        "approvals": dict(data.get("approvals") or {}),
        "changeRequests": list(data.get("changeRequests") or []),
        "reviewEntityChanges": list(data.get("reviewEntityChanges") or []),
        "pipelineInvalidations": _normalize_pipeline_invalidations(data.get("pipelineInvalidations")),
    }


def save_workspace_state(project_dir: Path, state: dict[str, Any]) -> None:
    payload = {
        "approvals": dict(state.get("approvals") or {}),
        "changeRequests": list(state.get("changeRequests") or []),
        "reviewEntityChanges": list(state.get("reviewEntityChanges") or []),
        "pipelineInvalidations": _normalize_pipeline_invalidations(state.get("pipelineInvalidations")),
    }
    target = workspace_state_path(project_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp", prefix=f"{target.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, indent=2) + "\n")
        os.replace(tmp_path, str(target))
    except Exception:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise
    invalidate_workspace_snapshot_cache(project_dir)


def _normalize_pipeline_invalidations(value: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict):
        return {}

    normalized: dict[str, dict[str, Any]] = {}
    for raw_key, raw_payload in value.items():
        phase_key = str(raw_key or "").strip().lower()
        if not re.fullmatch(r"phase_\d+", phase_key):
            continue
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        try:
            phase_number = int(phase_key.split("_", 1)[1])
        except (IndexError, ValueError):
            continue
        normalized[phase_key] = {
            "phase": phase_number,
            "dirtyAt": str(payload.get("dirtyAt") or ""),
            "reason": str(payload.get("reason") or ""),
            "source": str(payload.get("source") or ""),
            "subjectType": str(payload.get("subjectType") or ""),
            "subjectId": str(payload.get("subjectId") or ""),
        }
    return normalized


def load_pipeline_invalidations(project_dir: Path) -> dict[str, dict[str, Any]]:
    state = load_workspace_state(project_dir)
    return _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))


def dirty_pipeline_phases(project_dir: Path) -> list[int]:
    invalidations = load_pipeline_invalidations(project_dir)
    phases: list[int] = []
    for key in invalidations:
        try:
            phases.append(int(key.split("_", 1)[1]))
        except (IndexError, ValueError):
            continue
    return sorted(set(phases))


def _parse_iso_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def mark_pipeline_invalidation(
    project_dir: Path,
    start_phase: int,
    reason: str,
    *,
    source: str = "ui",
    subject_type: str | None = None,
    subject_id: str | None = None,
    clear_approvals: tuple[str, ...] = (),
) -> dict[str, dict[str, Any]]:
    normalized_start = max(0, min(7, int(start_phase)))
    state = load_workspace_state(project_dir)
    invalidations = _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))
    timestamp = datetime.now(timezone.utc).isoformat()

    for phase_number in range(normalized_start, 8):
        phase_key = f"phase_{phase_number}"
        invalidations[phase_key] = {
            "phase": phase_number,
            "dirtyAt": timestamp,
            "reason": str(reason or "").strip(),
            "source": str(source or "").strip(),
            "subjectType": str(subject_type or "").strip(),
            "subjectId": str(subject_id or "").strip(),
        }

    approvals = dict(state.get("approvals") or {})
    for approval_key in clear_approvals:
        approvals.pop(approval_key, None)
    state["approvals"] = approvals
    state["pipelineInvalidations"] = invalidations
    save_workspace_state(project_dir, state)
    return invalidations


def clear_pipeline_invalidations(
    project_dir: Path,
    *phase_numbers: int,
    not_after: datetime | None = None,
) -> dict[str, dict[str, Any]]:
    state = load_workspace_state(project_dir)
    invalidations = _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))
    cutoff = not_after
    if isinstance(cutoff, datetime):
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
        else:
            cutoff = cutoff.astimezone(timezone.utc)
    for phase_number in phase_numbers:
        phase_key = f"phase_{int(phase_number)}"
        payload = invalidations.get(phase_key)
        if payload is None:
            continue
        if cutoff is None:
            invalidations.pop(phase_key, None)
            continue
        dirty_at = _parse_iso_datetime(payload.get("dirtyAt"))
        if dirty_at is None or dirty_at <= cutoff:
            invalidations.pop(phase_key, None)
    state["pipelineInvalidations"] = invalidations
    save_workspace_state(project_dir, state)
    return invalidations


def rewind_manifest_phases(
    project_dir: Path,
    start_phase: int,
    reason: str,
    *,
    source: str = "ui",
) -> dict[str, Any]:
    normalized_start = max(1, min(7, int(start_phase)))
    manifest_path = project_dir / "project_manifest.json"
    manifest = load_json(manifest_path, {})
    if not isinstance(manifest, dict):
        manifest = {}

    timestamp = datetime.now(timezone.utc).isoformat()
    phases = manifest.get("phases")
    if not isinstance(phases, dict):
        phases = {}

    for phase_number in range(normalized_start, 8):
        phase_key = f"phase_{phase_number}"
        phase_payload = phases.get(phase_key)
        if not isinstance(phase_payload, dict):
            phase_payload = {}
        phase_payload["status"] = "ready" if phase_number == normalized_start else "pending"
        phase_payload.pop("completedAt", None)
        phase_payload["invalidatedAt"] = timestamp
        phase_payload["invalidationReason"] = str(reason or "").strip()
        phase_payload["invalidationSource"] = str(source or "").strip()
        phases[phase_key] = phase_payload

    manifest["phases"] = phases
    manifest["updatedAt"] = timestamp
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def mark_project_file_change(
    project_dir: Path,
    rel_path: str | Path,
    *,
    source: str = "ui_write",
) -> dict[str, Any] | None:
    normalized = Path(rel_path).as_posix().lstrip("./")
    if not normalized:
        return None
    invalidate_workspace_snapshot_cache(project_dir)

    if normalized.startswith("source_files/"):
        reason = "concept_source_updated"
        mark_pipeline_invalidation(
            project_dir,
            1,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("skeletonApprovedAt", "preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        rewind_manifest_phases(project_dir, 1, reason, source=source)
        return {"startPhase": 1, "reason": reason}

    if normalized.startswith("creative_output/"):
        reason = "creative_output_updated"
        mark_pipeline_invalidation(
            project_dir,
            3,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("skeletonApprovedAt", "preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        rewind_manifest_phases(project_dir, 3, reason, source=source)
        return {"startPhase": 3, "reason": reason}

    if normalized.startswith("graph/"):
        reason = "graph_artifact_updated"
        mark_pipeline_invalidation(
            project_dir,
            5,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 5, "reason": reason}

    if normalized.startswith(("cast/", "locations/", "props/")):
        reason = "reference_asset_updated"
        mark_pipeline_invalidation(
            project_dir,
            5,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 5, "reason": reason}

    if normalized.startswith("frames/prompts/"):
        reason = "frame_prompt_updated"
        mark_pipeline_invalidation(
            project_dir,
            5,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 5, "reason": reason}

    if normalized.startswith("video/prompts/"):
        reason = "video_prompt_updated"
        mark_pipeline_invalidation(
            project_dir,
            6,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("videoApprovedAt",),
        )
        return {"startPhase": 6, "reason": reason}

    if normalized.startswith(f"{frame_composed_dir()}/"):
        reason = "frame_asset_updated"
        mark_pipeline_invalidation(
            project_dir,
            6,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 6, "reason": reason}

    if normalized.startswith(f"{video_clips_dir()}/"):
        reason = "video_clip_updated"
        mark_pipeline_invalidation(
            project_dir,
            7,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("videoApprovedAt",),
        )
        return {"startPhase": 7, "reason": reason}

    if normalized.startswith("video/export/"):
        reason = "video_export_updated"
        mark_pipeline_invalidation(
            project_dir,
            7,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("videoApprovedAt",),
        )
        return {"startPhase": 7, "reason": reason}

    return None


def append_ui_event(project_dir: Path, event: dict[str, Any]) -> None:
    path = ui_event_log_path(project_dir)
    payload = dict(event)
    payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def load_ui_events(project_dir: Path) -> list[dict[str, Any]]:
    path = ui_event_log_path(project_dir)
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except Exception:
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return events


def timeline_overrides_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "ui_timeline_overrides.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_timeline_overrides(project_dir: Path) -> dict[str, Any]:
    data = load_json(
        timeline_overrides_path(project_dir),
        {
            "hiddenFrameIds": [],
            "expandedFrames": [],
            "frameOverrides": {},
            "dialogueOverrides": {},
            "heroFrameByBeat": {},
        },
    )
    if not isinstance(data, dict):
        data = {}
    return {
        "hiddenFrameIds": list(data.get("hiddenFrameIds") or []),
        "expandedFrames": list(data.get("expandedFrames") or []),
        "frameOverrides": dict(data.get("frameOverrides") or {}),
        "dialogueOverrides": dict(data.get("dialogueOverrides") or {}),
        "heroFrameByBeat": dict(data.get("heroFrameByBeat") or {}),
    }


def save_timeline_overrides(project_dir: Path, overrides: dict[str, Any], *, mark_dirty: bool = True) -> None:
    path = timeline_overrides_path(project_dir)
    payload = {
        "hiddenFrameIds": list(overrides.get("hiddenFrameIds") or []),
        "expandedFrames": list(overrides.get("expandedFrames") or []),
        "frameOverrides": dict(overrides.get("frameOverrides") or {}),
        "dialogueOverrides": dict(overrides.get("dialogueOverrides") or {}),
        "heroFrameByBeat": dict(overrides.get("heroFrameByBeat") or {}),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    if mark_dirty:
        mark_pipeline_invalidation(
            project_dir,
            5,
            "timeline_override_updated",
            source="timeline_override",
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
