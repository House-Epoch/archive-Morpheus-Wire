from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def test_retired_phase2_healers_are_not_wired_into_core_runner() -> None:
    source = _read("pipeline/legacy_runner.py")

    assert "from pipeline import phase2_contract_healer" not in source
    assert "from pipeline import phase2_graph_healer" not in source
    assert "from pipeline import phase2_schema_auto_coerce" not in source
    assert "_phase2_heal_quality_issues(" not in source
    assert "_auto_coerce_phase_2_schema_misses(" not in source


def test_phase3_does_not_own_project_cover_or_late_rep_enrichment() -> None:
    phase3_driver = _read("pipeline/phases/phase_3_graph.py")
    runner = _read("pipeline/legacy_runner.py")

    assert "ensure_project_cover_art" not in phase3_driver
    assert "ensure_project_cover_art(" not in runner
    assert "PREFLIGHT GATE" not in runner
    assert "Phase 3 Ripple Protocol enrichment" not in runner


def test_phase5_frame_path_does_not_inject_previous_frame_lookback() -> None:
    phase5_driver = _read("pipeline/phases/phase_5_frames.py")
    runner = _read("pipeline/legacy_runner.py")

    assert "frame_continuity_ladder" not in phase5_driver
    assert "frame_continuity_lookback" not in phase5_driver
    assert "FRAME_CONTINUITY_LADDER" not in runner
    assert "FRAME_CONTINUITY_LOOKBACK" not in runner
    assert "apply_frame_continuity_ladder" not in runner
    assert "select_frame_ladder_reference" not in runner
