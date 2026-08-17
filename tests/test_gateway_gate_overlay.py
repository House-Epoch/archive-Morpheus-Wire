"""A cold web pod must not report gates the database says are approved.

`pipeline.storyatom.recovery._load_approvals` reads approvals only from on-disk
workspace-state files. Gateway workspace reads deliberately avoid starting a
sidecar, so a pod that has never hydrated a project's scaffold has no such file
and derives every gate as unfulfilled.

`_overlay_durable_workspace_checkpoint` already corrected `project.status` and
`workflow.approvals` from the durable `user_projects` row, but left
`recovery.gates` on the cold-scaffold value -- so one payload disagreed with
itself. Live `Brandon`, immediately after the 2026-08-17 deploy: three real
approval timestamps in `workflow`, all six gates reported pending, and Studio
offering the references gate on a project already past script authoring.
"""

from __future__ import annotations

from pathlib import Path

from web.routes.gateway_bridge_projects import _overlay_durable_workspace_checkpoint


def _cold_pod_snapshot() -> dict:
    """What the snapshot builder produces with no local workspace-state file."""
    return {
        "project": {"status": "onboarding", "progress": 2},
        "workflow": {"approvals": {}},
        "recovery": {
            "gates": {
                "expected": 6,
                "complete": 0,
                "ready": False,
                "recoverable": True,
                "retryTargets": ["outline", "entity", "references"],
                "missing": ["outline", "entity", "references", "script", "timeline", "video"],
                "failed": [],
                "fulfilled": [],
                "pending": [
                    "outline",
                    "entity",
                    "references",
                    "script",
                    "timeline",
                    "video",
                ],
                "details": {},
            },
            "frames": {"expected": 30, "complete": 0, "ready": False},
        },
    }


_BRANDON_ROW = {
    "skeleton_approved_at": "2026-08-17T09:14:53.246601+00:00",
    "pre_assets_approved_at": "2026-08-17T09:15:49.353715+00:00",
    "references_approved_at": "2026-08-17T09:19:01.373756+00:00",
    "script_approved_at": None,
    "timeline_approved_at": None,
    "video_approved_at": None,
}


def test_durable_approvals_reach_the_gates_lane(tmp_path: Path) -> None:
    snapshot = _cold_pod_snapshot()
    _overlay_durable_workspace_checkpoint(snapshot, tmp_path, _BRANDON_ROW)

    gates = snapshot["recovery"]["gates"]
    assert gates["fulfilled"] == ["outline", "entity", "references"]
    assert gates["pending"] == ["script", "timeline", "video"]
    assert gates["complete"] == 3
    assert gates["details"]["references"]["fulfilled"] is True
    assert gates["details"]["script"]["fulfilled"] is False


def test_the_payload_does_not_disagree_with_itself(tmp_path: Path) -> None:
    """`workflow.approvals` and `recovery.gates` must tell the same story."""
    snapshot = _cold_pod_snapshot()
    _overlay_durable_workspace_checkpoint(snapshot, tmp_path, _BRANDON_ROW)

    approvals = snapshot["workflow"]["approvals"]
    gates = snapshot["recovery"]["gates"]
    key_for = {
        "outline": "skeletonApprovedAt",
        "entity": "preAssetsApprovedAt",
        "references": "referencesApprovedAt",
        "script": "scriptApprovedAt",
        "timeline": "timelineApprovedAt",
        "video": "videoApprovedAt",
    }
    for gate, key in key_for.items():
        stamped = bool(approvals.get(key))
        reported = gate in gates["fulfilled"]
        assert stamped == reported, (
            f"{gate}: workflow.approvals says {stamped}, recovery.gates says {reported}"
        )


def test_other_recovery_lanes_are_left_alone(tmp_path: Path) -> None:
    """The overlay owns gates only; media lanes stay as the snapshot built them."""
    snapshot = _cold_pod_snapshot()
    _overlay_durable_workspace_checkpoint(snapshot, tmp_path, _BRANDON_ROW)

    assert snapshot["recovery"]["frames"] == {
        "expected": 30,
        "complete": 0,
        "ready": False,
    }


def test_a_project_with_no_durable_approvals_stays_pending(tmp_path: Path) -> None:
    snapshot = _cold_pod_snapshot()
    _overlay_durable_workspace_checkpoint(snapshot, tmp_path, {})

    gates = snapshot["recovery"]["gates"]
    assert gates["fulfilled"] == []
    assert len(gates["pending"]) == 6


def test_a_snapshot_without_a_gates_lane_is_untouched(tmp_path: Path) -> None:
    snapshot = {"project": {}, "workflow": {}, "recovery": {"frames": {"expected": 1}}}
    _overlay_durable_workspace_checkpoint(snapshot, tmp_path, _BRANDON_ROW)
    assert snapshot["recovery"] == {"frames": {"expected": 1}}
