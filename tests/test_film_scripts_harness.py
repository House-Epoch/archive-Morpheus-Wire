"""Tests for the Film Script Testing and Benchmarking Harness."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from pipeline.testing.film_script_harness import (
    ContractRule,
    HarnessBenchmarkReport,
    ScriptDialogueLine,
    ScriptDocument,
    ScriptScene,
    ScriptTestingHarness,
)


DOWNLOADS_SCRIPTS_DIR = Path(r"c:\Users\Nikoles\Downloads\film scripts")


def test_script_document_parsing_real_files() -> None:
    if not DOWNLOADS_SCRIPTS_DIR.is_dir():
        pytest.skip(f"Film scripts directory not found: {DOWNLOADS_SCRIPTS_DIR}")

    files = list(DOWNLOADS_SCRIPTS_DIR.glob("*.*"))
    assert len(files) >= 3, f"Expected at least 3 script files, found: {files}"

    for script_file in files:
        if script_file.suffix.lower() not in {".docx", ".txt", ".md", ".pdf"}:
            continue
        doc = ScriptDocument.from_file(script_file)
        assert doc.name == script_file.name
        assert doc.character_count > 1000
        assert doc.word_count > 500
        assert doc.line_count > 100

        # Each document must have detected scenes and dialogue
        assert len(doc.scenes) >= 1
        assert len(doc.dialogue) >= 1
        assert len(doc.cast_names) >= 1


def test_harness_extracts_and_evaluates_contracts_green() -> None:
    if not DOWNLOADS_SCRIPTS_DIR.is_dir():
        pytest.skip("Film scripts directory not found")

    harness = ScriptTestingHarness()
    files = [f for f in DOWNLOADS_SCRIPTS_DIR.iterdir() if f.suffix.lower() in {".docx", ".txt"}]
    assert len(files) >= 1

    # Test against the first script file
    script_path = files[0]
    report = harness.run_benchmark(script_path, cli_name="auto", live=False)

    assert report.script_name == script_path.name
    assert report.overall_status == "PASSED"
    assert report.health_score >= 80.0
    assert not report.breaks, f"Unexpected breaks: {report.breaks}"
    assert report.elapsed_seconds > 0.0, "Operational runtime must be accurately measured (> 0.0s)"

    # Verify all 9 core contracts are evaluated
    expected_categories = {
        "dialogue",
        "chrono",
        "dlgx",
        "cast",
        "states_variance",
        "locations",
        "props",
        "scenes_beats",
        "skills_synthesis",
    }
    assert set(report.rules.keys()) == expected_categories

    for cat in expected_categories:
        rule = report.rules[cat]
        assert rule.status in {"PASSED", "WARNING"}
        assert rule.score >= 0.7

    # Verify node extraction metrics
    nc = report.node_counts
    assert nc["cast"] >= 1
    assert nc["ages"] >= 1
    assert nc["states"] >= 1
    assert nc["locations"] >= 1
    assert nc["props"] >= 1
    assert nc["lanes"] >= 1
    assert nc["chrono"] >= 1
    assert nc["dialogue"] >= 1
    assert nc["dlgx"] >= 1
    assert nc["scenes"] >= 1
    assert nc["composite_blocks"] >= 1


def test_dialogue_excerpting_and_chrono_edges() -> None:
    """Validate Dialogue is excerpted evidence and Chrono sequences happenings with edges."""
    if not DOWNLOADS_SCRIPTS_DIR.is_dir():
        pytest.skip("Film scripts directory not found")

    harness = ScriptTestingHarness()
    script_file = DOWNLOADS_SCRIPTS_DIR / "POWER_RANGERS_RISE_OF_SOLSTICE_FORMATTED.txt"
    if not script_file.is_file():
        pytest.skip(f"Power Rangers script not found: {script_file}")

    doc = ScriptDocument.from_file(script_file)
    data, elapsed, prov, mod = harness.extract_nodes_from_script(doc, live=False)

    # 1. Dialogue Contract: excerpting using evidence
    dialogue_nodes = data["dialogue"]
    assert len(dialogue_nodes) > 500, f"Expected 500+ dialogue lines, got {len(dialogue_nodes)}"
    for d in dialogue_nodes[:50]:
        assert d["is_excerpted_evidence"] is True
        assert d["speaker_name"]
        assert d["speaker_id"].startswith("cast_")
        assert d["text"]

    # 2. Chrono Contract: lanes and happenings
    chrono_nodes = data["chrono"]
    assert len(chrono_nodes) >= 10
    for ch in chrono_nodes:
        assert ch["lane"] == "lane_1"
        assert ch["grain"] == "one selectable happening per bullet"
        assert ch["participants"]
        # Edges must include participates_in
        edge_types = {e["type"] for e in ch["edges"]}
        assert "participates_in" in edge_types


def test_dlgx_economy_and_brevity() -> None:
    """Validate Dlgx economy: smaller when dialogue is rich, larger when sparse; <= 15 words."""
    if not DOWNLOADS_SCRIPTS_DIR.is_dir():
        pytest.skip("Film scripts directory not found")

    harness = ScriptTestingHarness()

    # Case A: Dialogue-rich script (Power Rangers has 747 dialogue lines)
    pr_file = DOWNLOADS_SCRIPTS_DIR / "POWER_RANGERS_RISE_OF_SOLSTICE_FORMATTED.txt"
    if pr_file.is_file():
        doc_pr = ScriptDocument.from_file(pr_file)
        data_pr, _, _, _ = harness.extract_nodes_from_script(doc_pr, live=False)
        dlgx_pr = data_pr["dlgx"]
        # Economy mandate: Dlgx must be small and restrained on rich evidence
        assert len(dlgx_pr) <= 3, f"DLGX should be <= 3 for dialogue-rich script, got {len(dlgx_pr)}"
        for dx in dlgx_pr:
            words = dx["text"].split()
            assert len(words) <= 15, f"DLGX line exceeds 15 words: '{dx['text']}'"
            assert dx["is_authored_generation"] is True
            assert dx["chr_id"]
            assert any(e["type"] == "belongs_to" for e in dx["edges"])

    # Case B: Action script with sparse dialogue evidence (only 2 dialogue lines across 9 scenes)
    sparse_doc = ScriptDocument(
        path=Path("sparse_script.txt"),
        name="sparse_script.txt",
        format=".txt",
        raw_text="INT. ABANDONED LAB - NIGHT\nThe hero moves through the shadows silently.\nINT. ROOFTOP - NIGHT\nWind howls.",
        character_count=500,
        word_count=80,
        line_count=20,
        cast_names=["HERO", "RIVAL"],
        location_names=["ABANDONED_LAB", "ROOFTOP"],
        prop_candidates=["LANTERN", "KEY"],
        scenes=[
            ScriptScene(index=i, heading=f"SCENE {i}", setting_type="INT", location_name="LAB", time_of_day="NIGHT", body_text="Stealth action")
            for i in range(1, 10)
        ],
        dialogue=[
            ScriptDialogueLine(index=1, scene_index=1, speaker="HERO", text="Wait."),
            ScriptDialogueLine(index=2, scene_index=5, speaker="RIVAL", text="Too late."),
        ],
    )
    data_sparse, _, _, _ = harness.extract_nodes_from_script(sparse_doc, live=False)
    dlgx_sparse = data_sparse["dlgx"]
    # Economy mandate: When dialogue evidence is sparse (2 lines), DLGX scales up to 6 bridging lines
    assert len(dlgx_sparse) == 6, f"Expected 6 authored DLGX lines for sparse dialogue, got {len(dlgx_sparse)}"
    assert len(dlgx_sparse) > len(dlgx_pr)
    for dx in dlgx_sparse:
        words = dx["text"].split()
        assert len(words) <= 15, f"DLGX line exceeds 15 words: '{dx['text']}'"
        assert dx["is_authored_generation"] is True


def test_harness_highlights_breaks_correctly() -> None:
    """Ensure the harness flags any broken or missing contract properties in red."""
    doc = ScriptDocument(
        path=Path("dummy_script.txt"),
        name="dummy_script.txt",
        format=".txt",
        raw_text="Test dialogue and action.",
        character_count=200,
        word_count=40,
        line_count=10,
        cast_names=["HERO"],
        location_names=["SECRET_BASE"],
        prop_candidates=["KEY"],
        dialogue=[
            ScriptDialogueLine(index=1, scene_index=1, speaker="HERO", text="Let's go!")
        ],
    )

    harness = ScriptTestingHarness()

    # Broken extraction: missing color in cast, missing age_id, missing orbital slices in location
    broken_data = {
        "cast": [{"cid": "cast_hero", "name": "Hero", "color": {}}],  # Missing eyes/hair and age
        "ages": [],  # Missing ages!
        "states": [],  # Missing states!
        "locations": [{"cid": "loc_base", "name": "Base", "radial_slices": {}}],  # Missing lighting & slices!
        "props": [{"cid": "prop_key", "name": "Key", "modes": []}],  # Missing modes!
        "lanes": [],  # Missing lanes!
        "chrono": [],  # Missing chrono!
        "dialogue": [],  # Dropped dialogue!
        "dlgx": [{"cid": "dlgx_1", "text": "This line is intentionally made way too long to exceed the strict fifteen word brevity limit of Story Atom.", "word_count": 21}],  # Violates brevity!
        "scenes": [],  # Missing scenes!
        "composite_blocks": [],  # Missing composite!
    }

    report = harness.evaluate_contracts(doc, broken_data, elapsed=0.015, provider="test", model="broken_sim")

    assert report.overall_status == "FAILED"
    assert report.health_score < 50.0
    assert len(report.breaks) >= 4

    # Verify specific break diagnosis is caught
    breaks_text = " ".join(report.breaks)
    assert "No age_ variance nodes minted" in breaks_text
    assert "No state_ wardrobe or condition variants minted" in breaks_text
    assert "missing physical color profile" in breaks_text
    assert "No scenes partitioned" in breaks_text
    assert "exceeds 15-word maximum limit" in breaks_text


def test_harness_evaluates_all_three_scripts() -> None:
    if not DOWNLOADS_SCRIPTS_DIR.is_dir():
        pytest.skip("Film scripts directory not found")

    harness = ScriptTestingHarness()
    reports = harness.run_directory(DOWNLOADS_SCRIPTS_DIR, cli_name="auto", live=False)
    assert len(reports) >= 3

    for r in reports:
        assert r.overall_status == "PASSED"
        assert r.health_score >= 80.0
        assert r.elapsed_seconds > 0.0
        # Check generated composite prompt timestamp format [MM:SS-MM:SS]
        sample_prompt = r.generated_artifacts.get("sample_composite_prompt", "")
        assert "[00:00-" in sample_prompt
