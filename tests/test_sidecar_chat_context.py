from __future__ import annotations

from pathlib import Path
from typing import Any

from web.sidecar_chat_context import (
    ChatContextDependencies,
    focus_summary,
    focus_target_context_summary,
    stage_context_summary,
)


def _deps(
    project_dir: Path,
    *,
    frame_context: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
    state: dict[str, Any] | None = None,
    status: tuple[str, int | None] = ("timeline_review", 75),
) -> ChatContextDependencies:
    def build_frame_context(_project_dir: Path, _frame_id: str) -> dict[str, Any] | None:
        return frame_context

    def load_json(_path: Path, _default: Any) -> Any:
        return manifest if manifest is not None else {}

    return ChatContextDependencies(
        project_dir=project_dir,
        build_frame_context=build_frame_context,
        frame_image_path=lambda frame_id: f"frames/composed/{frame_id}_gen.png",
        frame_video_path=lambda frame_id: f"video/clips/{frame_id}.mp4",
        load_json=load_json,
        workspace_state=lambda: state or {},
        status_from_phase_files=lambda _project_dir, _manifest: status,
    )


def test_focus_target_context_summary_handles_outline_edit_context(tmp_path: Path) -> None:
    summary = focus_target_context_summary(
        {
            "id": "cast_ava",
            "context": "Make Ava less formal",
            "editSectionType": "cast",
            "editEntityId": "cast_ava",
        },
        _deps(tmp_path),
    )

    assert "Outline focus context: Make Ava less formal" in summary
    assert "edit_skeleton_section(section_type='cast', entity_id='cast_ava'" in summary


def test_focus_target_context_summary_includes_frame_asset_context(tmp_path: Path) -> None:
    summary = focus_target_context_summary(
        {"type": "frame", "id": "f_001"},
        _deps(
            tmp_path,
            frame_context={
                "frame": {
                    "beat_id": "beat_1",
                    "dialogue_ids": ["d_1", "d_2"],
                    "action_summary": "Ava crosses the room.",
                }
            },
        ),
    )

    assert "Focused frame asset context for f_001" in summary
    assert "image_path=frames/composed/f_001_gen.png" in summary
    assert "video_path=video/clips/f_001.mp4" in summary
    assert "beat_id=beat_1" in summary
    assert "dialogue_ids=d_1, d_2" in summary


def test_focus_summary_prefers_multi_focus_context(tmp_path: Path) -> None:
    summary = focus_summary(
        None,
        [{"type": "frame", "id": "f_001", "name": "Frame 1"}, {"type": "prop", "id": "prop_radio"}],
        _deps(tmp_path, frame_context={"frame": {"action_summary": "Signal"}}),
    )

    assert "Current focus selection: frame::f_001 (Frame 1); prop::prop_radio (None)" in summary
    assert "Focused frame asset context for f_001" in summary


def test_stage_context_summary_includes_status_approvals_and_latest_change(tmp_path: Path) -> None:
    summary = stage_context_summary(
        _deps(
            tmp_path,
            manifest={
                "status": "generating_frames",
                "phases": {
                    "phase_4": {"status": "complete"},
                    "phase_5": {"status": "running"},
                },
            },
            state={
                "approvals": {"referencesApprovedAt": "2026-05-01T00:00:00Z"},
                "changeRequests": [{"gate": "timeline", "timestamp": "2026-05-02T00:00:00Z"}],
            },
            status=("timeline_review", 72),
        )
    )

    assert "Current project pipeline status: generating_frames." in summary
    assert "Derived workflow status: timeline_review (72% complete)." in summary
    assert "Phase 4 (Reference Image Populate): complete." in summary
    assert "Reference images approved at 2026-05-01T00:00:00Z." in summary
    assert "Latest review change request: timeline at 2026-05-02T00:00:00Z." in summary
