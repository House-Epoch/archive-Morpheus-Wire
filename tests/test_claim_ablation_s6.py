"""S6 ablation scaffold — metrics table + rollback flag (no default flip)."""

from __future__ import annotations

from pathlib import Path

from pipeline.graph.claim_ablation import (
    metrics_from_graph,
    placeholder_manifest_row,
    render_ablation_markdown,
    run_canned_claim_ablation,
    write_ablation_report,
)
from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.phases.stage1_flags import stage1_claim_mode_enabled, stage1_mode
import json

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"


def test_default_mode_still_manifest(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STAGE1_MODE", raising=False)
    assert stage1_mode() == "manifest"
    assert stage1_claim_mode_enabled() is False


def test_rollback_flag_to_manifest(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "claim")
    assert stage1_claim_mode_enabled() is True
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "manifest")
    assert stage1_mode() == "manifest"
    assert stage1_claim_mode_enabled() is False


def test_metrics_from_claim_graph() -> None:
    bible = json.loads((FIXTURES / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((FIXTURES / "canned_story.json").read_text(encoding="utf-8"))
    g = build_graph_from_claims(bible, story, project_id="m")
    row = metrics_from_graph(g, mode="claim")
    assert row.beats == 2
    assert row.frames >= 4
    assert row.spine_complete is True
    assert row.pct_empty_entry == 0.0
    assert row.pct_empty_exit == 0.0


def test_canned_ablation_table() -> None:
    result = run_canned_claim_ablation(with_enrichment=True)
    assert len(result["rows"]) == 2
    assert result["rows"][0]["mode"] == "manifest"
    assert result["rows"][1]["mode"] == "claim"
    assert result["rows"][1]["beats"] >= 2
    assert result["rows"][1]["spine_complete"] is True
    md = result["markdown"]
    assert "mode=manifest" in md or "| manifest |" in md
    assert "| claim |" in md
    assert "MORPHEUSWIRE_STAGE1_MODE=manifest" in md
    assert "S6" in md


def test_write_ablation_report(tmp_path: Path) -> None:
    result = run_canned_claim_ablation(with_enrichment=False)
    out = write_ablation_report(tmp_path / "ablation.md", result["markdown"])
    assert out.is_file()
    text = out.read_text(encoding="utf-8")
    assert "Stage 1 ablation" in text


def test_placeholder_manifest_row() -> None:
    row = placeholder_manifest_row(project_id="p1")
    assert row.mode == "manifest"
    assert row.beats == 0
    assert "Fill from live" in row.notes
