"""DET_ACTIVE_SCHEMA packet + correction apply path."""

from __future__ import annotations

from pipeline.graph.census import run_census
from pipeline.graph.claim_pipeline import build_from_source_and_claims
from pipeline.graph.schema import NarrativeGraph
from pipeline.graph.sketch_correct import apply_correction_ops
from pipeline.graph.sketch_packet import (
    build_det_active_schema,
    render_det_active_schema_for_prompt,
)
from pipeline.phases.phase_1_claim import _build_claim_user_prompt


SCREENPLAY = """\
INT. CAFE - DAY

MEI sits by the window.

MEI
I thought you left.

JON
I came back.
"""

BIBLE = {
    "entities": [
        {"id": "cast_mei", "kind": "cast", "display_name": "Mei", "narrative_function": "lead"},
        {"id": "cast_jon", "kind": "cast", "display_name": "Jon", "narrative_function": "return"},
        {"id": "loc_cafe", "kind": "location", "display_name": "Cafe"},
    ],
    "world_rules": {"era": "present"},
    "arbitration": [],
    "meta": {},
}

STORY = {
    "story_spine": {"logline": "A return.", "arc": ["wait", "return"], "throughline": "repair?"},
    "beats": [
        {
            "beat_id": "beat_001",
            "title": "Cafe",
            "cast_present": ["cast_mei", "cast_jon"],
            "primary_location": "loc_cafe",
            "beat_intent": "reunion",
            "entry_state": "alone",
            "exit_state": "together",
            "what_happens": "Mei waits; Jon returns.",
            "frame_bullets": [
                {"local_index": 1, "kind_hint": "dialogue", "line": "They speak", "cast_hint": ["cast_mei", "cast_jon"], "has_dialogue": True}
            ],
        }
    ],
    "continuity_chain": {},
    "narrative_threads": [],
    "invention_sensitivities": [],
    "meta": {},
}


def test_build_det_active_schema_from_census() -> None:
    census = run_census(SCREENPLAY)
    packet = build_det_active_schema(census=census)
    assert packet["kind"] == "det_active_schema"
    assert packet["candidates"]
    assert packet["scenes"] or packet["beats"]
    text = render_det_active_schema_for_prompt(packet, max_chars=4000)
    assert "det_active_schema" in text or "candidates" in text


def test_claim_user_prompt_includes_det_active_schema() -> None:
    census = run_census(SCREENPLAY)
    prompt = _build_claim_user_prompt(
        role="Story",
        source_text=SCREENPLAY,
        census=census,
        onboarding={"creativeFreedom": "balanced", "frameBudget": "auto"},
    )
    assert "DET_ACTIVE_SCHEMA" in prompt
    assert "SOURCE:" in prompt


def test_apply_patch_and_confirm() -> None:
    pkg = build_from_source_and_claims(
        SCREENPLAY, BIBLE, STORY, project_id="corr", run_enrichment=False
    )
    g = pkg["graph"]
    report = apply_correction_ops(
        g,
        [
            {
                "op": "patch",
                "target_kind": "beat",
                "target_id": "beat_001",
                "fields": {"entry_state": "Mei alone at window", "exit_state": "Jon seated"},
            },
            {"op": "confirm", "target_kind": "cast", "target_id": "cast_mei"},
            {
                "op": "patch",
                "target_kind": "frame",
                "target_id": g.beats["beat_001"].frame_ids[0],
                "fields": {"narrative_beat": "Close on Mei as Jon sits"},
            },
        ],
        actor="test",
    )
    assert report["applied"]
    assert g.beats["beat_001"].entry_state == "Mei alone at window"
    assert g.cast["cast_mei"].sketch_status == "confirmed"
    fid = g.beats["beat_001"].frame_ids[0]
    assert "Mei" in g.frames[fid].narrative_beat
    assert len(g.correction_ledger) >= 2
    # Round-trip
    g2 = NarrativeGraph.model_validate(g.model_dump(mode="json"))
    assert g2.correction_ledger


def test_merge_and_drop_and_restore() -> None:
    pkg = build_from_source_and_claims(
        SCREENPLAY, BIBLE, STORY, project_id="merge", run_enrichment=False
    )
    g = pkg["graph"]
    # Force a spurious cast to merge
    from pipeline.graph.schema import CastNode
    from pipeline.graph.schema_support import Provenance

    g.cast["cast_mei_alias"] = CastNode(
        cast_id="cast_mei_alias",
        name="MEI",
        display_name="MEI",
        provenance=Provenance(source_prose_chunk="x", generated_by="t"),
    )
    r = apply_correction_ops(
        g,
        [
            {"op": "merge", "target_kind": "cast", "target_id": "cast_mei_alias", "into_id": "cast_mei"},
            {"op": "drop", "target_kind": "cast", "target_id": "cast_mei_alias", "note": "merged"},
        ],
        actor="test",
    )
    assert any(a.get("op") == "merge" for a in r["applied"])
    # Drop hard-removes from registry; merge stamps aliases/merged_from on keeper
    assert "cast_mei_alias" not in g.cast or "cast_mei_alias" in (g.cast["cast_mei"].merged_from or [])

    # Cull then restore
    g.culled_items = []
    from pipeline.graph.sketch_types import CulledItem

    g.culled_items = [CulledItem(name="Rain", kind_guess="cast", reason="noise", original_candidate_id="cast_rain")]
    r2 = apply_correction_ops(
        g,
        [{"op": "restore", "from_culled": "Rain", "target_kind": "cast"}],
        actor="test",
    )
    assert any(a.get("op") == "restore" for a in r2["applied"])
    restored = [c for c in g.cast.values() if getattr(c, "sketch_status", "") == "culled_restored"]
    assert restored


def test_dry_run_does_not_mutate() -> None:
    pkg = build_from_source_and_claims(
        SCREENPLAY, BIBLE, STORY, project_id="dry", run_enrichment=False
    )
    g = pkg["graph"]
    before = g.beats["beat_001"].entry_state
    apply_correction_ops(
        g,
        [{"op": "patch", "target_kind": "beat", "target_id": "beat_001", "fields": {"entry_state": "CHANGED"}}],
        dry_run=True,
    )
    assert g.beats["beat_001"].entry_state == before
    assert g.correction_ledger == [] or all(
        getattr(op, "fields", {}).get("entry_state") != "CHANGED"
        for op in g.correction_ledger
    )


def test_disallows_unknown_fields() -> None:
    pkg = build_from_source_and_claims(
        SCREENPLAY, BIBLE, STORY, project_id="allow", run_enrichment=False
    )
    g = pkg["graph"]
    r = apply_correction_ops(
        g,
        [{"op": "patch", "target_kind": "beat", "target_id": "beat_001", "fields": {"not_a_real_field": "x"}}],
        actor="test",
    )
    assert r["skipped"] or not r["applied"]
