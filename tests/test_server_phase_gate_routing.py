from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json

import pytest
from fastapi import HTTPException

import persistence.runtime as persistence_runtime
import web.sidecar_app as server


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


# Routing no longer reads manifest phase rows. next_pipeline_target loads the
# project's graph-v5 and delegates to ensemble_next_operation:
#
#   "Progression derives from the graph-v5 gate ladder + native artifact
#    fields, never from manifest phase rows."
#       -- web/sidecar_pipeline_gates.next_pipeline_target
#
# The three tests that used to live here drove routing purely from a synthetic
# manifest with no graph on disk, so they asserted a contract that was
# deliberately deleted. The ladder itself is covered against real graphs in
# tests/test_workspace_progress_v5.py and tests/test_video_gate.py; what is
# worth pinning HERE is the delegation itself.


def test_routing_ignores_manifest_phase_rows_without_a_graph(tmp_path, monkeypatch) -> None:
    """A complete-looking manifest routes nowhere on its own."""
    monkeypatch.setattr(server, "_default_project_dir", lambda: tmp_path)
    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(server, "_phase_complete", lambda _m, _n: True)

    assert server._next_pipeline_target(_manifest("complete"), _approved()) is None


def test_routing_delegates_to_the_graph_v5_ladder(tmp_path, monkeypatch) -> None:
    """The manifest is inert; the graph decides."""
    import web.sidecar_pipeline_gates as gates

    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(gates, "load_graph_v5", lambda _dir: {"schema_version": 5})
    monkeypatch.setattr(
        "web.workspace_progress_v5.ensemble_next_operation",
        lambda _graph, _approvals, renders_video=True, renders_comic=False,
        project_dir=None: ("reference_build", 4),
    )

    assert server._next_pipeline_target(_manifest("pending"), {}) == ("reference_build", 4)


def _bind_project(monkeypatch, tmp_path):
    """build_pipeline_job_command is project-scoped: it reads the onboarding
    config to derive the phase-6 per-scope ladder, so it needs a real dir."""
    project = tmp_path / "project-test"
    (project / "source_files").mkdir(parents=True, exist_ok=True)
    (project / "source_files" / "onboarding_config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(server, "_current_project_id", lambda: "project-test")
    monkeypatch.setattr(server, "_current_project_dir", lambda: project)
    return project


def test_reference_build_command_targets_phase_4(monkeypatch, tmp_path) -> None:
    _bind_project(monkeypatch, tmp_path)

    command = server._build_pipeline_job_command(4)

    assert command[1:3] == ["-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "4"
    assert "--skeleton-only" not in command


def test_preproduction_build_command_targets_phase_3(monkeypatch, tmp_path) -> None:
    _bind_project(monkeypatch, tmp_path)

    command = server._build_pipeline_job_command(3)

    assert command[1:3] == ["-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "3"
    assert "--skeleton-only" not in command


def test_skeleton_build_command_targets_phase_1_with_skeleton_only(monkeypatch, tmp_path) -> None:
    _bind_project(monkeypatch, tmp_path)

    command = server._build_pipeline_job_command(1, skeleton_only=True)

    assert command[1:3] == ["-m", "pipeline.ensemble.worker_bridge"]
    assert command[command.index("--target-phase") + 1] == "1"
    assert "--skeleton-only" in command


def test_default_worker_origin_is_railway_prod(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    for name in (
        "RAILWAY_DEPLOYMENT_ID",
        "RAILWAY_SERVICE_ID",
        "RAILWAY_SERVICE_NAME",
        "RAILWAY_PROJECT_ID",
        "K_SERVICE",
        "FLY_APP_NAME",
        "RENDER_SERVICE_ID",
        "AWS_EXECUTION_ENV",
    ):
        monkeypatch.delenv(name, raising=False)

    # A bare process is isolated; only a hosted runtime joins production by
    # default (live 2026-09-02: laptop workers claimed production jobs).
    assert server._resolve_worker_origin() == "local-dev"
    monkeypatch.setenv("RAILWAY_SERVICE_NAME", "web")
    assert server._resolve_worker_origin() == "railway-prod"


def test_phase_4_artifact_heal_promotes_stale_manifest(tmp_path, monkeypatch) -> None:
    manifest = _manifest("ready") | {"version": 12}
    (tmp_path / "project_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(
        server,
        "is_phase_artifact_complete",
        lambda _project_dir, _manifest, phase_number: phase_number == 4,
    )
    monkeypatch.setattr(persistence_runtime, "schedule_manifest_sync", lambda *_args, **_kwargs: None)

    healed = server._heal_manifest_phase_complete_from_artifacts(
        "project-test",
        tmp_path,
        manifest,
        4,
        5,
        reason="test",
    )

    assert healed["phases"]["phase_4"]["status"] == "complete"
    assert healed["phases"]["phase_5"]["status"] == "ready"
    assert healed["version"] == 13

    persisted = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    assert persisted["phases"]["phase_4"]["status"] == "complete"
    assert persisted["phases"]["phase_5"]["status"] == "ready"


def test_video_approval_enqueues_export_immediately(tmp_path, monkeypatch) -> None:
    project_id = "project-test"
    state = {"approvals": {"timelineApprovedAt": "2026-07-30T00:00:00+00:00"}}
    spawned: list[tuple[str, int, dict]] = []

    async def sync_checkpoint(*_args, **_kwargs) -> None:
        return None

    async def spawn(job_name: str, target_phase: int, **kwargs) -> None:
        spawned.append((job_name, target_phase, kwargs))

    async def snapshot(_project_id: str) -> dict:
        return {"id": project_id}

    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(server, "_assert_project", lambda _project_id: tmp_path)
    monkeypatch.setattr(server, "_workspace_state", lambda: state)
    monkeypatch.setattr(server, "load_json", lambda _path, fallback: {})
    monkeypatch.setattr(server, "uses_ensemble_engine", lambda _onboarding: True)
    monkeypatch.setattr(
        "web.workspace_graph_v5.load_graph_v5",
        lambda _project_dir: {"schema_version": 5},
    )
    monkeypatch.setattr(
        "web.workspace_progress_v5.ensemble_deliverable_rendered",
        lambda _graph, _onboarding: True,
    )
    monkeypatch.setattr(
        server,
        "_apply_gate_approval",
        lambda _state, _gate: {
            **_state["approvals"],
            "videoApprovedAt": "2026-07-30T00:01:00+00:00",
        },
    )
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", sync_checkpoint)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(
        server,
        "_pipeline_spawn_kwargs",
        lambda _job_name, _target_phase: {},
    )
    monkeypatch.setattr(server, "_workspace_snapshot_async", snapshot)

    result = asyncio.run(server._continue_workflow_gate(project_id, "video"))

    assert result == {"id": project_id}
    assert spawned == [
        (
            "export",
            7,
            {},
        )
    ]


@pytest.mark.parametrize("gate", ["skeleton", "outline"])
def test_outline_approval_starts_the_spatial_build_under_either_spelling(
    gate, tmp_path, monkeypatch
) -> None:
    """`outline` is the spec's name for this rung and `skeleton` the UI alias.

    Dispatching on the alias alone let an approve sent under the name the
    workspace itself publishes (`executionState.gate`) validate, fall through
    to the terminal `else`, and answer 200 without recording the approval or
    queueing phase 3 — so the project sat at `skeleton_review` reporting
    "Review and approve this step to continue." however often it was clicked.
    """
    project_id = "project-test"
    state: dict = {"approvals": {}}
    spawned: list[tuple[str, int, dict]] = []
    synced: list[dict] = []

    async def sync_checkpoint(_project_id, approvals, **kwargs) -> None:
        synced.append({"approvals": approvals, **kwargs})

    async def spawn(job_name: str, target_phase: int, **kwargs) -> None:
        spawned.append((job_name, target_phase, kwargs))

    async def snapshot(_project_id: str) -> dict:
        return {"id": project_id}

    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(server, "_assert_project", lambda _project_id: tmp_path)
    monkeypatch.setattr(server, "_workspace_state", lambda: state)
    monkeypatch.setattr(
        server,
        "_apply_gate_approval",
        lambda _state, _gate: {"skeletonApprovedAt": "2026-08-21T00:00:00+00:00"},
    )
    monkeypatch.setattr(server, "_sync_checkpoint_state_to_supabase", sync_checkpoint)
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(server, "_workspace_snapshot_async", snapshot)

    result = asyncio.run(server._continue_workflow_gate(project_id, gate))

    assert result == {"id": project_id}
    assert spawned == [
        ("preproduction_build", 3, {"display_name": "Spatial Scene Plan"})
    ]
    assert synced == [
        {
            "approvals": {"skeletonApprovedAt": "2026-08-21T00:00:00+00:00"},
            "current_gate": None,
        }
    ]


def test_a_recognized_gate_with_no_continuation_fails_loudly(tmp_path, monkeypatch) -> None:
    """The terminal `else` must not answer 200 for a dispatchable gate.

    Returning a snapshot from there is what made the outline hole invisible:
    the caller saw success while nothing had been recorded or queued.
    """
    spawned: list[tuple[str, int, dict]] = []

    async def spawn(job_name: str, target_phase: int, **kwargs) -> None:
        spawned.append((job_name, target_phase, kwargs))

    async def snapshot(_project_id: str) -> dict:
        return {"id": "project-test"}

    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(server, "_assert_project", lambda _project_id: tmp_path)
    monkeypatch.setattr(server, "_workspace_state", lambda: {"approvals": {}})
    # Stand in for a future contract rung that validates but has no branch.
    monkeypatch.setattr(server, "_approval_key", lambda _gate: "someLaterApprovedAt")
    # Reachable so a regression surfaces as a successful no-op response rather
    # than an unrelated error from the real snapshot path.
    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(server, "_workspace_snapshot_async", snapshot)

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(server._continue_workflow_gate("project-test", "not_dispatched"))

    assert excinfo.value.status_code == 500
    assert excinfo.value.detail["error"] == "approval_gate_not_dispatched"
    assert spawned == []
