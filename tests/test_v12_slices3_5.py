"""Acceptance for evidence/canon, canonical dialogue, and temporal state."""

from __future__ import annotations

import unittest

from storyatom.v12.canon import assert_canon_unchanged, canonical_fact, decide_delta, freeze_canon, invalidate_descendants, make_evidence, propose_delta, supersede_delta
from storyatom.v12.contracts import compile_creative_policy
from storyatom.v12.dialogue import authored_dialogue_turn, frame_dialogue_binding, project_dialogue, source_dialogue_turn, validate_dialogue
from storyatom.v12.schema_registry import SchemaRegistry
from storyatom.v12.package_validation import validate_v12_package
from storyatom.v12.prompts import art_prompt_has_dialogue_lettering
from storyatom.v12.scope import compile_scope
from storyatom.wiki.model import build_wiki_model
from storyatom.v12.state import bind_coverage_slot, initial_timeline, reduce_event, resolve_frame_state


class EvidenceCanonSlice3Tests(unittest.TestCase):
    def test_evidence_is_stable_and_canon_requires_provenance(self) -> None:
        evidence = make_evidence("source_1", "text", {"line_start": 12, "line_end": 12}, "Mara holds the lantern.")
        self.assertEqual(evidence, make_evidence("source_1", "text", {"line_start": 12, "line_end": 12}, "Mara holds the lantern."))
        self.assertFalse(SchemaRegistry().validate(evidence, "evidence.schema.json", phase_owner="evidence"))
        fact = canonical_fact("Mara holds lantern", evidence_ids=[evidence["id"]], inference_kind="explicit", confidence=1)
        canon = freeze_canon("extraction", {"events.handoff.precondition": fact}, [evidence], [])
        self.assertTrue(canon["frozen"])
        with self.assertRaises(ValueError):
            canonical_fact("invented", inference_kind="invented", confidence=0.5)

    def test_policy_delta_lifecycle_and_modes(self) -> None:
        strict = compile_creative_policy("strict")
        with self.assertRaises(ValueError):
            propose_delta("delta_new_character", "new_characters", [{"op": "add"}], strict, affected_ids=[])
        balanced = compile_creative_policy("balanced")
        proposed = propose_delta("delta_bridge", "connective_action", [{"op": "add", "path": "events.bridge"}], balanced, affected_ids=["event_a"])
        self.assertFalse(SchemaRegistry().validate(proposed, "creative-delta.schema.json", phase_owner="canon"))
        accepted = decide_delta(proposed, "accepted", authority_id="director", reason="preserves cause")
        evidence = make_evidence("source_1", "text", {"line": 1}, "A then B")
        fact = canonical_fact("bridge action", evidence_ids=[evidence["id"]], inference_kind="invented", confidence=0.7, creative_delta_id=accepted["id"])
        canon = freeze_canon("adaptation", {"events.bridge": fact}, [evidence], [accepted], creative_policy=balanced)
        self.assertEqual(canon["accepted_delta_ids"], [accepted["id"]])
        rejected = decide_delta(propose_delta("delta_reject", "connective_action", [], balanced, affected_ids=[]), "rejected", authority_id="director", reason="unneeded")
        with self.assertRaises(ValueError):
            freeze_canon("adaptation", {"bad": canonical_fact("bad", inference_kind="invented", confidence=1, creative_delta_id=rejected["id"])}, [], [rejected])
        creative_locked = compile_creative_policy("creative", mandatory_anchor_ids=["event_dawn"])
        with self.assertRaises(ValueError):
            propose_delta("delta_plot", "plot_outcome_changes", [], creative_locked, affected_ids=["event_dawn"])
        superseded = supersede_delta(accepted, replacement_delta_id="delta_bridge_2", authority_id="director")
        self.assertEqual(superseded["status"], "superseded")

    def test_downstream_cannot_mutate_frozen_canon_and_invalidation_is_targeted(self) -> None:
        evidence = make_evidence("s", "text", {"line": 1}, "fact")
        canon = freeze_canon("extraction", {"a": canonical_fact(1, evidence_ids=[evidence["id"]], inference_kind="explicit", confidence=1)}, [evidence], [])
        assert_canon_unchanged(canon, dict(canon))
        changed = dict(canon); changed["canon_version"] = 2
        with self.assertRaises(ValueError):
            assert_canon_unchanged(canon, changed)
        invalid = invalidate_descendants(["event_1"], {"event_1": ["cov_1"], "cov_1": ["frame_1"], "other": ["frame_2"]})
        self.assertEqual(invalid, ["cov_1", "frame_1"])


class DialogueSlice4Tests(unittest.TestCase):
    def test_verbatim_dialogue_references_and_projections_are_exact(self) -> None:
        text = "Keep it lit until dawn.\r\nDo you understand?"
        turn = source_dialogue_turn("dlg_014", "cast_mara", ["cast_ivo"], text, 14, ["evidence_1"], delivery={"emotion": "guarded", "volume": "quiet", "pace": "measured", "interruption": None})
        self.assertEqual(turn["text"], "Keep it lit until dawn.\nDo you understand?")
        self.assertFalse(SchemaRegistry().validate(turn, "dialogue-turn.schema.json", phase_owner="dialogue"))
        validate_dialogue([turn], cast_ids={"cast_mara", "cast_ivo"}, references=[{"dialogue_turn_id": "dlg_014", "text": turn["text"]}])
        for medium in ("cinematic_storyboard", "comic", "video", "prose"):
            projection = project_dialogue(turn, medium)
            self.assertIn("dlg_014", str(projection))
            def values(value):
                if isinstance(value, dict):
                    return [leaf for child in value.values() for leaf in values(child)]
                if isinstance(value, list):
                    return [leaf for child in value for leaf in values(child)]
                return [value]
            self.assertIn(turn["text"], values(projection))
        comic = project_dialogue(turn, "comic")
        self.assertEqual(comic["balloon"]["text"], turn["text"])
        self.assertIsNone(comic["art_prompt_text"])

    def test_authored_requires_accepted_delta_and_frame_roles_are_refs(self) -> None:
        accepted = {"id": "delta_dialogue", "status": "accepted"}
        turn = authored_dialogue_turn("dlg_auth", "cast_mara", [], "Wait.", 1, creative_delta=accepted)
        binding = frame_dialogue_binding(turn, "speaker", "speaking")
        self.assertEqual(binding["dialogue_turn_id"], turn["id"])
        self.assertNotIn("text", binding)
        with self.assertRaises(ValueError):
            authored_dialogue_turn("dlg_bad", "cast_mara", [], "No", 2, creative_delta={"id": "d", "status": "rejected"})
        # Wording / cast registry are agent-owned — validate_dialogue only checks structure.
        validate_dialogue([turn], cast_ids={"cast_other"})
        with self.assertRaises(ValueError):
            validate_dialogue([turn], cast_ids={"cast_mara"}, references=[{"dialogue_turn_id": "dlg_missing"}])

    def test_no_downstream_dialogue_copies_exact_frame_binding_and_all_media(self) -> None:
        registry = SchemaRegistry()
        scene = {"scenes": [{"id": "scene_001", "order": 1, "title": "x", "dramatic_purpose": "x", "narrative_ids": ["nar_1"], "location_id": "loc_1", "sub_location_id": "subloc_1", "participants": [], "ordered_action_summary": [], "dialogue_turn_ids": ["dlg_014"], "visual_obligations": [], "continuity_risks": [], "dialogue_block": [{"line": "drift"}]}], "has_more": False, "assumptions": []}
        self.assertTrue(registry.validate(scene, "scenes.schema.json", phase_owner="scene"))
        self.assertTrue(art_prompt_has_dialogue_lettering("Render a speech balloon reading KEEP IT LIT", "Keep it lit until dawn."))
        _, _, _ = compile_scope({"deliverable": "trailer", "medium": "video"})
        turn = source_dialogue_turn("dlg_014", "cast_mara", ["cast_ivo"], "Keep it lit until dawn.", 1, ["evidence_quote"], source_span={"line_start": 2, "line_end": 2})
        graph = {"format": "storyatom.project_graph/v1.2", "compatibility_projection": {"meta": {}, "world": {"cast": [{"id": "cast_mara", "name": "Mara"}]}, "story": {"narratives": [], "dialogue_turns": [turn]}, "scenes": [], "stats": {}}}
        wiki = build_wiki_model(graph)
        self.assertIn(turn["text"], str(wiki))
        package_graph = {"canon_graph": {"canon_hash": "a" * 64, "world": {"cast": [{"id": "cast_mara"}, {"id": "cast_ivo"}]}, "story": {"dialogue_turns": [turn]}}, "scope_contract": {"dialogue_coverage": "speaker_and_reaction"}, "cinematic_graph": {"frames": [{"id": "frame_1", "coverage_slot_id": "cov_1", "dialogue_turn_id": "dlg_014", "dialogue_role": "speaker", "speaker_cast_id": "cast_ivo", "listener_cast_ids": ["cast_mara"], "visible": {}}], "coverage_slots": [{"id": "cov_1", "event_id": "event_1", "dialogue_turn_id": "dlg_014", "dialogue_role": "speaker", "checkpoint_before_id": "cp_1", "checkpoint_after_id": "cp_1"}], "state_checkpoints": [{"id": "cp_1", "event_id": "event_1", "moment": "during", "cast": {}, "props": {}}], "rep_states": [], "prompt_projections": []}}
        self.assertIn("FRAME_DIALOGUE_PARTICIPANT_DRIFT", {finding.code for finding in validate_v12_package(package_graph)})


class TemporalStateSlice5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.timeline = initial_timeline(timeline_id="main", cast=[{"cast_id": "cast_mara", "age_id": "age_adult", "wardrobe_state_id": "wardrobe_duty", "condition_state_id": "condition_wet", "grooming_state_id": "grooming_braid", "transformation_state_id": None}], props=[{"prop_id": "prop_lantern", "holder_id": "cast_mara", "condition_state_id": "lit", "location_id": "loc_hall", "container_id": None, "visible": True}])

    def test_handoff_checkpoints_and_frame_resolution(self) -> None:
        event = {"id": "event_handoff", "mutations": [{"id": "transition_lantern", "kind": "prop_transfer", "trigger": "Ivo grips the handle", "prop_id": "prop_lantern", "from_holder_id": "cast_mara", "to_holder_id": "cast_ivo", "from_sector": 0, "to_sector": 0}]}
        after, checkpoints = reduce_event(self.timeline, event)
        self.assertEqual([row["moment"] for row in checkpoints], ["before", "during", "after"])
        self.assertEqual(checkpoints[0]["props"]["prop_lantern"]["holder_id"], "cast_mara")
        self.assertTrue(checkpoints[1]["transient"]["transition_lantern"]["both_hands_contact"])
        self.assertEqual(checkpoints[2]["props"]["prop_lantern"]["holder_id"], "cast_ivo")
        for checkpoint in checkpoints:
            self.assertFalse(SchemaRegistry().validate(checkpoint, "state-checkpoint.schema.json", phase_owner="state"))
        slot = bind_coverage_slot({"id": "cov_transfer"}, checkpoints[0], checkpoints[2], moment_within_event="transition", transition_ids=["transition_lantern"])
        self.assertEqual(slot["checkpoint_before_id"], checkpoints[0]["id"])
        resolved = resolve_frame_state(checkpoints[0], visible_cast_ids=["cast_mara"], visible_prop_ids=["prop_lantern"], performance={"cast_mara": {"emotion": "concern"}}, poses={"cast_mara": "offering"})
        self.assertEqual(resolved["cast"][0]["carried_prop_ids"], ["prop_lantern"])
        self.assertNotIn("pose", after["cast"]["cast_mara"])

    def test_persistence_age_legality_offscreen_and_parallel_timelines(self) -> None:
        event = {"id": "event_wait", "mutations": []}
        after, points = reduce_event(self.timeline, event)
        self.assertEqual(after["cast"]["cast_mara"]["condition_state_id"], "condition_wet")
        self.assertEqual(points[2]["cast"]["cast_mara"]["wardrobe_state_id"], "wardrobe_duty")
        with self.assertRaises(ValueError):
            reduce_event(self.timeline, {"id": "event_bad_age", "mutations": [{"id": "transition_age", "kind": "cast_axis", "trigger": "cut", "axis": "age_id", "cast_id": "cast_mara", "value": "age_old"}]})
        future, _ = reduce_event(self.timeline, {"id": "event_dry", "mutations": [{"id": "transition_dry", "kind": "cast_axis", "trigger": "fire dries coat", "axis": "condition_state_id", "cast_id": "cast_mara", "value": "condition_dry"}]})
        self.assertEqual(self.timeline["cast"]["cast_mara"]["condition_state_id"], "condition_wet")
        parallel = initial_timeline(timeline_id="parallel", cast=list(self.timeline["cast"].values()), props=list(self.timeline["props"].values()))
        self.assertNotEqual(parallel["timeline_id"], future["timeline_id"])

    def test_each_intra_event_mutation_has_an_exact_checkpoint(self) -> None:
        event = {"id": "event_double_handoff", "mutations": [
            {"id": "transition_ab", "kind": "prop_transfer", "trigger": "Ivo grips", "prop_id": "prop_lantern", "from_holder_id": "cast_mara", "to_holder_id": "cast_ivo", "from_sector": 0, "to_sector": 0},
            {"id": "transition_bc", "kind": "prop_transfer", "trigger": "Ivo passes to Sera", "prop_id": "prop_lantern", "from_holder_id": "cast_ivo", "to_holder_id": "cast_sera", "from_sector": 0, "to_sector": 60},
        ]}
        _, points = reduce_event(self.timeline, event)
        during = [point for point in points if point["moment"] == "during"]
        self.assertEqual([point["transition_ids"] for point in during], [["transition_ab"], ["transition_bc"]])
        self.assertEqual(during[0]["props"]["prop_lantern"]["holder_id"], "cast_ivo")
        self.assertEqual(during[1]["props"]["prop_lantern"]["holder_id"], "cast_sera")
        with self.assertRaisesRegex(ValueError, "reachability"):
            reduce_event(self.timeline, {"id": "event_unplaced", "mutations": [{"id": "t", "kind": "prop_transfer", "trigger": "x", "prop_id": "prop_lantern", "from_holder_id": "cast_mara", "to_holder_id": "cast_ivo"}]})


if __name__ == "__main__":
    unittest.main()
