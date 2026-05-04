from __future__ import annotations

from datetime import datetime, timezone

import server


def _manifest(phase_4_status: str = "ready") -> dict:
    return {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "complete"},
            "phase_2": {"status": "complete"},
            "phase_3": {"status": "complete"},
            "phase_4": {"status": phase_4_status},
            "phase_5": {"status": "pending"},
        }
    }


def _approved() -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "preAssetsApprovedAt": now,
        "referencesApprovedAt": now,
    }


def test_reference_approval_routes_to_phase_4_when_manifest_phase_4_ready(monkeypatch) -> None:
    monkeypatch.setattr(
        server,
        "_phase_complete",
        lambda _manifest, phase_number: phase_number in {1, 2, 3},
    )

    assert server._next_pipeline_target(_manifest("ready"), _approved()) == (
        "reference_build",
        4,
    )


def test_reference_approval_heals_phase_4_manifest_when_artifacts_are_complete(monkeypatch) -> None:
    monkeypatch.setattr(
        server,
        "_phase_complete",
        lambda _manifest, phase_number: phase_number in {1, 2, 3, 4},
    )

    assert server._next_pipeline_target(_manifest("ready"), _approved()) == (
        "reference_build",
        4,
    )


def test_reference_approval_routes_to_phase_5_after_phase_4_is_complete(monkeypatch) -> None:
    monkeypatch.setattr(
        server,
        "_phase_complete",
        lambda _manifest, phase_number: phase_number in {0, 1, 2, 3, 4},
    )

    assert server._next_pipeline_target(_manifest("complete"), _approved()) == (
        "frame_generation",
        5,
    )
