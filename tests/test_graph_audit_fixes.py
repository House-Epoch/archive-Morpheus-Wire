"""Regression tests for the 2026-06-10 pipeline audit graph findings (G1-G17).

Each test names the finding it guards. See docs/PIPELINE_AUDIT_2026-06-10.md.

G-C4: builds v1 beat-as-scene graphs (BeatNode.frame_ids / primary_location).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

# BeatNode is scene-shaped (frame_ids, primary_location) — dual-read period.
pytestmark = pytest.mark.ontology_v1

from pipeline.graph.schema import (
    BeatNode,
    CastFrameRole,
    CastIdentity,
    CastNode,
    FrameCastVisible,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
)
from pipeline.graph.store import GraphStore


def _prov(text: str = "audit-fix test") -> Provenance:
    return Provenance(source_prose_chunk=text, generated_by="test")


def _two_cast_graph() -> NarrativeGraph:
    """Minimal graph: two cast, one beat, one frame with one REFERENCED cast."""
    graph = NarrativeGraph(
        project=ProjectNode(project_id="audit-fixes", title="Audit Fixes"),
        cast={
            "cast_sarah": CastNode(
                cast_id="cast_sarah", name="Sarah",
                identity=CastIdentity(), provenance=_prov(),
            ),
            "cast_marshall": CastNode(
                cast_id="cast_marshall", name="Marshall",
                identity=CastIdentity(), provenance=_prov(),
            ),
        },
        locations={
            "loc_room": LocationNode(
                location_id="loc_room", name="Room",
                description="a small room", provenance=_prov(),
            )
        },
        beats={
            "beat_1": BeatNode(
                beat_id="beat_1",
                cast_present=["cast_sarah", "cast_marshall"],
                primary_location="loc_room",
                frame_ids=["f_001"],
                provenance=_prov(),
            )
        },
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                location_id="loc_room",
                shot_description="medium single on Sarah taking the call",
                action_summary="Sarah takes a phone call from Marshall.",
                cast_ids=["cast_sarah", "cast_marshall"],
                cast_visible=[
                    FrameCastVisible(
                        cast_id="cast_sarah",
                        frame_id="f_001",
                        frame_role=CastFrameRole.SUBJECT,
                        looking_at="prop_phone",
                        emotion="anxious",
                        emotion_intensity=0.7,
                        position="frame_center",
                    ),
                    FrameCastVisible(
                        cast_id="cast_marshall",
                        frame_id="f_001",
                        frame_role=CastFrameRole.REFERENCED,
                    ),
                ],
                provenance=_prov(),
            )
        },
        frame_order=["f_001"],
        beat_order=["beat_1"],
    )
    return graph


# ─── G1: presence/eyeline fields survive a save/load round trip ──────────────


def test_g1_frame_role_and_eyeline_survive_round_trip(tmp_path: Path) -> None:
    graph = _two_cast_graph()
    store = GraphStore(tmp_path)
    store.save(graph)

    reloaded = GraphStore(tmp_path).load()
    records = {cv.cast_id: cv for cv in reloaded.frames["f_001"].cast_visible}

    assert records["cast_sarah"].frame_role == CastFrameRole.SUBJECT
    assert records["cast_sarah"].looking_at == "prop_phone"
    assert records["cast_sarah"].emotion == "anxious"
    assert records["cast_sarah"].emotion_intensity == pytest.approx(0.7)
    # REFERENCED (off-screen) must not degrade to BACKGROUND on reload.
    assert records["cast_marshall"].frame_role == CastFrameRole.REFERENCED


def test_g1_round_trip_is_stable_across_two_saves(tmp_path: Path) -> None:
    store = GraphStore(tmp_path)
    store.save(_two_cast_graph())
    once = GraphStore(tmp_path).load()
    GraphStore(tmp_path).save(once)
    twice = GraphStore(tmp_path).load()
    roles = sorted(
        (cv.cast_id, str(cv.frame_role.value)) for cv in twice.frames["f_001"].cast_visible
    )
    assert roles == [("cast_marshall", "referenced"), ("cast_sarah", "subject")]


def test_g1_legacy_snapshot_single_cast_backfills_subject(tmp_path: Path) -> None:
    """Snapshots saved while frame_role was exclude=True lack the key entirely.

    For an unambiguous single-cast frame the load-time backfill restores
    SUBJECT (mirroring the parser inference) instead of authored-BACKGROUND.
    """
    graph = _two_cast_graph()
    frame = graph.frames["f_001"]
    frame.cast_visible = [frame.cast_visible[0]]
    frame.cast_ids = ["cast_sarah"]
    store = GraphStore(tmp_path)
    store.save(graph)

    raw = json.loads(store.graph_path.read_text(encoding="utf-8"))
    record = raw["frames"]["f_001"]["cast_visible"][0]
    # Simulate the legacy dump shape: presence fields erased.
    for legacy_missing in ("frame_role", "looking_at", "emotion", "emotion_intensity"):
        record.pop(legacy_missing, None)
    store.graph_path.write_text(json.dumps(raw), encoding="utf-8")

    reloaded = GraphStore(tmp_path).load()
    assert reloaded.frames["f_001"].cast_visible[0].frame_role == CastFrameRole.SUBJECT


def test_g1_legacy_snapshot_multi_cast_keeps_explicit_roles(tmp_path: Path) -> None:
    """The backfill must not touch records that explicitly authored a role."""
    store = GraphStore(tmp_path)
    store.save(_two_cast_graph())
    raw = json.loads(store.graph_path.read_text(encoding="utf-8"))
    roles = {
        rec["cast_id"]: rec["frame_role"]
        for rec in raw["frames"]["f_001"]["cast_visible"]
    }
    assert roles == {"cast_sarah": "subject", "cast_marshall": "referenced"}


# ─── G2: REFERENCED cast excluded from visible cast / subject count ──────────


def test_g2_referenced_cast_excluded_from_image_prompt(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_image_prompt

    graph = _two_cast_graph()
    prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)

    assert "Exactly 1 visible subject(s)." in prompt["prompt"]
    assert "cast_marshall" not in prompt["prompt"]
    assert "cast_sarah (Sarah)" in prompt["prompt"]


def test_g2_referenced_cast_excluded_from_video_prompt(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_video_prompt

    graph = _two_cast_graph()
    prompt = assemble_video_prompt(graph, "f_001", project_dir=tmp_path)
    assert "cast_marshall" not in prompt["prompt"]


def test_g2_unknown_cast_ids_dropped_from_visible_set() -> None:
    """The old `if cast_id in graph.cast or cast_id` tautology let typo'd ids
    through; they must be dropped now."""
    from pipeline.graph.prompt_assembler.core import _frame_visible_cast_ids

    graph = _two_cast_graph()
    frame = graph.frames["f_001"]
    frame.cast_ids = ["cast_sarah", "cast_typo_nobody"]

    assert _frame_visible_cast_ids(graph, frame) == ["cast_sarah"]


def test_g2_referenced_excluded_after_round_trip(tmp_path: Path) -> None:
    """G1 + G2 together: the presence contract survives persistence AND
    drives prompt assembly after a reload."""
    from pipeline.graph.prompt_assembler import assemble_image_prompt

    store = GraphStore(tmp_path)
    store.save(_two_cast_graph())
    reloaded = GraphStore(tmp_path).load()
    prompt = assemble_image_prompt(reloaded, "f_001", project_dir=tmp_path)
    assert "Exactly 1 visible subject(s)." in prompt["prompt"]
    assert "cast_marshall" not in prompt["prompt"]


# ─── G11: validator-side evidence matches the assembler filter ───────────────


def test_g11_validator_visible_ids_exclude_referenced() -> None:
    from pipeline.graph.validators.prompt_pair import _visible_cast_ids_from_frame

    graph = _two_cast_graph()
    assert _visible_cast_ids_from_frame(graph, graph.frames["f_001"]) == ["cast_sarah"]


def test_g11_focal_presence_uses_token_boundaries() -> None:
    from pipeline.graph.validators.prompt_pair import _token_present

    assert _token_present("cast_mei", "hold on cast_mei at the desk")
    assert not _token_present("cast_mei", "hold on cast_meilin at the desk")
    assert _token_present("cast_mei", "CAST_MEI exits")


# ─── G3: ranked cast-name resolution ─────────────────────────────────────────


def test_g3_exact_name_beats_prefix_collision() -> None:
    from pipeline.graph.parser.core import _resolve_cast_id, build_name_to_id_map

    cast = [
        CastNode(cast_id="cast_sarah", name="Sarah", provenance=_prov()),
        CastNode(cast_id="cast_sarahs_mother", name="Sarah's Mother", provenance=_prov()),
    ]
    name_map = build_name_to_id_map(cast, [], [])
    warnings: list[str] = []
    assert _resolve_cast_id("Sarah", name_map, warnings) == "cast_sarah"
    assert warnings == []


def test_g3_prefix_prefers_most_specific_candidate_regardless_of_order() -> None:
    from pipeline.graph.parser.core import _resolve_cast_id, build_name_to_id_map

    for ordering in (("Samuel", "Samantha-Rae"), ("Samantha-Rae", "Samuel")):
        cast = [
            CastNode(cast_id=f"cast_{_slug(n)}", name=n, provenance=_prov())
            for n in ordering
        ]
        name_map = build_name_to_id_map(cast, [], [])
        # "Samuel" is the closer (shorter-distance) prefix completion of "Samu".
        assert _resolve_cast_id("Samue", name_map, []) == "cast_samuel"


def _slug(name: str) -> str:
    return name.lower().replace("-", "_").replace(" ", "_").replace("'", "")


def test_g3_genuine_tie_resolves_deterministically_with_warning() -> None:
    from pipeline.graph.parser.core import _resolve_cast_id, build_name_to_id_map

    cast = [
        CastNode(cast_id="cast_samuel", name="Samuel", provenance=_prov()),
        CastNode(cast_id="cast_samura", name="Samura", provenance=_prov()),
    ]
    name_map = build_name_to_id_map(cast, [], [])
    warnings: list[str] = []
    resolved = _resolve_cast_id("Sam", name_map, warnings)
    assert resolved == "cast_samuel"  # sorted deterministic winner
    assert any("ties between cast ids" in w for w in warnings)

    # Same outcome with reversed registration order.
    name_map_rev = build_name_to_id_map(list(reversed(cast)), [], [])
    assert _resolve_cast_id("Sam", name_map_rev, []) == "cast_samuel"


def test_g3_prop_with_same_display_name_does_not_clobber_cast() -> None:
    from pipeline.graph.parser.core import _resolve_cast_id, build_name_to_id_map
    from pipeline.graph.schema import PropNode

    cast = [CastNode(cast_id="cast_compass", name="Compass", provenance=_prov())]
    props = [PropNode(prop_id="prop_compass", name="Compass", provenance=_prov())]
    warnings: list[str] = []
    name_map = build_name_to_id_map(cast, [], props, warnings)
    assert name_map["compass"] == "cast_compass"
    assert any("already maps to" in w for w in warnings)
    assert _resolve_cast_id("Compass", name_map, []) == "cast_compass"


# ─── G4: dialogue_coverage_roles carry roles; ids live in their own key ──────


def _dialogue_graph() -> NarrativeGraph:
    from pipeline.graph.schema import FrameDialogueTurn

    graph = _two_cast_graph()
    frame = graph.frames["f_001"]
    frame.is_dialogue = True
    frame.dialogue = [
        FrameDialogueTurn(
            cast_id="cast_sarah",
            speaker_tag="Sarah",
            tone_delivery="urgent",
            text="They're early.",
            text_coordinate="dlg_f_001_01",
        ),
        FrameDialogueTurn(
            cast_id="cast_marshall",
            speaker_tag="Marshall",
            tone_delivery="calm",
            text="Hold position.",
            text_coordinate="dlg_f_001_02",
        ),
    ]
    return graph


def test_g4_video_prompt_emits_role_strings_for_restaging_guard(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_video_prompt
    from pipeline.graph.validators.prompt_pair import _RESTAGING_GUARD_ROLES

    prompt = assemble_video_prompt(_dialogue_graph(), "f_001", project_dir=tmp_path)

    assert prompt["dialogue_coverage_roles"]
    assert set(prompt["dialogue_coverage_roles"]) <= {
        "speaker_sync", "listener_reaction", "bridge_coverage",
        "prelap_entry", "carryover_tail",
    }
    # The guard can actually fire now.
    assert set(prompt["dialogue_coverage_roles"]) & _RESTAGING_GUARD_ROLES
    assert prompt["dialogue_coverage_ids"] == ["dlg_f_001_01", "dlg_f_001_02"]


def test_g4_restaging_guard_fires_when_guard_text_missing(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_image_prompt, assemble_video_prompt
    from pipeline.graph.validators.prompt_pair import (
        PromptPairCategory,
        PromptPairValidator,
    )

    graph = _dialogue_graph()
    image_prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    video_prompt = assemble_video_prompt(graph, "f_001", project_dir=tmp_path)

    # Sanity: the real assembled pair passes (guard text is present).
    ok = PromptPairValidator()._check_restaging_guard(image_prompt, video_prompt)
    assert ok == []

    # A regression dropping the guard line must now be detected.
    broken = dict(video_prompt)
    broken["prompt"] = "Smooth camera move with ambient audio only."
    issues = PromptPairValidator()._check_restaging_guard(image_prompt, broken)
    assert [i.category for i in issues] == [PromptPairCategory.RESTAGING_GUARD]


def test_g4_image_and_video_coverage_roles_match(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_image_prompt, assemble_video_prompt

    graph = _dialogue_graph()
    image_prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    video_prompt = assemble_video_prompt(graph, "f_001", project_dir=tmp_path)
    assert sorted(image_prompt["dialogue_coverage_roles"]) == sorted(video_prompt["dialogue_coverage_roles"])
    assert sorted(image_prompt["dialogue_coverage_ids"]) == sorted(video_prompt["dialogue_coverage_ids"])


# ─── G5: image/video dialogue_present computed from the same source ──────────


def test_g5_bridge_frame_in_legacy_span_has_consistent_dialogue_present(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_image_prompt, assemble_video_prompt
    from pipeline.graph.validators.prompt_pair import (
        IssueSeverity,
        validate_all_prompt_pairs,
    )

    graph = _two_cast_graph()
    # Add a silent bridge frame inside a legacy registry span f_001..f_002.
    graph.frames["f_002"] = FrameNode(
        frame_id="f_002",
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=1,
        location_id="loc_room",
        shot_description="reaction hold on the empty doorway",
        cast_ids=[],
        provenance=_prov(),
    )
    graph.frame_order.append("f_002")
    graph.dialogue["dlg_span_001"] = {
        "speaker": "Sarah",
        "cast_id": "cast_sarah",
        "line": "Keep the line open until I call back.",
        "primary_visual_frame": "f_001",
        "start_frame": "f_001",
        "end_frame": "f_002",
        "order": 0,
    }
    graph.dialogue_order.append("dlg_span_001")

    image_prompt = assemble_image_prompt(graph, "f_002", project_dir=tmp_path)
    video_prompt = assemble_video_prompt(graph, "f_002", project_dir=tmp_path)

    # The span union semantics apply to BOTH sides now.
    assert image_prompt["dialogue_present"] is True
    assert video_prompt["dialogue_present"] is True

    issues = validate_all_prompt_pairs(
        graph,
        {"f_002": image_prompt},
        {"f_002": video_prompt},
    )
    mismatch_errors = [
        i for i in issues
        if i.severity == IssueSeverity.ERROR and "dialogue_present mismatch" in i.description
    ]
    assert mismatch_errors == []


# ─── G6: multi-speaker dialogue keeps per-turn attribution ────────────────────


def test_g6_video_prompt_node_renders_each_turn_separately(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_video_prompt

    prompt = assemble_video_prompt(_dialogue_graph(), "f_001", project_dir=tmp_path)

    turns = prompt["dialogue_turns"]
    assert [t["speaker_tag"] for t in turns] == ["Sarah", "Marshall"]
    assert [t["text"] for t in turns] == ["They're early.", "Hold position."]

    node = prompt["video_prompt_node"]
    assert len(node["dialogue_turns"]) == 2
    assert node["dialogue_turns"][0]["speaker_tag"] == "Sarah"
    assert node["dialogue_turns"][1]["speaker_tag"] == "Marshall"
    assert 'Sarah: "They\'re early."' in node["dialogue_text"]
    assert 'Marshall: "Hold position."' in node["dialogue_text"]
    # The merged mis-attribution must be gone.
    assert 'Sarah, Marshall: "They\'re early. Hold position."' not in node["dialogue_text"]


# ─── G7: cast_to_cast_relations keyed per frame, cleared, token-bounded ──────


def test_g7_relations_keyed_per_frame_and_cleared_when_empty() -> None:
    from pipeline.graph.context_packs import build_frame_context_pack

    graph = _two_cast_graph()
    frame = graph.frames["f_001"]
    frame.cast_visible[1].frame_role = CastFrameRole.BACKGROUND
    frame.cast_visible[0].relational_position = [
        "cast_sarah_facing_cast_marshall_across_table",
    ]
    pack = build_frame_context_pack(graph, "f_001")
    assert pack["cast_to_cast_relations"] == [
        "cast_sarah_facing_cast_marshall_across_table"
    ]
    assert graph.cast_to_cast_relations["f_001"] == [
        "cast_sarah_facing_cast_marshall_across_table"
    ]
    assert "beat_1" not in graph.cast_to_cast_relations

    # Rebuilding the frame with no relations must CLEAR the stale entry.
    frame.cast_visible[0].relational_position = []
    build_frame_context_pack(graph, "f_001")
    assert graph.cast_to_cast_relations["f_001"] == []


def test_g7_carve_requires_token_boundary_matches() -> None:
    from pipeline.graph.context_packs import _carve_cast_to_cast

    relations = ["cast_meilin_watches_cast_ren_across_the_garden"]
    # cast_mei must NOT be counted as mentioned inside cast_meilin.
    assert _carve_cast_to_cast(relations, ["cast_mei", "cast_ren"]) == []
    assert _carve_cast_to_cast(relations, ["cast_meilin", "cast_ren"]) == relations


def test_g7_prompt_assembler_reads_frame_keyed_relations(tmp_path: Path) -> None:
    from pipeline.graph.prompt_assembler import assemble_image_prompt

    graph = _two_cast_graph()
    graph.cast_to_cast_relations["f_001"] = ["cast_sarah_facing_cast_marshall"]
    prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    assert "cast_sarah_facing_cast_marshall" in prompt["prompt"]

    # Legacy beat-keyed snapshots still resolve.
    graph.cast_to_cast_relations = {"beat_1": ["legacy_beat_keyed_relation"]}
    prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    assert "legacy_beat_keyed_relation" in prompt["prompt"]


# ─── G8: REP refiner duration clamp / boundary truncation / node refresh ─────


def test_g8_truncate_at_boundary_never_cuts_mid_sentence() -> None:
    from pipeline.graph.prompt_assembler.refiner import _truncate_at_boundary

    text = ("The camera pushes in slowly. " * 60).strip()  # > 1000 chars
    out = _truncate_at_boundary(text, 1000)
    assert len(out) <= 1000
    assert out.endswith(".")

    no_sentences = "word " * 300
    out2 = _truncate_at_boundary(no_sentences.strip(), 1000)
    assert len(out2) <= 1000
    assert not out2.endswith(" wor")  # no mid-word cut
    assert out2.split()[-1] == "word"


def test_g8_rep_refiner_clamps_duration_and_refreshes_node(tmp_path: Path, monkeypatch) -> None:
    from pipeline.graph.prompt_assembler import refiner

    image_path = tmp_path / "frames" / "f_001_gen.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"\x89PNG\r\n\x1a\n fake")

    long_text = "She lowers the phone and answers without breaking eye contact. " * 30

    async def _fake_agent(**kwargs):
        return (long_text, 4)  # REP consensus shorter than the dialogue needs

    monkeypatch.setattr(refiner, "_call_rep_video_prompt_agent", _fake_agent)

    video_prompt = {
        "frame_id": "f_001",
        "input_image_path": "frames/f_001_gen.png",
        "prompt": "deterministic prompt",
        "dialogue_line": "An eight second line that cannot fit in four seconds of clip time.",
        "dialogue": "An eight second line that cannot fit in four seconds of clip time.",
        "speaker_tag": "Sarah",
        "tone_delivery": "urgent",
        "estimated_speech_seconds": 7.2,
        "estimated_pause_seconds": 0.8,
        "dialogue_fit_status": "fits",
        "duration": 8,
        "dialogue_turns": [
            {"text": "An eight second line that cannot fit in four seconds of clip time.",
             "speaker_tag": "Sarah", "cast_id": "cast_sarah",
             "tone_delivery": "urgent", "text_coordinate": "dlg_001"},
        ],
    }

    result = asyncio.run(
        refiner.refine_rep_video_prompt(
            video_prompt, tmp_path, manifest_context="ctx", api_key="test-key"
        )
    )

    # 4s REP consensus clamped up to the 8s dialogue minimum.
    assert result["rep_duration"] == 8
    assert result["duration"] == 8
    assert result["rep_duration_reason"] == "rep_consensus_clamped_to_dialogue_minimum"
    # Boundary truncation under the 1000-char cap.
    assert len(result["rep_video_prompt"]) <= 1000
    assert result["rep_video_prompt"].endswith((".", "!", "?"))
    # video_prompt_node refreshed with the refined motion prompt + duration.
    node = result["video_prompt_node"]
    assert node["rep_duration"] == 8
    assert node["motion_prompt"] == result["rep_video_prompt"]
    assert node["dialogue_turns"][0]["speaker_tag"] == "Sarah"


# ─── G9: depth never carries the horizontal screen position ──────────────────


def test_g9_parser_leaves_depth_empty_without_depth_source() -> None:
    from pipeline.graph.parser.core import extract_frame_markers

    scenes = {
        "scene_1": BeatNode(
            beat_id="scene_1", cast_present=["cast_sarah"], provenance=_prov()
        )
    }
    creative = (
        "///SCENE: id=scene_1 | location=loc_room\n"
        "/// cast:Sarah | cam:north | screen_position:Sarah=frame_left\n"
        "Sarah stands at the window.\n"
    )
    frames, cast_states = extract_frame_markers(
        creative, scenes, {"sarah": "cast_sarah"}, []
    )
    state = cast_states[0]
    assert state.position == "frame_left"
    assert state.screen_position == "frame_left"
    assert state.depth == ""
    assert state.spatial_position == ""


def test_g9_alias_sync_does_not_leak_position_into_depth() -> None:
    record = FrameCastVisible(cast_id="cast_a", position="frame_left")
    assert record.depth == ""
    record_with_depth = FrameCastVisible(
        cast_id="cast_a", position="frame_left", depth="foreground"
    )
    assert record_with_depth.depth == "foreground"
    # Legacy spatial_position (depth vocabulary) still migrates to depth.
    legacy = FrameCastVisible(cast_id="cast_a", spatial_position="midground")
    assert legacy.depth == "midground"


# ─── G10: scene-level cast tokens resolve through the name map ───────────────


def test_g10_scene_cast_and_cast_states_resolve_display_names() -> None:
    from pipeline.graph.parser.core import parse_creative_output

    skeleton = (
        "///CAST:\n/:id=cast_sarah | /:name=Sarah\n"
        "///LOCATION:\n/:id=loc_room | /:name=Room\n"
        "///SCENE: id=scene_1 | location=loc_room | cast=Sarah\n"
    )
    creative = (
        "///SCENE: id=scene_1 | location=loc_room | cast_states=Sarah:wet\n"
        "/// cast:Sarah | cam:north\n"
        "Sarah drips on the carpet.\n"
    )
    warnings: list[str] = []
    name_map = {"sarah": "cast_sarah", "room": "loc_room"}
    parsed = parse_creative_output(creative, skeleton, name_map, warnings)

    # Scene-level cast= display name resolved to the canonical id.
    assert parsed["scenes"]["scene_1"].cast_present == ["cast_sarah"]
    # Scene-level cast_states=<Name>:<state> (`:` grammar) applied to the frame.
    state = parsed["cast_states"][0]
    assert state.cast_id == "cast_sarah"
    assert state.active_state_tag == "wet"


# ─── G12: manifest v3 duplicate top-level ids produce a diagnostic ───────────


def test_g12_duplicate_top_level_id_warns_and_does_not_shadow() -> None:
    from pipeline.graph.manifest_parser_v3 import parse_manifest_v3

    doc = parse_manifest_v3(
        "///Cast\n/:id=cast_sarah\n/:name=Sarah\n"
        "///Cast\n/:id=cast_sarah\n/:name=Impostor Sarah\n"
    )
    assert any("duplicate id 'cast_sarah'" in w for w in doc.warnings)
    assert doc.find("cast_sarah").name == "Sarah"  # first occurrence wins


# ─── G13: tokenizer does not fragment prose containing " ::word=" ────────────


def test_g13_prose_value_with_inline_tag_is_not_fragmented() -> None:
    from pipeline.graph.manifest_parser_v3 import parse_manifest_v3

    doc = parse_manifest_v3(
        "///Cast\n"
        "/:id=cast_sarah\n"
        "/:notes::summary=She scrawls ::call=home on the misted glass before leaving\n"
    )
    entity = doc.find("cast_sarah")
    notes = entity.field("notes")
    assert notes is not None
    assert notes.slots == ["summary"]
    assert notes.value == "She scrawls ::call=home on the misted glass before leaving"
    assert notes.sub == []


def test_g13_known_slot_multi_pair_fields_still_split() -> None:
    from pipeline.graph.manifest_parser_v3 import parse_manifest_v3

    doc = parse_manifest_v3(
        "///Cast\n"
        "/:id=cast_sarah\n"
        "/:head::eyes=brown ::hair=black shoulder length ::face=tired\n"
    )
    head = doc.find("cast_sarah").field("head")
    assert [s.slots for s in head.sub] == [["eyes"], ["hair"], ["face"]]
    assert [s.value for s in head.sub] == ["brown", "black shoulder length", "tired"]


# ─── G14: overlay merge never overwrites populated base fields ───────────────


def test_g14_overlay_fills_gaps_but_never_overwrites(tmp_path: Path) -> None:
    from pipeline.graph.schema import SubLocationNode

    base = _two_cast_graph()
    assert base.cast["cast_sarah"].name == "Sarah"  # populated base field

    overlay = _two_cast_graph()
    overlay.cast["cast_sarah"].name = "Impostor Sarah"  # must lose
    overlay.cast["cast_sarah"].summary = "steady under pressure"
    overlay.sublocations["loc_room_corner"] = SubLocationNode(
        location_id="loc_room_corner",
        parent_location_id="loc_room",
        name="Corner",
        description="reading nook",
    )
    overlay.cast_to_cast_relations["f_001"] = ["cast_sarah_facing_cast_marshall"]

    store = GraphStore(tmp_path)
    store.save(base)
    store.save_overlay("agent_a", overlay)
    merged = store.load_and_merge_overlays()

    # Populated base field preserved; empty base field filled.
    assert merged.cast["cast_sarah"].name == "Sarah"
    assert merged.cast["cast_sarah"].summary == "steady under pressure"
    # Previously-dropped registries now merge.
    assert "loc_room_corner" in merged.sublocations
    assert merged.cast_to_cast_relations["f_001"] == ["cast_sarah_facing_cast_marshall"]


# ─── G15: remote-reference inference skips stopword name tokens ──────────────


def test_g15_article_in_name_does_not_mark_cast_referenced() -> None:
    from pipeline.graph.parser.core import _infer_referenced_cast_ids

    prose = (
        "Sarah lifts the phone from the table and listens. "
        "The hum of the refrigerator fills the kitchen as the call connects."
    )
    referenced = _infer_referenced_cast_ids(
        prose,
        [("The Stranger", "cast_stranger"), ("Sarah", "cast_sarah")],
    )
    # "the" must not qualify The Stranger as referenced.
    assert referenced == set()


def test_g15_genuine_remote_call_still_detected() -> None:
    from pipeline.graph.parser.core import _infer_referenced_cast_ids

    prose = "Sarah answers a call from Marshall and puts Marshall on speaker."
    referenced = _infer_referenced_cast_ids(
        prose,
        [("Marshall", "cast_marshall"), ("Sarah", "cast_sarah")],
    )
    assert referenced == {"cast_marshall"}


# ─── G16: auto-fixer reads structured ids, not regexed messages ──────────────


def test_g16_issues_carry_structured_ids_and_fixes_use_them(tmp_path: Path) -> None:
    from pipeline.graph.validators.continuity import validate_continuity

    graph = _two_cast_graph()
    issues = validate_continuity(graph, fix=True, project_dir=tmp_path)

    appears = [i for i in issues if i["check_name"] == "MISSING_APPEARS_IN"]
    assert appears, "expected a MISSING_APPEARS_IN issue for the smoke graph"
    for issue in appears:
        assert issue["cast_id"].startswith("cast_")
        # Message reworded for humans must not break the fixer anymore:
        assert issue.get("auto_fixed") is True

    edge_pairs = {(e.source_id, e.target_id) for e in graph.edges}
    assert ("cast_sarah", "f_001") in edge_pairs


def test_g16_apply_fixes_works_even_if_message_text_changes() -> None:
    from pipeline.graph.validators.continuity import _apply_fixes

    graph = _two_cast_graph()
    issue = {
        "severity": "ERROR",
        "frame_id": "f_001",
        "check_name": "MISSING_APPEARS_IN",
        "message": "completely reworded human text with no parsable ids",
        "cast_id": "cast_sarah",
    }
    _apply_fixes(graph, [issue])
    assert issue.get("auto_fixed") is True
    assert any(
        e.source_id == "cast_sarah" and e.target_id == "f_001" for e in graph.edges
    )


# ─── G17: REP window ordering is numeric past 999 frames ─────────────────────


def test_g17_rep_batch_orders_frames_numerically(tmp_path: Path, monkeypatch) -> None:
    from pipeline.graph.prompt_assembler import refiner

    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    for fid in ("f_0999", "f_1000", "f_1001", "f_0998"):
        (prompt_dir / f"{fid}_video.json").write_text(
            json.dumps({"frame_id": fid}), encoding="utf-8"
        )

    seen_order: list[str] = []

    async def _fake_refine(data, project_dir, **kwargs):
        seen_order.append(str(data.get("frame_id")))
        data["refined_by"] = "rep-video"
        return data

    monkeypatch.setattr(refiner, "refine_rep_video_prompt", _fake_refine)
    # Serialize execution so the recorded order is the dispatch order.
    results = asyncio.run(
        refiner.refine_all_video_prompts(tmp_path, api_key="test", concurrency=1)
    )

    assert results["refined"] == 4
    assert seen_order == ["f_0998", "f_0999", "f_1000", "f_1001"]
