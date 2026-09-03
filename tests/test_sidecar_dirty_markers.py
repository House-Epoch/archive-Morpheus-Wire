from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from web.sidecar_dirty_markers import (
    mark_frame_regeneration_dirty,
    mark_timeline_video_dirty,
)


async def _noop_sync(project_id: str, approvals: dict[str, Any], **kwargs: Any) -> None:
    return None


@pytest.mark.asyncio
async def test_mark_timeline_video_dirty_invalidates_phase_6_and_syncs_approvals(tmp_path: Path) -> None:
    invalidations: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    syncs: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    async def sync(project_id: str, approvals: dict[str, Any], **kwargs: Any) -> None:
        syncs.append((project_id, approvals, kwargs))

    await mark_timeline_video_dirty(
        "duration_changed",
        source="timeline_duration",
        subject_id="f_001",
        project_dir=tmp_path,
        current_project_id=lambda: "project_1",
        workspace_state=lambda: {"approvals": {"referencesApprovedAt": "ok"}},
        mark_pipeline_invalidation=lambda *args, **kwargs: invalidations.append((args, kwargs)),
        sync_checkpoint_state_to_supabase=sync,
    )

    assert invalidations == [
        (
            (tmp_path, 6, "duration_changed"),
            {
                "source": "timeline_duration",
                "subject_type": "timeline",
                "subject_id": "f_001",
                "clear_approvals": ("timelineApprovedAt", "videoApprovedAt"),
            },
        )
    ]
    assert syncs == [("project_1", {"referencesApprovedAt": "ok"}, {"current_gate": None})]


@pytest.mark.asyncio
async def test_mark_frame_regeneration_dirty_invalidates_phase_5_and_syncs_approvals(tmp_path: Path) -> None:
    invalidations: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    syncs: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    async def sync(project_id: str, approvals: dict[str, Any], **kwargs: Any) -> None:
        syncs.append((project_id, approvals, kwargs))

    await mark_frame_regeneration_dirty(
        "frame_prompt_changed",
        source="timeline_prompt",
        subject_id="f_002",
        project_dir=tmp_path,
        current_project_id=lambda: "project_1",
        workspace_state=lambda: {"approvals": {"referencesApprovedAt": "ok"}},
        mark_pipeline_invalidation=lambda *args, **kwargs: invalidations.append((args, kwargs)),
        sync_checkpoint_state_to_supabase=sync,
    )

    assert invalidations == [
        (
            (tmp_path, 5, "frame_prompt_changed"),
            {
                "source": "timeline_prompt",
                "subject_type": "frame",
                "subject_id": "f_002",
                "clear_approvals": ("timelineApprovedAt", "videoApprovedAt"),
            },
        )
    ]
    assert syncs == [("project_1", {"referencesApprovedAt": "ok"}, {"current_gate": None})]


