from __future__ import annotations

from datetime import datetime, timezone
import json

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


def test_default_worker_origin_is_hermetic_v2(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)

    assert server._resolve_worker_origin() == "deploy-hermetic-v2"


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
