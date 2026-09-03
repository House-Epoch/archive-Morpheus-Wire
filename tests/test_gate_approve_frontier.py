"""Gate approve must enqueue durably without waiting on workspace snapshot."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

import web.sidecar_app as server


@pytest.mark.asyncio
async def test_gate_approve_response_returns_ack_when_snapshot_times_out(monkeypatch) -> None:
    async def _hang(_project_id: str) -> dict[str, Any]:
        await asyncio.sleep(60)
        return {}

    monkeypatch.setattr(server, "_GATE_APPROVE_SNAPSHOT_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(server, "_workspace_snapshot_async", _hang)
    monkeypatch.setattr(
        server,
        "_workspace_state",
        lambda: {"approvals": {"timelineApprovedAt": "2026-08-21T01:00:00Z"}},
    )

    payload = await server._gate_approve_response(
        "orchid_demo",
        gate="timeline",
        job_name="video_generation",
    )

    assert payload["approved"] is True
    assert payload["snapshotDeferred"] is True
    assert payload["jobName"] == "video_generation"
    assert payload["executionState"]["reasonCode"] == "gate_approved_snapshot_deferred"


@pytest.mark.asyncio
async def test_repair_approval_frontier_spawns_missing_next_job(
    monkeypatch, tmp_path: Path
) -> None:
    spawned: list[tuple[str, int]] = []
    project_dir = tmp_path / "orchid_demo"
    project_dir.mkdir()

    monkeypatch.setattr(server, "_assert_project", lambda _pid: project_dir)
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(
        server,
        "_workspace_state",
        lambda: {"approvals": {"timelineApprovedAt": "2026-08-21T01:00:00Z"}},
    )

    async def _no_active(_pid: str):
        return []

    async def _no_paused(_pid: str):
        return None

    async def _no_failed(_pid: str, _job: str):
        return None

    async def _spawn(job_name: str, target_phase: int, **_kwargs):
        spawned.append((job_name, target_phase))

    monkeypatch.setattr(server, "_active_queue_jobs", _no_active)
    monkeypatch.setattr(server, "_any_paused_queue_job", _no_paused)
    monkeypatch.setattr(server, "_failed_queue_job", _no_failed)
    monkeypatch.setattr(server, "load_json", lambda *_a, **_k: {})
    monkeypatch.setattr(server, "load_pipeline_invalidations", lambda *_a, **_k: {})
    monkeypatch.setattr(server, "pipeline_artifact_progress", lambda *_a, **_k: {})
    monkeypatch.setattr(
        server,
        "_next_pipeline_target",
        lambda *_a, **_k: ("video_generation", 6),
    )
    monkeypatch.setattr(server, "_pipeline_spawn_kwargs", lambda *_a, **_k: {})
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _spawn)

    token = server._set_project_context(project_dir)
    try:
        repaired = await server._repair_approval_frontier_if_needed("orchid_demo")
    finally:
        server._project_dir_var.reset(token)

    assert repaired is True
    assert spawned == [("video_generation", 6)]


@pytest.mark.asyncio
async def test_repair_approval_frontier_skips_when_active_job_exists(monkeypatch) -> None:
    monkeypatch.setattr(server, "_assert_project", lambda _pid: server.PROJECT_DIR)
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(
        server,
        "_workspace_state",
        lambda: {"approvals": {"timelineApprovedAt": "2026-08-21T01:00:00Z"}},
    )

    async def _active(_pid: str):
        return [{"job_key": "video_generation", "status": "running"}]

    monkeypatch.setattr(server, "_active_queue_jobs", _active)

    repaired = await server._repair_approval_frontier_if_needed("orchid_demo")
    assert repaired is False
