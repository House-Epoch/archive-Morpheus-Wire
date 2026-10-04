"""Pipeline invalidation helpers for sidecar workflow edits."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any


# Story Atom projects have no mutable dirty ledger. Invalidation is the
# per-unit input-hash comparison (``StoryAtomGraph.unit_is_current``), so the
# markers below only clear approvals and push checkpoint state; there is
# nothing further to record on the graph.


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
    canonical_authority: bool = False,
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
    state = workspace_state()
    approvals = dict(state.get("approvals") or {})
    if not canonical_authority:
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
    canonical_authority: bool = False,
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
    state = workspace_state()
    approvals = dict(state.get("approvals") or {})
    if not canonical_authority:
        await sync_checkpoint_state_to_supabase(current_project_id(), approvals, current_gate=None)
