from __future__ import annotations

import json
from pathlib import Path

from pipeline.phase_reuse import detect_resume_phase, verify_prerequisites


def _fail(message: str) -> None:
    raise AssertionError(message)


def _verify_prerequisites(
    target_phase: int,
    *,
    project_dir: Path,
    manifest_path: Path,
    phase_reuse_status_fn,
) -> None:
    verify_prerequisites(
        target_phase,
        project_dir=project_dir,
        manifest_path=manifest_path,
        phase_reuse_status_fn=phase_reuse_status_fn,
        fail_fn=_fail,
        log_warn=lambda _message: None,
        log_ok=lambda _message: None,
    )


def test_phase_5_prerequisites_heal_ready_status_from_reusable_artifacts(
    tmp_path: Path,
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

    _verify_prerequisites(
        5,
        project_dir=tmp_path,
        manifest_path=manifest_path,
        phase_reuse_status_fn=lambda phase, project_dir: (True, []),
    )

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(5):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"
    assert "invalidatedAt" not in healed["phases"]["phase_1"]
    assert "invalidationReason" not in healed["phases"]["phase_1"]


def test_phase_5_prerequisites_heal_from_downstream_reference_artifacts(
    tmp_path: Path,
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

    def reuse_status(phase: int, project_dir: Path) -> tuple[bool, list[str]]:
        return (phase == 4, [] if phase == 4 else [f"phase_{phase} missing legacy marker"])

    _verify_prerequisites(
        5,
        project_dir=tmp_path,
        manifest_path=manifest_path,
        phase_reuse_status_fn=reuse_status,
    )

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(5):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"


def test_phase_4_prerequisites_heal_ready_status_from_graph_artifacts(
    tmp_path: Path,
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

    def reuse_status(phase: int, project_dir: Path) -> tuple[bool, list[str]]:
        return (phase in {0, 1, 3}, [] if phase in {0, 1, 3} else [f"phase_{phase} stale"])

    _verify_prerequisites(
        4,
        project_dir=tmp_path,
        manifest_path=manifest_path,
        phase_reuse_status_fn=reuse_status,
    )

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(4):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"


def test_phase_3_prerequisites_heal_manifest_checkpoint_status(
    tmp_path: Path,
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

    _verify_prerequisites(
        3,
        project_dir=tmp_path,
        manifest_path=manifest_path,
        phase_reuse_status_fn=lambda phase, project_dir: (True, []),
    )

    healed = json.loads(manifest_path.read_text(encoding="utf-8"))
    for phase in range(3):
        assert healed["phases"][f"phase_{phase}"]["status"] == "complete"


def test_phase_4_prerequisites_trust_completed_phase_3_without_density_regate(
    tmp_path: Path,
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

    _verify_prerequisites(
        4,
        project_dir=tmp_path,
        manifest_path=manifest_path,
        phase_reuse_status_fn=lambda phase, project_dir: (False, ["Dialogue density too low"]),
    )


def test_detect_resume_phase_returns_first_incomplete_manifest_phase(tmp_path: Path) -> None:
    manifest = {
        "phases": {
            "phase_0": {"status": "complete"},
            "phase_1": {"status": "pending"},
        }
    }

    phase = detect_resume_phase(
        manifest,
        project_dir=tmp_path,
        phase_reuse_status_fn=lambda _phase, _project_dir: (True, []),
    )

    assert phase == 1


def test_detect_resume_phase_reruns_complete_phase_with_bad_artifacts(tmp_path: Path) -> None:
    manifest = {
        "phases": {
            f"phase_{idx}": {"status": "complete"}
            for idx in range(8)
        }
    }
    warnings: list[str] = []

    phase = detect_resume_phase(
        manifest,
        project_dir=tmp_path,
        phase_reuse_status_fn=lambda phase_num, _project_dir: (
            False,
            ["graph/narrative_graph.json missing"],
        )
        if phase_num == 3
        else (True, []),
        log_warn=warnings.append,
    )

    assert phase == 3
    assert warnings == [
        "Resume will rerun phase 3 - existing artifacts are incomplete: graph/narrative_graph.json missing"
    ]


def test_detect_resume_phase_returns_eight_when_everything_reusable(tmp_path: Path) -> None:
    manifest = {
        "phases": {
            f"phase_{idx}": {"status": "complete"}
            for idx in range(8)
        }
    }

    phase = detect_resume_phase(
        manifest,
        project_dir=tmp_path,
        phase_reuse_status_fn=lambda _phase, _project_dir: (True, []),
    )

    assert phase == 8
