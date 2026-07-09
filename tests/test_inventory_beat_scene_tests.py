"""G-C4: inventory script is runnable and classifies known v1-shaped tests."""

from __future__ import annotations

from pathlib import Path

from scripts.inventory_beat_scene_tests import scan_tests, render_markdown


def test_inventory_scan_finds_high_severity_modules():
    hits = scan_tests()
    by_name = {h.path.name: h for h in hits}
    # Modules we deliberately mark ontology_v1 for v1 BeatNode constructions
    for name in (
        "test_graph_audit_fixes.py",
        "test_phase_comparison_report.py",
        "test_schema_roundtrip.py",
        "test_validators_unit.py",
    ):
        assert name in by_name, f"inventory missed {name}"
        assert by_name[name].max_severity in {"high", "medium"}


def test_inventory_demotes_dual_read_aware_suites():
    hits = scan_tests()
    by_name = {h.path.name: h for h in hits}
    for name in (
        "test_graph_ontology_v1_v2.py",
        "test_graph_fixtures_dual_read.py",
        "test_stage1_beat_only.py",
    ):
        if name in by_name:
            assert by_name[name].max_severity == "low", name


def test_inventory_markdown_render_includes_sections():
    md = render_markdown(scan_tests())
    assert "# Beat ≈ scene test inventory (G-C4)" in md
    assert "## High severity" in md
    assert "ontology_v1" in md


def test_inventory_report_file_exists():
    report = Path("docs/inspections/beat_scene_test_inventory.md")
    assert report.is_file(), "regenerate with scripts/inventory_beat_scene_tests.py --write"
    text = report.read_text(encoding="utf-8")
    assert "G-C4" in text
