"""Pipeline invalidation helpers for sidecar workflow edits."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any


def _record_direct_graph_dirty(
    project_dir: Path, *, kind: str, target_id: str, reason: str
) -> None:
    """Best-effort graph-v5 DirtyRecord write-through for direct projects.

    Keeps the markers' legacy approvals/Supabase behavior untouched; the
    graph ledger simply gains the typed record the dirty-scoped renders
    consume. Legacy manifest projects no-op inside record_graph_dirty.
    """
    if not target_id:
        return
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        if open_story_atom_graph(project_dir).ready:
            # Native invalidation is the per-unit input-hash comparison. There
            # is no mutable dirty ledger to synchronize.
            return
        from pipeline.graph.v5.invalidation import record_graph_dirty

        record_graph_dirty(
            project_dir, kind=kind, target_id=target_id, reason=reason
        )
    except Exception:  # noqa: BLE001 - marker must never fail the sidecar edit
        return


def _clip_target_for_subject(project_dir: Path, subject_id: str) -> str:
    """Resolve a frame OR beat subject to its canonical clip id (clip_{beat_id}).

    Timeline routes pass beat ids (hero-frame selection) while media routes
    pass frame ids; both must reach the graph clip ledger.
    """
    if not subject_id:
        return ""
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        if story_atom.ready:
            if any(picture.cid == subject_id for picture in story_atom.frames()):
                return f"video_{subject_id}"
            return ""
        from web.workspace_graph_v5 import is_direct_graph, load_graph_v5

        payload = load_graph_v5(project_dir)
        if not is_direct_graph(payload):
            return ""
        beat_ids: set[str] = set()
        for frame in payload.get("frames") or []:
            if not isinstance(frame, dict):
                continue
            if frame.get("frame_id") == subject_id:
                beat_id = str(frame.get("beat_id") or "")
                return f"clip_{beat_id}" if beat_id else ""
            beat_ids.add(str(frame.get("beat_id") or ""))
        beat_ids.update(
            str(beat.get("beat_id") or "")
            for beat in payload.get("beats") or []
            if isinstance(beat, dict)
        )
        if subject_id in beat_ids:
            return f"clip_{subject_id}"
    except Exception:  # noqa: BLE001 - marker must never fail the sidecar edit
        return ""
    return ""


async def mark_timeline_video_dirty(
    reason: str,
    *,
    source: str,
    subject_id: str | None = None,
    project_dir: Path,
    current_project_id: Callable[[], str],
    workspace_state: Callable[[], dict[str, Any]],
    mark_pipeline_invalidation: Callable[..., Any],
    sync_checkpoint_state_to_supabase: Callable[..., Awaitable[None]],
) -> None:
    mark_pipeline_invalidation(
        project_dir,
        6,
        reason,
        source=source,
        subject_type="timeline",
        subject_id=subject_id,
        clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
    )
    _record_direct_graph_dirty(
        project_dir,
        kind="clip",
        target_id=_clip_target_for_subject(project_dir, str(subject_id or "")),
        reason=reason,
    )
    state = workspace_state()
    approvals = dict(state.get("approvals") or {})
    await sync_checkpoint_state_to_supabase(current_project_id(), approvals, current_gate=None)


async def mark_frame_regeneration_dirty(
    reason: str,
    *,
    source: str,
    subject_id: str | None = None,
    project_dir: Path,
    current_project_id: Callable[[], str],
    workspace_state: Callable[[], dict[str, Any]],
    mark_pipeline_invalidation: Callable[..., Any],
    sync_checkpoint_state_to_supabase: Callable[..., Awaitable[None]],
) -> None:
    mark_pipeline_invalidation(
        project_dir,
        5,
        reason,
        source=source,
        subject_type="frame",
        subject_id=subject_id,
        clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
    )
    _record_direct_graph_dirty(
        project_dir,
        kind="frame",
        target_id=str(subject_id or ""),
        reason=reason,
    )
    state = workspace_state()
    approvals = dict(state.get("approvals") or {})
    await sync_checkpoint_state_to_supabase(current_project_id(), approvals, current_gate=None)
