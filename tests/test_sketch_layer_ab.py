"""Tier A/B sketch layer: additive node roles + projector + claim wire."""

from __future__ import annotations

from pipeline.graph.claim_pipeline import build_from_source_and_claims
from pipeline.graph.schema import (
    BeatNode,
    CastNode,
    FrameNode,
    NarrativeGraph,
    ProjectNode,
    SceneNode,
)
from pipeline.graph.sketch_project import (
    apply_sketch_layer,
    culled_from_census_noise,
    infer_verb_triple,
    structural_composition_seed,
)
from pipeline.graph.sketch_types import (
    BeatAttachment,
    CulledItem,
    EntityPresenceRecord,
    SketchMeta,
    TemporalStateSlot,
)


SCREENPLAY = """\
INT. CAFE - DAY

MEI sits by the window. Rain streaks the glass.

MEI
(soft)
I thought you left.

JON enters, wet coat.

JON
I came back.

EXT. STREET - NIGHT

They walk. Silence between them.
"""


BIBLE = {
    "arbitration": [],
    "entities": [
        {
            "id": "cast_mei",
            "kind": "cast",
            "display_name": "Mei",
            "role": "protagonist",
            "narrative_function": "returns to unfinished conversation",
            "fields_to_enrich": ["appearance"],
        },
        {
            "id": "cast_jon",
            "kind": "cast",
            "display_name": "Jon",
            "role": "supporting",
            "narrative_function": "comes back",
            "fields_to_enrich": ["appearance"],
        },
        {
            "id": "loc_cafe",
            "kind": "location",
            "display_name": "Cafe",
            "narrative_function": "intimate interior",
            "fields_to_enrich": ["description"],
        },
    ],
    "world_rules": {"era": "present", "culture": "urban"},
    "meta": {},
}

STORY = {
    "story_spine": {
        "logline": "Mei and Jon reopen a wound in a rainy cafe.",
        "arc": ["reunion", "admission", "walk into night"],
        "throughline": "Can return mean repair?",
    },
    "beats": [
        {
            "beat_id": "beat_001",
            "title": "Cafe wait",
            "time_of_day": "day",
            "cast_present": ["cast_mei", "cast_jon"],
            "primary_location": "loc_cafe",
            "props_present": [],
            "beat_intent": "Mei waits; Jon returns",
            "entry_state": "Mei alone",
            "exit_state": "Jon present",
            "arc_position": "setup",
            "what_happens": "Mei sits by the window. Jon enters and says he came back.",
            "dialogue_gist": [
                {"cast_id": "cast_mei", "tone": "soft", "gist": "I thought you left."},
                {"cast_id": "cast_jon", "tone": "quiet", "gist": "I came back."},
            ],
            "visual_requirements": {"environment_keywords": ["rain", "glass"], "pacing": "slow"},
            "frame_bullets": [
                {
                    "local_index": 1,
                    "kind_hint": "establish",
                    "line": "Mei by the window, rain on glass",
                    "cast_hint": ["cast_mei"],
                    "has_dialogue": False,
                },
                {
                    "local_index": 2,
                    "kind_hint": "dialogue",
                    "line": "Mei and Jon speak across the table",
                    "cast_hint": ["cast_mei", "cast_jon"],
                    "has_dialogue": True,
                },
            ],
        },
        {
            "beat_id": "beat_002",
            "title": "Street silence",
            "time_of_day": "night",
            "cast_present": ["cast_mei", "cast_jon"],
            "primary_location": "loc_cafe",
            "beat_intent": "They walk in silence",
            "entry_state": "Jon present",
            "exit_state": "unresolved",
            "arc_position": "turn",
            "what_happens": "They walk. Silence between them.",
            "frame_bullets": [
                {
                    "local_index": 1,
                    "kind_hint": "action",
                    "line": "They walk the wet street",
                    "cast_hint": ["cast_mei", "cast_jon"],
                }
            ],
        },
    ],
    "continuity_chain": {"prop_tracks": [], "cast_arc_lines": [], "knowledge_asymmetry": []},
    "narrative_threads": [],
    "invention_sensitivities": [],
    "meta": {},
}


def test_legacy_graph_still_loads_without_sketch_fields() -> None:
    g = NarrativeGraph(
        project=ProjectNode(project_id="p", title="t"),
        cast={"cast_a": CastNode(cast_id="cast_a", name="A", provenance={"source_prose_chunk": "x", "generated_by": "t"})},
        beats={
            "b1": BeatNode(
                beat_id="b1",
                provenance={"source_prose_chunk": "x", "generated_by": "t"},
            )
        },
        frames={
            "b1__f001": FrameNode(
                frame_id="b1__f001",
                scene_id="b1",
                sequence_index=0,
                provenance={"source_prose_chunk": "x", "generated_by": "t"},
            )
        },
        beat_order=["b1"],
        frame_order=["b1__f001"],
    )
    d = g.model_dump(mode="json")
    g2 = NarrativeGraph.model_validate(d)
    assert g2.culled_items == []
    assert g2.sketch_meta.source == ""
    assert g2.cast["cast_a"].sketch_status == "proposed"
    assert g2.beats["b1"].attachments == []
    assert g2.frames["b1__f001"].composition_seed is None


def test_beat_attachment_and_triple_round_trip() -> None:
    beat = BeatNode(
        beat_id="b1",
        item_text="Mei",
        verb_canonical="sits",
        object_text="by the window",
        shorthand_line="Mei sits by the window",
        is_attempted=False,
        beat_origin="import",
        extract_confidence=0.8,
        attachments=[
            BeatAttachment(
                attachment_id="b1__a0",
                attachment_type="dialogue",
                content="I thought you left.",
                speaker_id="cast_mei",
            )
        ],
        presence=[
            EntityPresenceRecord(
                entity_id="cast_mei",
                grain_id="b1",
                grain_kind="beat",
                role="focus",
                intensity=0.9,
            )
        ],
        provenance={"source_prose_chunk": "x", "generated_by": "t"},
    )
    raw = beat.model_dump(mode="json")
    b2 = BeatNode.model_validate(raw)
    assert b2.verb_canonical == "sits"
    assert b2.attachments[0].speaker_id == "cast_mei"
    assert b2.presence[0].intensity == 0.9


def test_infer_verb_triple_and_composition_seed() -> None:
    t = infer_verb_triple("Jon enters, wet coat.")
    assert t["verb_canonical"] == "enters"
    assert "Jon" in t["item_text"] or t["item_text"] == "Jon"
    seed = structural_composition_seed(cast_count=2, has_dialogue=True, kind_hint="dialogue")
    assert seed.shot == "two_shot"
    assert seed.origin == "structural"


def test_culled_items_and_temporal_slot_on_graph() -> None:
    g = NarrativeGraph(
        project=ProjectNode(project_id="p", title="t"),
        culled_items=[
            CulledItem(name="Rain", kind_guess="cast", confidence=0.4, reason="noise")
        ],
        temporal_slots=[
            TemporalStateSlot(
                entity_id="cast_mei",
                field="mood",
                value="wary",
                trigger_beat_id="beat_001",
            )
        ],
        sketch_meta=SketchMeta(source="test", generator="unit"),
    )
    d = g.model_dump(mode="json")
    g2 = NarrativeGraph.model_validate(d)
    assert g2.culled_items[0].name == "Rain"
    assert g2.temporal_slots[0].field == "mood"
    assert g2.sketch_meta.source == "test"


def test_claim_pipeline_applies_sketch_layer() -> None:
    pkg = build_from_source_and_claims(
        SCREENPLAY,
        BIBLE,
        STORY,
        project_id="sketch_test",
        title="Sketch Test",
        run_enrichment=False,
    )
    graph = pkg["graph"]
    assert pkg.get("sketch") is not None
    assert graph.sketch_meta.generator == "pipeline.graph.sketch_project"
    # Entity sketch stamped
    assert graph.cast["cast_mei"].sketch_status in {"confirmed", "proposed", "provisional"}
    assert graph.cast["cast_mei"].significance
    # Beat attachments / triple
    b1 = graph.beats["beat_001"]
    assert b1.beat_origin in {"claim", "import"}
    assert b1.attachments, "expected beat attachments from sketch projector"
    types = {a.attachment_type for a in b1.attachments}
    assert "action" in types or "dialogue" in types
    # Presence index
    assert graph.entity_presence or graph.beat_entity_presence
    # Frames got composition seed / attachment refs
    frames = [graph.frames[fid] for fid in b1.frame_ids if fid in graph.frames]
    assert frames
    assert any(f.composition_seed is not None or f.attachment_ids for f in frames)
    # Co-occurrence edges among cast
    assert any(
        getattr(e.edge_type, "value", e.edge_type) == "co_occurrence" for e in graph.edges
    )
    # Acts proposed
    assert graph.acts
    assert graph.act_order
    # Round-trip full graph
    g2 = NarrativeGraph.model_validate(graph.model_dump(mode="json"))
    assert g2.beats["beat_001"].attachments


def test_apply_sketch_layer_idempotent_enough() -> None:
    pkg = build_from_source_and_claims(
        SCREENPLAY, BIBLE, STORY, project_id="idem", run_enrichment=False
    )
    g = pkg["graph"]
    n_att = sum(len(b.attachments) for b in g.beats.values())
    apply_sketch_layer(g, census=pkg["census"], extract=pkg["census"].get("extract"), source="again")
    n_att2 = sum(len(b.attachments) for b in g.beats.values())
    # Second pass should not explode attachment counts (skips when non-empty)
    assert n_att2 == n_att


def test_culled_from_census_noise_helper() -> None:
    cands = [
        {"id": "cast_mei", "display_name": "Mei", "kind_guess": "cast", "confidence": 0.9},
        {"id": "cast_rain", "display_name": "Rain", "kind_guess": "cast", "confidence": 0.4},
    ]
    culled = culled_from_census_noise(cands, {"cast_mei"})
    assert len(culled) == 1
    assert culled[0].name == "Rain"


def test_scene_node_sketch_fields() -> None:
    s = SceneNode(
        scene_id="scene_01",
        boundary_reason="slug",
        int_ext="INT",
        breadcrumb="/story/scene_01",
        presence=[EntityPresenceRecord(entity_id="cast_mei", grain_id="scene_01", grain_kind="scene")],
        provenance={"source_prose_chunk": "x", "generated_by": "t"},
    )
    s2 = SceneNode.model_validate(s.model_dump(mode="json"))
    assert s2.boundary_reason == "slug"
    assert s2.presence[0].entity_id == "cast_mei"
