from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from web.sidecar_dirty_markers import (
    mark_frame_regeneration_dirty,
    mark_timeline_video_dirty,
)
from web.workspace_graph_v5 import load_graph_v5

from tests.test_graph_v5_dirty_convergence import make_direct_project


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


@pytest.mark.asyncio
async def test_frame_marker_writes_graph_v5_frame_record_on_direct_projects(
    tmp_path: Path,
) -> None:
    make_direct_project(tmp_path)

    await mark_frame_regeneration_dirty(
        "frame_prompt_changed",
        source="timeline_prompt",
        subject_id="frame_1",
        project_dir=tmp_path,
        current_project_id=lambda: "project_1",
        workspace_state=lambda: {"approvals": {}},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        sync_checkpoint_state_to_supabase=_noop_sync,
    )

    keys = {
        (item["kind"], item["target_id"])
        for item in load_graph_v5(tmp_path)["dirty"]
    }
    assert ("frame", "frame_1") in keys
    # frame_1 is the clip's hero frame, so the clip downstream is planned.
    assert ("clip", "clip_beat_1") in keys


@pytest.mark.asyncio
async def test_timeline_marker_writes_graph_v5_clip_record_via_frames_beat(
    tmp_path: Path,
) -> None:
    make_direct_project(tmp_path)

    await mark_timeline_video_dirty(
        "duration_changed",
        source="timeline_duration",
        subject_id="frame_1",
        project_dir=tmp_path,
        current_project_id=lambda: "project_1",
        workspace_state=lambda: {"approvals": {}},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        sync_checkpoint_state_to_supabase=_noop_sync,
    )

    keys = {
        (item["kind"], item["target_id"])
        for item in load_graph_v5(tmp_path)["dirty"]
    }
    assert ("clip", "clip_beat_1") in keys
    assert not any(kind == "frame" for kind, _ in keys)


@pytest.mark.asyncio
async def test_timeline_marker_resolves_beat_id_subjects_to_clip_records(
    tmp_path: Path,
) -> None:
    # The hero-frame timeline route passes the BEAT id as subject_id; the
    # resolver must still reach the graph clip ledger.
    make_direct_project(tmp_path)

    await mark_timeline_video_dirty(
        "hero_frame_changed",
        source="timeline_hero_frame",
        subject_id="beat_1",
        project_dir=tmp_path,
        current_project_id=lambda: "project_1",
        workspace_state=lambda: {"approvals": {}},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        sync_checkpoint_state_to_supabase=_noop_sync,
    )

    keys = {
        (item["kind"], item["target_id"])
        for item in load_graph_v5(tmp_path)["dirty"]
    }
    assert ("clip", "clip_beat_1") in keys
    assert not any(kind == "frame" for kind, _ in keys)


@pytest.mark.asyncio
async def test_markers_stay_silent_on_legacy_projects(tmp_path: Path) -> None:
    # No direct graph: the marker keeps its legacy behavior and the graph
    # write-through is a no-op instead of an error.
    await mark_frame_regeneration_dirty(
        "frame_prompt_changed",
        source="timeline_prompt",
        subject_id="f_002",
        project_dir=tmp_path,
        current_project_id=lambda: "project_1",
        workspace_state=lambda: {"approvals": {}},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        sync_checkpoint_state_to_supabase=_noop_sync,
    )

    assert load_graph_v5(tmp_path) == {}
