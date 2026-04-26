from __future__ import annotations

import json
from pathlib import Path

import server


def test_stage_context_summary_includes_manifest_phase_and_approval(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "logs").mkdir(parents=True)
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "status": "reference_review",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "pending"},
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "logs" / "ui_workspace_state.json").write_text(
        json.dumps(
            {
                "approvals": {"skeletonApprovedAt": "2026-04-26T05:00:00Z"},
                "changeRequests": [{"gate": "references", "timestamp": "2026-04-26T05:10:00Z"}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)

    summary = server._stage_context_summary()

    assert "Current project pipeline status: reference_review." in summary
    assert "Phase 0 (Project Scaffold): complete." in summary
    assert "Phase 3 (Asset Generation + Storyboards + Quality Gate): complete." in summary
    assert "Phase 4" not in summary
    assert "Skeleton approved at 2026-04-26T05:00:00Z." in summary
    assert "Latest review change request: references at 2026-04-26T05:10:00Z." in summary
