from __future__ import annotations

import json
from pathlib import Path

from web.workspace_state import (
    append_ui_event,
    clear_pipeline_invalidations,
    dirty_pipeline_phases,
    load_timeline_overrides,
    load_ui_events,
    load_workspace_state,
    mark_pipeline_invalidation,
    mark_project_file_change,
    save_timeline_overrides,
    save_workspace_state,
)


def test_workspace_state_normalizes_invalidations(tmp_path: Path) -> None:
    save_workspace_state(
        tmp_path,
        {
            "approvals": {"timelineApprovedAt": "yes"},
            "pipelineInvalidations": {
                "PHASE_5": {"dirtyAt": "now", "reason": "edited"},
                "bad": {"dirtyAt": "ignored"},
            },
        },
    )

    state = load_workspace_state(tmp_path)

    assert state["approvals"] == {"timelineApprovedAt": "yes"}
    assert state["pipelineInvalidations"] == {
        "phase_5": {
            "phase": 5,
            "dirtyAt": "now",
            "reason": "edited",
            "source": "",
            "subjectType": "",
            "subjectId": "",
        }
    }


def test_mark_and_clear_pipeline_invalidations(tmp_path: Path) -> None:
    mark_pipeline_invalidation(
        tmp_path,
        4,
        "reference_asset_updated",
        source="test",
        clear_approvals=("timelineApprovedAt",),
    )

    assert dirty_pipeline_phases(tmp_path) == [4, 5, 6, 7]

    clear_pipeline_invalidations(tmp_path, 4, 5)

    assert dirty_pipeline_phases(tmp_path) == [6, 7]


def test_mark_project_file_change_rewinds_manifest(tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "phases": {
                    "phase_1": {"status": "complete", "completedAt": "done"},
                    "phase_2": {"status": "complete"},
                }
            }
        ),
        encoding="utf-8",
    )

    result = mark_project_file_change(tmp_path, "source_files/pitch.md", source="test")
    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))

    assert result == {"startPhase": 1, "reason": "concept_source_updated"}
    assert manifest["phases"]["phase_1"]["status"] == "ready"
    assert "completedAt" not in manifest["phases"]["phase_1"]


def test_ui_events_and_timeline_overrides(tmp_path: Path) -> None:
    append_ui_event(tmp_path, {"type": "route", "ok": True})
    save_timeline_overrides(
        tmp_path,
        {"hiddenFrameIds": ["f1"], "expandedFrames": ["f2"], "frameOverrides": {"f1": {}}, "dialogueOverrides": {}},
        mark_dirty=False,
    )

    assert load_ui_events(tmp_path)[0]["type"] == "route"
    assert load_timeline_overrides(tmp_path)["hiddenFrameIds"] == ["f1"]
