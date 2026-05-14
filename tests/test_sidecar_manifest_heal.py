from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_manifest_heal import (
    atomic_write_manifest,
    has_rep_heal_marker,
    heal_manifest_phase_complete_from_artifacts,
    maybe_heal_stale_rep_converge_block,
)


class FakePipelinePersistence:
    def __init__(self, row: dict[str, Any] | None = None) -> None:
        self.row = row
        self.updates: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        assert project_id == "project_1"
        assert job_key == "preproduction_build"
        return self.row

    async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
        self.updates.append(kwargs)
        return kwargs

    async def append_pipeline_event(self, **kwargs: Any) -> None:
        self.events.append(kwargs)


def test_atomic_write_manifest_writes_json(tmp_path: Path) -> None:
    atomic_write_manifest(tmp_path, {"version": 2, "status": "ready"})

    assert json.loads((tmp_path / "project_manifest.json").read_text()) == {
        "version": 2,
        "status": "ready",
    }


def test_has_rep_heal_marker_respects_version() -> None:
    manifest = {
        "autoResolved": [
            {"kind": "other", "to_version": 9},
            {"kind": "rep_round_cap_bumped", "to_version": 2},
        ]
    }

    assert has_rep_heal_marker(manifest, 2)
    assert not has_rep_heal_marker(manifest, 3)


def test_heal_manifest_phase_complete_from_artifacts_promotes_phase(tmp_path: Path) -> None:
    syncs: list[tuple[Path, str]] = []
    events: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    manifest = {
        "version": 4,
        "status": "phase_3_complete",
        "phases": {
            "phase_4": {
                "status": "ready",
                "blockedReason": "stale",
                "invalidatedAt": "old",
            }
        },
    }

    healed = heal_manifest_phase_complete_from_artifacts(
        "project_1",
        tmp_path,
        manifest,
        4,
        5,
        reason="test_heal",
        manifest_phase_complete=lambda _manifest, _phase: False,
        is_phase_artifact_complete=lambda _project_dir, _manifest, _phase: True,
        log_exception=lambda *args, **kwargs: None,
        log_event=lambda *args, **kwargs: events.append((args, kwargs)),
        schedule_manifest_sync=lambda project_dir, *, reason: syncs.append((project_dir, reason)),
    )

    assert healed["status"] == "phase_4_complete"
    assert healed["version"] == 5
    assert healed["phases"]["phase_4"]["status"] == "complete"
    assert "blockedReason" not in healed["phases"]["phase_4"]
    assert "invalidatedAt" not in healed["phases"]["phase_4"]
    assert healed["phases"]["phase_5"]["status"] == "ready"
    assert json.loads((tmp_path / "project_manifest.json").read_text())["status"] == "phase_4_complete"
    assert syncs == [(tmp_path, "test_heal")]
    assert events[0][0][2] == "artifact_complete_manifest_healed"


@pytest.mark.asyncio
async def test_maybe_heal_stale_rep_converge_block_clears_manifest_and_failed_job(tmp_path: Path) -> None:
    row = {
        "status": "error",
        "progress": 15,
        "active_phase": 2,
        "target_phase": 3,
        "payload": {
            "dead_lettered": True,
            "failure_cause": "rep_did_not_converge",
            "attempt_count": 3,
            "last_claim_at": "old",
        },
        "result": {"error": "failed"},
        "worker_name": "worker-1",
    }
    persistence = FakePipelinePersistence(row)
    syncs: list[tuple[Path, str]] = []
    events: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    manifest = {
        "version": 2,
        "status": "phase_2_blocked",
        "phases": {
            "phase_2": {
                "status": "blocked",
                "blockedReason": "rep_did_not_converge",
                "blockedAt": "2026-05-14T00:00:00+00:00",
                "blockedDetails": {
                    "rep_round_cap_version": 1,
                    "rep_max_rounds": 7,
                },
            }
        },
    }

    result = await maybe_heal_stale_rep_converge_block(
        "project_1",
        tmp_path,
        manifest,
        persistence,
        current_rep_round_cap_version=3,
        queue_execution_enabled=lambda: True,
        resolve_worker_origin=lambda: "deploy-hermetic-v2",
        log_exception=lambda *args, **kwargs: None,
        log_event=lambda *args, **kwargs: events.append((args, kwargs)),
        schedule_manifest_sync=lambda project_dir, *, reason: syncs.append((project_dir, reason)),
    )

    assert result is not None
    assert result["from_version"] == 1
    assert result["to_version"] == 3
    assert result["cleared_job_keys"] == ["preproduction_build"]
    written = json.loads((tmp_path / "project_manifest.json").read_text())
    assert written["status"] == "phase_1_complete"
    assert written["version"] == 3
    assert written["phases"]["phase_2"]["status"] == "ready"
    assert "blockedReason" not in written["phases"]["phase_2"]
    assert written["autoResolved"][0]["kind"] == "rep_round_cap_bumped"
    assert syncs == [(tmp_path, "rep_round_cap_heal")]

    assert len(persistence.updates) == 1
    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["cancel_requested"] is False
    assert update["attempt_count"] == 0
    assert update["next_eligible_at"] is None
    assert update["payload"]["prior_failure_cause"] == "rep_did_not_converge"
    assert update["payload"]["failure_cleared_prior_attempts"] == 3
    assert update["payload"]["worker_origin"] == "deploy-hermetic-v2"
    assert "dead_lettered" not in update["payload"]
    assert persistence.events[0]["event"] == "auto_healed_rep_converge_block"
    assert events[0][0][2] == "auto_healed_rep_converge_block"


@pytest.mark.asyncio
async def test_maybe_heal_stale_rep_converge_block_skips_current_cap(tmp_path: Path) -> None:
    manifest = {
        "phases": {
            "phase_2": {
                "status": "blocked",
                "blockedReason": "rep_did_not_converge",
                "blockedDetails": {"rep_round_cap_version": 3},
            }
        }
    }

    result = await maybe_heal_stale_rep_converge_block(
        "project_1",
        tmp_path,
        manifest,
        FakePipelinePersistence(),
        current_rep_round_cap_version=3,
        queue_execution_enabled=lambda: True,
        resolve_worker_origin=lambda: "deploy-hermetic-v2",
        log_exception=lambda *args, **kwargs: None,
        log_event=lambda *args, **kwargs: None,
        schedule_manifest_sync=lambda *args, **kwargs: None,
    )

    assert result is None
    assert not (tmp_path / "project_manifest.json").exists()
