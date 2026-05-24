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


def test_phase3_does_not_own_project_cover_or_late_stage2_enrichment() -> None:
    phase3_driver = _read("pipeline/phases/phase_3_graph.py")
    runner = _read("pipeline/legacy_runner.py")

    assert "ensure_project_cover_art" not in phase3_driver
    assert "ensure_project_cover_art(" not in runner
    assert "PREFLIGHT GATE" not in runner
    assert "Phase 3 late enrichment" not in runner
    assert "from pipeline.ripple_protocol" not in runner
    assert "MORPHEUSWIRE_PHASE2_REP_LAYER_ENABLE" not in runner


def test_retired_ripple_overlay_surface_is_removed() -> None:
    assert not (REPO_ROOT / "pipeline" / "ripple_protocol").exists()
    assert not (REPO_ROOT / "agent_prompts" / "ripple_protocol").exists()
    assert not (REPO_ROOT / "docs" / "ripple_protocol.md").exists()


def test_phase5_frame_path_uses_single_sequential_prior_frame_route() -> None:
    phase5_driver = _read("pipeline/phases/phase_5_frames.py")
    runner = _read("pipeline/legacy_runner.py")
    phase5_body = runner.split("def _generate_final_frames", 1)[1].split(
        "def phase_5_frame_generation", 1
    )[0]

    assert "frame_continuity_lookback" in phase5_driver
    assert "strict sequence" in phase5_driver
    assert "FRAME_CONTINUITY_LOOKBACK" in runner
    assert "prior_frame_ladder_references as _prior_frame_ladder_references" in runner
    assert "apply_frame_continuity_ladder as _apply_frame_continuity_ladder" in runner
    assert "_prior_frame_ladder_references(" in phase5_body
    assert "_apply_frame_continuity_ladder(" in phase5_body
    assert "ThreadPoolExecutor" not in phase5_body
    assert "as_completed" not in phase5_body
    assert "FRAME_GEN_CONCURRENCY" not in runner
    assert "select_frame_ladder_reference" not in runner
