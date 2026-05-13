from __future__ import annotations

import json
from pathlib import Path

from pipeline import legacy_runner as run_pipeline


def test_phase_5_prerequisites_heal_ready_status_from_reusable_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {
                        "status": "ready",
                        "invalidatedAt": "2026-05-06T00:00:00+00:00",
                        "invalidationReason": "preproduction_resume_requested",
                    },
                    "phase_2": {"status": "ready"},
                    "phase_3": {"status": "ready"},
                    "phase_4": {"status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(run_pipeline, "_phase_reuse_status", lambda phase, project_dir: (True, []))

    run_pipeline.verify_prerequisites(5)

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(5):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"
    assert "invalidatedAt" not in healed["phases"]["phase_1"]
    assert "invalidationReason" not in healed["phases"]["phase_1"]


def test_phase_5_prerequisites_heal_from_downstream_reference_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "ready"},
                    "phase_2": {"status": "pending"},
                    "phase_3": {"status": "pending"},
                    "phase_4": {"status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", manifest_path)

    def reuse_status(phase: int, project_dir: Path) -> tuple[bool, list[str]]:
        return (phase == 4, [] if phase == 4 else [f"phase_{phase} missing legacy marker"])

    monkeypatch.setattr(run_pipeline, "_phase_reuse_status", reuse_status)

    run_pipeline.verify_prerequisites(5)

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(5):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"


def test_phase_4_prerequisites_heal_ready_status_from_graph_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "ready"},
                    "phase_3": {"status": "ready"},
                    "phase_4": {"status": "pending"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", manifest_path)

    def reuse_status(phase: int, project_dir: Path) -> tuple[bool, list[str]]:
        return (phase in {0, 1, 3}, [] if phase in {0, 1, 3} else [f"phase_{phase} stale"])

    monkeypatch.setattr(run_pipeline, "_phase_reuse_status", reuse_status)

    run_pipeline.verify_prerequisites(4)

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(4):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"


def test_phase_3_prerequisites_heal_manifest_checkpoint_status(
    tmp_path: Path,
    monkeypatch,
) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "ready"},
                    "phase_2": {"status": "ready"},
                    "phase_3": {"status": "pending"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(run_pipeline, "_phase_reuse_status", lambda phase, project_dir: (True, []))

    run_pipeline.verify_prerequisites(3)

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(3):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"


def test_phase_4_prerequisites_trust_completed_phase_3_without_density_regate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "complete"},
                    "phase_4": {"status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(
        run_pipeline,
        "_phase_reuse_status",
        lambda phase, project_dir: (False, ["Dialogue density too low"]),
    )

    run_pipeline.verify_prerequisites(4)
