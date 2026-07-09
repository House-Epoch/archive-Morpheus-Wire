"""S2/S3 — claim schemas, merge rules, claim_builder, projection, truth-pass."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.graph.claim_merge import merge_claims
from pipeline.graph.claim_schemas import (
    BIBLE_MANDATE_FIELDS,
    STORY_MANDATE_FIELDS,
    parse_bible_claim,
    parse_story_claim,
)
from pipeline.graph.story_projection import project_story
from pipeline.phases.stage1_flags import stage1_claim_mode_enabled, stage1_mode

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"
PROMPTS = Path(__file__).resolve().parents[1] / "agent_prompts" / "stage1"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_stage1_claim_mode_default_on_s6(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STAGE1_MODE", raising=False)
    assert stage1_mode() == "claim"
    assert stage1_claim_mode_enabled() is True
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "manifest")
    assert stage1_claim_mode_enabled() is False


def test_canned_claims_validate() -> None:
    bible = parse_bible_claim(_load("canned_bible.json"))
    story = parse_story_claim(_load("canned_story.json"))
    assert len(bible.entities) >= 4
    assert story.story_spine.logline
    assert len(story.beats) == 2
    assert story.beats[0].entry_state
    assert story.beats[0].frame_bullets


def test_unresolvable_story_ref_becomes_provisional() -> None:
    bible = _load("canned_bible.json")
    story = _load("canned_story.json")
    # Inject unknown cast into story
    story["beats"][0]["cast_present"].append("cast_unknown_clerk")
    merged = merge_claims(bible, story)
    assert "cast_unknown_clerk" in merged["provisional_ids"]
    assert "cast_unknown_clerk" in merged["bible"].entity_ids()
    ent = merged["bible"].entities_by_id()["cast_unknown_clerk"]
    assert ent.provisional is True


def test_claim_builder_graph_from_canned() -> None:
    bible = _load("canned_bible.json")
    story = _load("canned_story.json")
    graph = build_graph_from_claims(
        bible,
        story,
        project_id="harbor_claim",
        title="Harbor books",
    )
    assert graph.cast.get("cast_lin")
    assert graph.cast.get("cast_brant")
    assert graph.locations.get("loc_harbor_customs_desk")
    assert graph.props.get("prop_ledger")
    assert "beat_001" in graph.beats
    assert "beat_002" in graph.beats
    assert graph.story_spine.logline
    assert graph.beats["beat_001"].entry_state
    assert graph.beats["beat_001"].exit_state
    # Frame shells from bullets
    assert len(graph.frames) >= 4
    assert graph.frame_order
    for fid in graph.frame_order:
        fr = graph.frames[fid]
        assert fr.parent_beat_id in graph.beats
    # Presence matches cast_present
    presence_pairs = {
        (p["beat_id"], p["entity_id"]) for p in graph.beat_entity_presence
    }
    assert ("beat_001", "cast_lin") in presence_pairs
    assert ("beat_002", "cast_brant") in presence_pairs
    assert graph.narrative_threads
    assert graph.seeded_domains.get("story_spine") is True
    # No parser heal — claim_meta marks generator
    assert graph.claim_meta.get("generator") == "pipeline.graph.claim_builder"


def test_gapped_threads_projection_findings() -> None:
    bible = _load("canned_bible.json")
    story = _load("gapped_story_threads.json")
    graph = build_graph_from_claims(bible, story, project_id="gap")
    kinds = {f.get("kind") for f in graph.story_projection_findings}
    assert "thread_gap" in kinds, graph.story_projection_findings
    # Also direct projection API
    rows = [
        {"id": b, "entry_state": "", "exit_state": ""}
        for b in ("beat_a", "beat_b", "beat_c", "beat_d")
    ]
    findings = project_story(
        beats=rows,
        threads=story["narrative_threads"],
    )
    assert any(f["kind"] == "thread_gap" for f in findings)


def test_prompt_schema_truthpass() -> None:
    bible_md = (PROMPTS / "bible_claim.md").read_text(encoding="utf-8")
    story_md = (PROMPTS / "story_claim.md").read_text(encoding="utf-8")
    for field in BIBLE_MANDATE_FIELDS:
        token = field.split("[].")[-1].split(".")[-1]
        assert token in bible_md, f"bible prompt missing {field}"
    for field in STORY_MANDATE_FIELDS:
        token = field.split("[].")[-1].split(".")[-1]
        assert token in story_md, f"story prompt missing {field}"
    # Hard bans present
    assert "FRAME_CONTRACT" in story_md or "frame_contract" in story_md.lower()
    assert "camera" in story_md.lower()
    assert "No prose" in bible_md or "appearance essays" in bible_md.lower()


def test_provisional_then_builder() -> None:
    bible = _load("canned_bible.json")
    story = _load("canned_story.json")
    story["beats"][1]["props_present"] = ["prop_foghorn"]
    graph = build_graph_from_claims(bible, story, project_id="prov")
    assert "prop_foghorn" in graph.provisional_entity_ids
    assert "prop_foghorn" in graph.props
