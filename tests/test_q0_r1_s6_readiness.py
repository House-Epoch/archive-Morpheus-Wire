"""Q0 baseline, R1 frame_state writer, S6/D7 flip readiness."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.graph.frame_state import (
    assert_no_dual_frame_mismatch,
    dual_frame_mismatches,
    rebind_all_frame_prompt_views,
    upsert_frame_node,
    write_frame,
)
from pipeline.graph.q0_baseline import (
    BENCHMARK_DIR,
    run_claim_structural_baseline,
    write_q0_docs,
)
from pipeline.graph.schema import FrameNode, FramePromptNode, NarrativeGraph, ProjectNode
from pipeline.phases.default_flip import (
    d7_mapcog_default_readiness,
    flip_status_report,
    s6_claim_default_readiness,
)
from pipeline.phases.stage1_flags import stage1_mode
from pipeline.spatial.backend import spatial_backend


def test_q0_benchmark_fixture_exists() -> None:
    assert (BENCHMARK_DIR / "source.md").is_file()
    assert (BENCHMARK_DIR / "onboarding.json").is_file()
    assert (BENCHMARK_DIR / "source.md").stat().st_size > 1000


def test_q0_structural_baseline_metrics() -> None:
    result = run_claim_structural_baseline(with_enrichment=True)
    row = result["row"]
    assert row.mode == "claim"
    assert row.beats >= 1
    assert row.frames >= 1
    assert row.spine_complete is True
    # empty rates are finite
    assert 0.0 <= row.pct_empty_entry <= 100.0


def test_q0_write_docs(tmp_path: Path) -> None:
    metrics = tmp_path / "q0.md"
    ablation = tmp_path / "s6.md"
    out = write_q0_docs(metrics_path=metrics, ablation_path=ablation)
    assert metrics.is_file()
    text = metrics.read_text(encoding="utf-8")
    assert "Q0 Stage 1 baseline" in text or "baseline metrics" in text
    assert "claim" in text
    assert "mode=manifest" in text or "manifest" in text
    assert out["claim"]["beats"] >= 1


def test_r1_single_writer_and_no_mismatch() -> None:
    graph = NarrativeGraph(
        project=ProjectNode(project_id="r1", title="r1"),
    )
    upsert_frame_node(
        graph,
        FrameNode(
            frame_id="fr_1",
            scene_id="sc",
            parent_beat_id="beat_1",
            sequence_index=0,
            camera_facing="south",
            shot_description="desk",
        ),
        writer="test",
    )
    # Create a diverging prompt embed
    graph.frame_prompt_nodes["fr_1"] = FramePromptNode(
        frame_id="fr_1",
        prompt_text="stale",
        frame=FrameNode(
            frame_id="fr_1",
            scene_id="sc",
            parent_beat_id="beat_1",
            sequence_index=0,
            camera_facing="north",  # diverge
            shot_description="desk",
        ),
    )
    bad = dual_frame_mismatches(graph)
    assert any(m.get("field") == "camera_facing" for m in bad)

    rebind_all_frame_prompt_views(graph)
    assert_no_dual_frame_mismatch(graph)
    # write_frame updates registry and rebinds
    write_frame(graph, "fr_1", {"camera_facing": "east"}, writer="test")
    assert graph.frames["fr_1"].camera_facing == "east"
    assert graph.frame_prompt_nodes["fr_1"].frame is graph.frames["fr_1"]
    assert_no_dual_frame_mismatch(graph)


def test_r1_claim_builder_uses_registry_writer() -> None:
    result = run_claim_structural_baseline(with_enrichment=False)
    graph = result["graph"]
    assert graph.frames
    assert_no_dual_frame_mismatch(graph)


def test_s6_d7_code_defaults_claim_and_mapcog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STAGE1_MODE", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_SPATIAL_BACKEND", raising=False)
    monkeypatch.delenv("SPATIAL_BACKEND", raising=False)
    assert stage1_mode() == "claim"
    assert spatial_backend() == "mapcog"
    report = flip_status_report()
    assert report["codeDefaults"]["stage1Mode"] == "claim"
    assert report["codeDefaults"]["spatialBackend"] == "mapcog"


def test_s6_d7_rollback_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "manifest")
    monkeypatch.setenv("MORPHEUSWIRE_SPATIAL_BACKEND", "leaf")
    assert stage1_mode() == "manifest"
    assert spatial_backend() == "leaf"


def test_s6_ready_only_with_all_gates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_S6_ALLOW_CLAIM_DEFAULT", "1")
    ready = s6_claim_default_readiness(
        live_manifest_cost_filled=True,
        live_claim_cost_filled=True,
        two_benchmarks_green=True,
        g_c3_checklist=True,
    )
    assert ready.ready is True
    # Default mode string is claim after S6
    monkeypatch.delenv("MORPHEUSWIRE_STAGE1_MODE", raising=False)
    assert stage1_mode() == "claim"
