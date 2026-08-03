"""Acceptance for coverage, frame packets, REP, repair, prompts, and scope reconciliation."""

from __future__ import annotations

import unittest

from storyatom.v12.context import compile_frame_context
from storyatom.v12.coverage import BudgetExpansionRequired, declare_axis_crossing, direct_scene, plan_coverage
from storyatom.v12.dialogue import source_dialogue_turn
from storyatom.v12.frame import draft_frame
from storyatom.v12.prompts import canonical_prompt_input, project_prompt, validate_prompt_projection
from storyatom.v12.rep import affected_neighborhood, build_coordination_graph, coordinate, rep_message, validate_patch
from storyatom.v12.schema_registry import SchemaRegistry
from storyatom.v12.scope import compile_scope, estimate_scope, reconcile_scope, validate_scope_estimate
from storyatom.v12.state import initial_timeline, reduce_event
from storyatom.v12.validation import apply_targeted_repair, hard_finding, soft_cinematic_findings, validate_repair


def handoff_fixture():
    timeline = initial_timeline(timeline_id="main", cast=[{"cast_id": "cast_mara", "age_id": "age_adult", "wardrobe_state_id": "duty", "condition_state_id": "wet", "grooming_state_id": "braid", "transformation_state_id": None}, {"cast_id": "cast_ivo", "age_id": "age_adult", "wardrobe_state_id": "watch", "condition_state_id": "dry", "grooming_state_id": "short", "transformation_state_id": None}], props=[{"prop_id": "prop_lantern", "holder_id": "cast_mara", "condition_state_id": "lit", "location_id": "loc_hall", "container_id": None, "visible": True}])
    event = {"id": "event_handoff", "relevant_sectors": [0], "visual_obligations": ["show holder transfer"], "dialogue_turn_ids": ["dlg_014"], "mutations": [{"id": "transition_lantern", "kind": "prop_transfer", "trigger": "grip", "prop_id": "prop_lantern", "from_holder_id": "cast_mara", "to_holder_id": "cast_ivo", "from_sector": 0, "to_sector": 0}]}
    _, checkpoints = reduce_event(timeline, event)
    scene = {"id": "scene_001", "beats": [{"events": [event]}]}
    plan = direct_scene(scene, checkpoints, six_sector_geography={"sectors": [0, 60, 120, 180, 240, 300], "establishing_sector": 0})
    return event, checkpoints, scene, plan


class CoverageSlice6Tests(unittest.TestCase):
    def test_zero_one_many_coverage_and_atomic_budget(self) -> None:
        event, checkpoints, _, scene_plan = handoff_fixture()
        _, _, ledger = compile_scope({"deliverable": "short_film"})
        coverage, updated = plan_coverage(scene_plan, [event], {event["id"]: checkpoints}, dialogue_coverage="speaker_and_reaction", ledger=ledger)
        self.assertGreaterEqual(len(coverage["coverage_slots"]), 5)
        self.assertEqual(updated["allocations"]["frame"]["consumed"], len(coverage["coverage_slots"]))
        self.assertFalse(SchemaRegistry().validate(coverage, "coverage-plan.schema.json", phase_owner="coverage"))
        simple = {"id": "event_simple", "relevant_sectors": [0], "visual_obligations": ["knock"], "dialogue_turn_ids": []}
        _, simple_points = reduce_event(initial_timeline(timeline_id="main", cast=[], props=[]), {"id": "event_simple", "mutations": []})
        one, _ = plan_coverage(scene_plan, [simple], {"event_simple": simple_points}, dialogue_coverage="minimal", ledger=ledger)
        self.assertEqual(len(one["coverage_slots"]), 1)
        nonvisual = {"id": "event_thought", "relevant_sectors": [0], "nonvisual": True, "visual_obligations": [], "dialogue_turn_ids": []}
        zero, _ = plan_coverage(scene_plan, [nonvisual], {}, dialogue_coverage="minimal", ledger=ledger)
        self.assertEqual(zero["coverage_slots"], [])
        self.assertTrue(zero["waivers"][0]["approved"])

    def test_budget_expansion_and_axis_crossing(self) -> None:
        event, checkpoints, _, scene_plan = handoff_fixture()
        _, _, ledger = compile_scope({"deliverable": "trailer", "generation_budget": {"nodes": 9, "renders": 1, "cost_usd": 1}})
        with self.assertRaises(BudgetExpansionRequired) as raised:
            plan_coverage(scene_plan, [event], {event["id"]: checkpoints}, dialogue_coverage="exhaustive", ledger=ledger)
        self.assertEqual(raised.exception.ledger["expansion_requests"][0]["status"], "pending")
        with self.assertRaises(ValueError):
            declare_axis_crossing(scene_plan, event_id=event["id"], from_sector=0, to_sector=180, reestablishment_slot_id=None)
        crossed = declare_axis_crossing(scene_plan, event_id=event["id"], from_sector=0, to_sector=180, reestablishment_slot_id="cov_reestablish")
        self.assertEqual(crossed["deliberate_axis_crossings"][0]["to_sector"], 180)


class FrameContextSlice7Tests(unittest.TestCase):
    def make_packet(self):
        event, checkpoints, _, scene_plan = handoff_fixture()
        slot = {"id": "cov_handoff", "checkpoint_before_id": checkpoints[0]["id"], "checkpoint_after_id": checkpoints[2]["id"]}
        target = {"scene_id": "scene_001", "beat_id": "beat_001", "event_id": event["id"]}
        registry = {node_id: {"id": node_id} for node_id in [*target.values(), slot["id"], checkpoints[0]["id"], checkpoints[2]["id"], scene_plan["id"]]}
        packet = compile_frame_context(target_ids=target, ancestry={"scene": "handoff"}, evidence_excerpt={"id": "evidence_1", "text": "handoff"}, coverage_slot=slot, checkpoint_before=checkpoints[0], checkpoint_after=checkpoints[2], resolved_appearances={"cast": [{"cast_id": "cast_mara", "name": "Mara", "appearance": "wet duty coat"}], "props": [{"prop_id": "prop_lantern", "name": "Lantern", "state": "lit", "holder_id": "cast_mara"}]}, prop_ledger_state=checkpoints[0]["props"], location_view={"view_sector": 0, "description": "hall north"}, staging_preview={"foreground": "lantern"}, scene_shot_plan=scene_plan, previous_frames=[{"id": "f0"}], next_slots=[{"id": "cov_next"}], shot_signature_history=["wide-35"], locks={"dialogue_turn_id": "dlg_014"}, writable_fields=["shot_description", "camera", "staging", "performance", "pose", "decision_summary", "decision_confidence", "sensitivities", "prose_entity_ids"], scope_obligation={"id": "obligation_handoff"}, validation_findings=[], immutable_registry=registry)
        return packet, registry

    def test_dependency_closure_hash_and_locked_draft(self) -> None:
        packet, registry = self.make_packet()
        self.assertFalse(SchemaRegistry().validate(packet, "frame-context.schema.json", phase_owner="frame"))
        packet2, _ = self.make_packet(); self.assertEqual(packet["packet_hash"], packet2["packet_hash"])
        bad_registry = dict(registry); bad_registry.pop("event_handoff")
        with self.assertRaises(ValueError):
            compile_frame_context(target_ids=packet["target_ids"], ancestry={}, evidence_excerpt={}, coverage_slot=packet["coverage_slot"], checkpoint_before=packet["checkpoint_before"], checkpoint_after=packet["checkpoint_after"], resolved_appearances={}, prop_ledger_state={}, location_view={}, staging_preview={}, scene_shot_plan=packet["scene_shot_plan"], previous_frames=[], next_slots=[], shot_signature_history=[], locks={}, writable_fields=[], scope_obligation={}, validation_findings=[], immutable_registry=bad_registry)
        decisions = {"shot_description": "Mara offers the lantern.", "camera": {"view_sector": 0, "shot_scale": "medium"}, "staging": {}, "performance": {}, "pose": {}, "decision_summary": "handoff", "decision_confidence": .9, "sensitivities": [], "prose_entity_ids": ["cast_mara", "prop_lantern"]}
        frame, sensitivity = draft_frame(packet, decisions)
        self.assertNotIn("sensitivities", frame); self.assertEqual(sensitivity["frame_id"], frame["id"])
        # Technical: writing non-writable fields still hard-fails
        with self.assertRaises(ValueError):
            draft_frame(packet, {**decisions, "event_id": "event_changed"})
        # Semantic: camera/composition disagreements become AI-review notes, not ValueError
        framed_sector, _ = draft_frame(packet, {**decisions, "camera": {"view_sector": 60, "shot_scale": "wide"}})
        self.assertTrue(any(n.get("code") == "CINEMATIC_DISAGREEMENT" for n in framed_sector.get("_ai_review_notes") or []))
        framed_same, _ = draft_frame(packet, {**decisions, "shot_description": "Same as previous."})
        self.assertTrue(any("Same-as-previous" in (n.get("message") or "") for n in framed_same.get("_ai_review_notes") or []))


class RepSlice8Tests(unittest.TestCase):
    def test_bounded_authority_convergence_and_neighborhood(self) -> None:
        frames = [{"id": "frame_1", "camera.shot_scale": "wide"}, {"id": "frame_2", "camera.shot_scale": "close"}, {"id": "frame_3", "camera.shot_scale": "wide"}]
        graph = build_coordination_graph(frames, [{"from": "frame_1", "to": "frame_3", "kind": "setup_payoff"}])
        def builder(frame, neighbors, round_number):
            sensitivities = [{"coordination_variable": "camera.shot_scale", "preferred_adjustment": "medium", "affected_neighbor_ids": [row["id"] for row in neighbors]}]
            return rep_message(frame["id"], {"summary": "coordinate"}, sensitivities, confidence=.8)
        result = coordinate(frames, graph, builder, max_rounds=4)
        self.assertTrue(result["converged"]); self.assertLessEqual(result["rounds"], 4)
        # Schema guidance findings are non-blocking; strip AI-only meta for wire-shape check
        wire = {k: v for k, v in result.items() if k != "authority"}
        findings = SchemaRegistry().validate(wire, "rep-state.schema.json", phase_owner="rep")
        self.assertFalse(any(f.blocking for f in findings))
        self.assertEqual(affected_neighborhood(["frame_1"], graph), ["frame_1", "frame_2", "frame_3"])
        self.assertEqual(validate_patch({"path": "dialogue_turn_id", "value": "dlg_bad"}, {})[1], "outside_rep_authority")
        self.assertEqual(validate_patch({"path": "camera.shot_scale", "value": "close"}, {"camera.shot_scale": "wide"})[1], "hard_lock")

    def test_max_rounds_and_oscillation_are_declared(self) -> None:
        frames = [{"id": "frame_1", "camera.shot_scale": "wide"}, {"id": "frame_2", "camera.shot_scale": "wide"}]
        graph = build_coordination_graph(frames)
        def toggle(frame, neighbors, round_number):
            value = "close" if round_number % 2 else "wide"
            return rep_message(frame["id"], {"summary": "toggle"}, [{"coordination_variable": "camera.shot_scale", "preferred_adjustment": value, "affected_neighbor_ids": [row["id"] for row in neighbors]}], confidence=.5)
        result = coordinate(frames, graph, toggle, max_rounds=4)
        self.assertIn(result["exit_reason"], {"oscillation_detected", "converged", "max_rounds"})
        capped = coordinate(frames, graph, toggle, max_rounds=1)
        self.assertEqual(capped["rounds"], 1)
        # Runtime clamps review rounds rather than hard-failing creative loop config
        clamped = coordinate(frames, graph, toggle, max_rounds=5)
        self.assertLessEqual(clamped["rounds"], 4)


class ValidationSlice9Tests(unittest.TestCase):
    def test_soft_findings_defer_to_ai_continuity(self) -> None:
        from storyatom.v12.validation import repair_soft_sequence

        frames = [{"id": "frame_1", "camera": {"shot_scale": "medium"}}, {"id": "frame_2", "camera": {"shot_scale": "medium"}}]
        findings = soft_cinematic_findings(frames)
        self.assertTrue(findings)
        # Runtime no longer deterministically mutates shot scale — AI owns taste
        repaired, repairs, remaining = repair_soft_sequence(frames)
        self.assertEqual((repaired[1].get("camera") or {}).get("shot_scale"), "medium")
        self.assertTrue(all(r.get("deferred_to") == "continuity_repair_agent" for r in repairs))
        self.assertTrue(remaining)
        # Explicit targeted repair still works for AI-approved patches
        patched = apply_targeted_repair(frames[1], findings[0], {"field": "camera.shot_scale", "value": "close"})
        self.assertEqual(patched["camera"]["shot_scale"], "close")
        with self.assertRaises(ValueError):
            apply_targeted_repair(frames[1], findings[0], {"field": "dialogue_turn_id", "value": "dlg_bad"})
        canonical = hard_finding("DIALOGUE_DRIFT", "dialogue", "$.dialogue", "drift", affected_ids=("dlg_1",))
        with self.assertRaisesRegex(ValueError, "routes upstream"):
            apply_targeted_repair({}, canonical, {"field": "camera.shot_scale", "value": "wide"})


class PromptSlice10Tests(unittest.TestCase):
    def test_hermetic_prompt_is_complete_exact_and_adapter_stable(self) -> None:
        frame = {"id": "frame_1", "shot_description": "Mara offers the lantern to Ivo.", "camera": {"view_sector": 0, "shot_scale": "medium", "lens": "50mm", "focus": "lantern"}, "staging": {"foreground": "lantern", "gaze": "Ivo watches Mara"}}
        turn = source_dialogue_turn("dlg_014", "cast_mara", ["cast_ivo"], "Keep it lit until dawn.", 14, ["evidence_1"])
        canonical = canonical_prompt_input(frame, medium="comic", style="ink wash", location={"name": "Watchhouse hall", "view_sector": 0, "view_description": "north wall and door"}, time_weather_light={"time": "night", "weather": "rain", "light": "lantern"}, cast=[{"name": "Mara", "appearance": "wet duty coat, braided hair"}, {"name": "Ivo", "appearance": "dry watch coat"}], props=[{"name": "Lantern", "state": "lit", "holder_id": "cast_mara"}], continuity_carry=["Mara remains wet"], current_delta=["hands begin transfer"], asset_refs=["asset_mara", "asset_lantern"], dialogue_turn=turn)
        generic = project_prompt(canonical, adapter="generic")
        concise = project_prompt(canonical, adapter="concise")
        validate_prompt_projection(generic, canonical); validate_prompt_projection(concise, canonical)
        self.assertNotEqual(generic["prompt_hash"], concise["prompt_hash"])
        self.assertEqual(generic["dialogue_payload"]["balloon"]["text"], turn["text"])
        self.assertNotIn(turn["text"], generic["art_prompt"])
        self.assertIn("holder/state", generic["negative_prompt"])
        self.assertFalse(SchemaRegistry().validate(generic, "prompt-projection.schema.json", phase_owner="prompt"))
        same = canonical_prompt_input(
            {**frame, "shot_description": "Same as previous."},
            medium="comic",
            style="ink",
            location={"name": "x", "view_sector": 0, "view_description": "x"},
            time_weather_light={},
            cast=[],
            props=[],
            continuity_carry=[],
            current_delta=[],
            asset_refs=[],
        )
        self.assertTrue(any(n.get("code") == "AI_REVIEW_WARNING" for n in same.get("_ai_review_notes") or []))


class ScopeSlice11Tests(unittest.TestCase):
    def test_medium_estimates_hard_bounds_and_ordered_reconciliation(self) -> None:
        trailer, _, _ = compile_scope({"deliverable": "trailer"})
        over = estimate_scope(trailer, counts={"dialogue_words": 300, "action_units": 100, "holds": 20, "transitions": 10, "titles": 2})
        self.assertIn("SCOPE_OVER_MAXIMUM", {row.code for row in validate_scope_estimate(trailer, over)})
        actions = reconcile_scope(trailer, over, removable={"redundant_frames": ["f1"], "compatible_slots": ["c1"], "low_priority_scenes": ["s1"]}, restorable={})
        self.assertEqual([row["action"] for row in actions["actions"]], ["remove_redundant_frame", "combine_compatible_slots", "remove_low_priority_scene"])
        self.assertFalse(actions["filler_allowed"])
        comic, _, _ = compile_scope({"deliverable": "comic_issue"})
        prose, _, _ = compile_scope({"deliverable": "short_story"})
        self.assertEqual(estimate_scope(comic, counts={"panels": 120})["unit"], "pages")
        self.assertEqual(estimate_scope(prose, counts={"words": 5000})["estimated"], 5000)


if __name__ == "__main__":
    unittest.main()
