from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def test_retired_phase2_healers_are_not_wired_into_core_runner() -> None:
    source = _read("pipeline/orchestrator.py")

    assert not (REPO_ROOT / "pipeline" / "phase2_contract_healer.py").exists()
    assert not (REPO_ROOT / "pipeline" / "phase2_graph_healer.py").exists()
    assert not (REPO_ROOT / "pipeline" / "phase2_schema_auto_coerce.py").exists()
    assert "from pipeline import phase2_contract_healer" not in source
    assert "from pipeline import phase2_graph_healer" not in source
    assert "from pipeline import phase2_schema_auto_coerce" not in source
    assert "_phase2_heal_quality_issues(" not in source
    assert "_auto_coerce_phase_2_schema_misses(" not in source


def test_retired_phase2_prose_rep_prompt_and_fallback_are_removed() -> None:
    runner = _read("pipeline/orchestrator.py")
    phase2_driver = _read("pipeline/phases/phase_2_writer.py")

    assert not (REPO_ROOT / "agent_prompts" / "creative_writer_rep.md").exists()
    assert not (REPO_ROOT / "pipeline" / "phase2_round_snapshot.py").exists()
    assert not (REPO_ROOT / "pipeline" / "schema_rep_rounds.py").exists()
    assert not (REPO_ROOT / "pipeline" / "graph" / "coordinator.py").exists()
    assert not (REPO_ROOT / "pipeline" / "graph" / "guiding_agents.py").exists()
    assert not (REPO_ROOT / "pipeline" / "graph" / "entity_enricher.py").exists()
    assert not (REPO_ROOT / "pipeline" / "graph" / "qa_agent.py").exists()
    assert not (REPO_ROOT / "pipeline" / "graph" / "prose_schema_counterwave.py").exists()
    assert not (REPO_ROOT / "pipeline" / "graph" / "schema_keeper_sensitivities.py").exists()
    assert "_phase_2_creative_writer_rep_legacy" not in runner
    assert "creative_writer_rep.md" not in runner
    assert "run_legacy_prose_writer" not in phase2_driver


def test_phase3_does_not_own_project_cover_or_late_stage2_enrichment() -> None:
    phase3_driver = _read("pipeline/phases/phase_3_graph.py")
    runner = _read("pipeline/orchestrator.py")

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
    runner = _read("pipeline/orchestrator.py")
    # _generate_final_frames moved out of legacy_runner per B.2 slice 17;
    # the body lives in pipeline/phases/phase_5_frames.py, which is the file
    # that drives Phase 5 frame generation (the orchestrator only dispatches).
    phase5_body = phase5_driver.split("def _generate_final_frames", 1)[1].split(
        "def phase_5_frame_generation", 1
    )[0]

    # Single sequential route: one in-order loop over graph.frame_order,
    # no concurrent fan-out, no alternate ladder-selection route.
    assert "strict sequence" in phase5_driver
    # May use a local frame_order copy (e.g. after TEST_MAX_FRAMES cap)
    assert (
        "for i, frame_id in enumerate(graph.frame_order, 1)" in phase5_body
        or "for i, frame_id in enumerate(frame_order, 1)" in phase5_body
    )
    assert "ThreadPoolExecutor" not in phase5_body
    assert "as_completed" not in phase5_body
    assert "FRAME_GEN_CONCURRENCY" not in phase5_driver
    assert "select_frame_ladder_reference" not in phase5_driver

    # The prior composed frame is a soft continuity anchor, APPENDED as the
    # LAST reference (scene-scoped, immediate prior only). The reference pack
    # ships the directional camera-view guide first so positioning stays owned
    # by the canonical refs + frame packet; the prior frame holds background/
    # lighting/time-of-day continuity. (Prepending prior frames as the primary
    # input locked blocking shot-to-shot — that route stays retired, and the
    # orchestrator never touches the ladder.)
    assert "prior_frame_ladder_references(" in phase5_body
    assert "apply_frame_continuity_ladder(" in phase5_body
    assert "append=True" in phase5_body
    assert "same_scene_only=True" in phase5_body
    assert "lookback=1" in phase5_body
    assert "continuity anchor" in phase5_driver
    assert "prior_frame_ladder_references" not in runner
    assert "apply_frame_continuity_ladder" not in runner

    # The QC evaluator keeps its own bounded prior-frame continuity lookback.
    assert "frame_continuity_lookback" in phase5_driver
    assert "FRAME_CONTINUITY_LOOKBACK" in phase5_driver
    assert "_frame_qc_continuity(" in phase5_driver
