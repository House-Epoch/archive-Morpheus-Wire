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


def test_reference_approval_routes_to_phase_4_when_manifest_phase_4_ready(tmp_path, monkeypatch) -> None:
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "creative_output" / "outline_skeleton.md").touch()
    monkeypatch.setattr(server, "_default_project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        server,
        "_phase_complete",
        lambda _manifest, phase_number: phase_number in {1, 2, 3},
    )

    assert server._next_pipeline_target(_manifest("ready"), _approved()) == (
        "reference_build",
        4,
    )


def test_reference_approval_heals_phase_4_manifest_when_artifacts_are_complete(tmp_path, monkeypatch) -> None:
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "creative_output" / "outline_skeleton.md").touch()
    monkeypatch.setattr(server, "_default_project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        server,
        "_phase_complete",
        lambda _manifest, phase_number: phase_number in {1, 2, 3, 4},
    )

    assert server._next_pipeline_target(_manifest("ready"), _approved()) == (
        "reference_build",
        4,
    )


def test_reference_approval_routes_to_phase_5_after_phase_4_is_complete(tmp_path, monkeypatch) -> None:
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "creative_output" / "outline_skeleton.md").touch()
    monkeypatch.setattr(server, "_default_project_dir", lambda: tmp_path)
    monkeypatch.setattr(
        server,
        "_phase_complete",
        lambda _manifest, phase_number: phase_number in {0, 1, 2, 3, 4},
    )

    assert server._next_pipeline_target(_manifest("complete"), _approved()) == (
        "frame_generation",
        5,
    )


def test_reference_build_command_runs_resume_through_phase_4(monkeypatch) -> None:
    monkeypatch.setattr(server, "_current_project_id", lambda: "project-test")
    monkeypatch.setattr(server, "_optional_current_project_dir", lambda: None)

    command = server._build_pipeline_job_command(4)

    assert command[1] == str(server.ORCHESTRATOR_PATH)
    assert "--resume" in command
    assert "--through-phase" in command
    assert command[command.index("--through-phase") + 1] == "4"
    assert "--phase" not in command


def test_preproduction_build_command_runs_resume_through_phase_3(monkeypatch) -> None:
    monkeypatch.setattr(server, "_current_project_id", lambda: "project-test")
    monkeypatch.setattr(server, "_optional_current_project_dir", lambda: None)

    command = server._build_pipeline_job_command(3)

    assert command[1] == str(server.ORCHESTRATOR_PATH)
    assert "--resume" in command
    assert "--through-phase" in command
    assert command[command.index("--through-phase") + 1] == "3"
    assert "--phase" not in command


def test_skeleton_build_command_runs_phase_1_directly(monkeypatch) -> None:
    monkeypatch.setattr(server, "_current_project_id", lambda: "project-test")
    monkeypatch.setattr(server, "_optional_current_project_dir", lambda: None)

    command = server._build_pipeline_job_command(1, skeleton_only=True)

    assert command[1] == str(server.ORCHESTRATOR_PATH)
    assert "--phase" in command
    assert command[command.index("--phase") + 1] == "1"
    assert "--skeleton-only" in command
    assert "--resume" not in command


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
