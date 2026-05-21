from __future__ import annotations

import json
from pathlib import Path

from pipeline.phase_reuse import (
    detect_resume_phase,
    phase_2_reuse_issues,
    phase_3_outputs_cover_scene_drafts,
    phase_3_reuse_issues,
    project_resume_summary,
    verify_prerequisites,
)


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


def test_project_resume_summary_reports_first_incomplete_phase(tmp_path: Path) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "projectName": "Resume Summary",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )

    summary = project_resume_summary(
        tmp_path,
        phase_reuse_status_fn=lambda phase, project_dir: (True, []),
    )

    assert summary == {
        "project_name": "Resume Summary",
        "next_phase": 2,
        "reason": "ready",
        "issue": "",
    }


def test_project_resume_summary_reports_heal_issue_for_non_reusable_phase(tmp_path: Path) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "projectName": "Heal Summary",
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                },
            }
        ),
        encoding="utf-8",
    )

    def reuse_status(phase: int, project_dir: Path) -> tuple[bool, list[str]]:
        if phase == 1:
            return False, ["creative output stale"]
        return True, []

    summary = project_resume_summary(tmp_path, phase_reuse_status_fn=reuse_status)

    assert summary == {
        "project_name": "Heal Summary",
        "next_phase": 1,
        "reason": "heal",
        "issue": "creative output stale",
    }


def test_project_resume_summary_reports_complete_when_all_phases_reusable(tmp_path: Path) -> None:
    manifest_path = tmp_path / "project_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "projectName": "Complete Summary",
                "phases": {
                    f"phase_{phase}": {"status": "complete"}
                    for phase in range(7)
                },
            }
        ),
        encoding="utf-8",
    )

    summary = project_resume_summary(
        tmp_path,
        phase_reuse_status_fn=lambda phase, project_dir: (True, []),
    )

    assert summary == {
        "project_name": "Complete Summary",
        "next_phase": 7,
        "reason": "complete",
        "issue": "",
    }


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


def test_phase_3_reuse_accepts_morpheus_authoritative_artifacts(
    monkeypatch,
    tmp_path: Path,
) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"morpheusPipeline": {"authoritative": True}}),
        encoding="utf-8",
    )
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text("{}", encoding="utf-8")
    (tmp_path / "frames" / "prompts").mkdir(parents=True)
    (tmp_path / "frames" / "prompts" / "FRAME_001_image.json").write_text(
        "{}",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "pipeline.quality_gates.quality_gate_phase_3",
        lambda _project_dir: [],
    )

    assert phase_3_reuse_issues(tmp_path) == []
    assert phase_3_outputs_cover_scene_drafts(tmp_path)


def test_phase_2_reuse_requires_morpheus_story_after_outline(
    monkeypatch,
    tmp_path: Path,
) -> None:
    (tmp_path / "morpheus").mkdir()
    (tmp_path / "morpheus" / "outline.dsl").write_text("///WORLD\n", encoding="utf-8")
    monkeypatch.setattr(
        "pipeline.manifest_language._manifest_document_issues",
        lambda _project_dir: [],
    )

    assert phase_2_reuse_issues(tmp_path) == ["morpheus/story.dsl missing"]


def test_phase_3_reuse_keeps_legacy_video_and_dialogue_requirements(
    monkeypatch,
    tmp_path: Path,
) -> None:
    (tmp_path / "project_manifest.json").write_text(json.dumps({}), encoding="utf-8")
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "narrative_graph.json").write_text("{}", encoding="utf-8")
    (tmp_path / "frames" / "prompts").mkdir(parents=True)
    (tmp_path / "frames" / "prompts" / "frame_001_image.json").write_text(
        "{}",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "pipeline.quality_gates.quality_gate_phase_3",
        lambda _project_dir: [],
    )

    issues = phase_3_reuse_issues(tmp_path)

    assert "video/prompts missing assembled video prompts" in issues
    assert "logs/pipeline/dialogue_confirmation_report.json missing" in issues
