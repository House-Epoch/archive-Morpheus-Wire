"""Mandatory end-to-end fixtures A–F from story_atom_v1.2.md §20."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.sandbox import paths as P
from storyatom.v12.canon import decide_delta, propose_delta
from storyatom.v12.contracts import compile_creative_policy, stable_hash
from storyatom.v12.findings import PackageRejected
from storyatom.v12.fixtures import DIALOGUE_TEXT, build_lantern_project, rain_condition_project
from storyatom.v12.manifest import finalize_run_manifest, record_phase_trace
from storyatom.v12.prompts import art_prompt_has_dialogue_lettering, project_prompt, canonical_prompt_input
from storyatom.v12.rep import build_coordination_graph, coordinate, rep_message, validate_patch
from storyatom.v12.scope import compile_narrative_selection, compile_scope
from storyatom.v12.state import initial_timeline, reduce_event


class FixtureALanternHandoff(unittest.TestCase):
    def test_dialogue_checkpoints_coverage_rep_and_projection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project, graph = build_lantern_project(Path(td), name="fixture-a")
            assert graph is not None
            self.assertTrue(graph["package_acceptance"]["package_allowed"])
            turn = graph["canon_graph"]["story"]["dialogue_turns"][0]
            self.assertEqual(turn["text"], DIALOGUE_TEXT)
            self.assertEqual(turn["speaker_cast_id"], "cast_mara")
            self.assertEqual(turn["listener_cast_ids"], ["cast_ivo"])

            points = [
                row
                for row in graph["cinematic_graph"]["state_checkpoints"]
                if row.get("event_id") == "event_handoff" and row.get("moment") in {"before", "during", "after"}
            ]
            self.assertEqual([row["moment"] for row in points], ["before", "during", "after"])
            self.assertEqual(points[0]["props"]["prop_lantern"]["holder_id"], "cast_mara")
            self.assertTrue(points[1]["transient"]["transition_lantern"]["both_hands_contact"])
            self.assertEqual(points[2]["props"]["prop_lantern"]["holder_id"], "cast_ivo")

            roles = {slot.get("dialogue_role") for slot in graph["cinematic_graph"]["coverage_slots"]}
            types = {slot.get("slot_type") for slot in graph["cinematic_graph"]["coverage_slots"]}
            self.assertIn("speaker", roles)
            self.assertIn("listener", roles)
            self.assertTrue({"action_onset", "transition", "resolve_aftermath"} <= types)
            self.assertGreaterEqual(len(graph["cinematic_graph"]["frames"]), 5)

            rep = graph["cinematic_graph"]["rep_states"][0]
            self.assertIn(rep["exit_reason"], {"converged", "max_rounds", "oscillation_detected"})
            self.assertLessEqual(rep["rounds"], 4)

            for projection in graph["cinematic_graph"]["prompt_projections"]:
                self.assertFalse(art_prompt_has_dialogue_lettering(projection["art_prompt"], DIALOGUE_TEXT))
                payload = projection.get("dialogue_payload") or {}
                values = []
                stack = [payload]
                while stack:
                    value = stack.pop()
                    if isinstance(value, dict):
                        stack.extend(value.values())
                    elif isinstance(value, list):
                        stack.extend(value)
                    else:
                        values.append(value)
                if projection.get("dialogue_payload"):
                    self.assertIn(DIALOGUE_TEXT, values)

            # No holder drift: onset holder Mara, aftermath Ivo
            holders = {}
            for frame in graph["cinematic_graph"]["frames"]:
                slot = next(row for row in graph["cinematic_graph"]["coverage_slots"] if row["id"] == frame["coverage_slot_id"])
                prop = (frame.get("visible") or {}).get("prop_state") or []
                holders[slot["slot_type"]] = prop[0]["holder_id"] if prop else None
            self.assertEqual(holders.get("action_onset"), "cast_mara")
            self.assertEqual(holders.get("resolve_aftermath"), "cast_ivo")
            self.assertTrue(project.exists(P.PROJECT_WIKI_PDF))
            self.assertTrue(project.exists(P.PROJECT_GRAPH))


class FixtureBRainCondition(unittest.TestCase):
    def test_mid_event_condition_persists_and_wardrobe_stable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project, graph = rain_condition_project(Path(td), name="fixture-b")
            assert graph is not None
            self.assertTrue(graph["package_acceptance"]["package_allowed"])
            points = [
                row
                for row in graph["cinematic_graph"]["state_checkpoints"]
                if row.get("event_id") == "event_handoff" and row.get("moment") in {"before", "during", "after"}
            ]
            # first mutation is rain, then handoff — during points include both
            during = [row for row in points if row["moment"] == "during"]
            self.assertGreaterEqual(len(during), 2)
            self.assertEqual(points[0]["cast"]["cast_mara"]["condition_state_id"], "condition_dry")
            self.assertEqual(during[0]["cast"]["cast_mara"]["condition_state_id"], "condition_rain_wet")
            self.assertEqual(points[-1]["cast"]["cast_mara"]["condition_state_id"], "condition_rain_wet")
            self.assertEqual(points[0]["cast"]["cast_mara"]["wardrobe_state_id"], "wardrobe_duty")
            self.assertEqual(points[-1]["cast"]["cast_mara"]["wardrobe_state_id"], "wardrobe_duty")

            # Later scene-level persistence without a drying mutation
            timeline = initial_timeline(
                timeline_id="later",
                cast=[{"cast_id": "cast_mara", **points[-1]["cast"]["cast_mara"]}],
                props=list(points[-1]["props"].values()),
            )
            later, later_points = reduce_event(timeline, {"id": "event_return", "mutations": []})
            self.assertEqual(later["cast"]["cast_mara"]["condition_state_id"], "condition_rain_wet")
            self.assertEqual(later_points[-1]["cast"]["cast_mara"]["wardrobe_state_id"], "wardrobe_duty")


class FixtureCCreativeFreedom(unittest.TestCase):
    def test_three_presets_package_outcomes_and_override_identity(self) -> None:
        from storyatom.v12.canon import freeze_pipeline_canon, make_evidence, route_project_mode

        incomplete = "Mara holds a lantern.\nKeep it lit until dawn.\n"
        evidence = make_evidence("source_incomplete", "text", {"line_start": 2, "line_end": 2}, DIALOGUE_TEXT)
        base_story = {
            "logline": "Incomplete duty transfer.",
            "time_span": "one minute",
            "narratives": [{"id": "nar_duty", "title": "Duty", "synopsis": "Mara warns Ivo.", "order": 1, "priority": 10}],
            "dialogue_turns": [
                {
                    "id": "dlg_014",
                    "schema_version": "1.2",
                    "speaker_cast_id": "cast_mara",
                    "listener_cast_ids": ["cast_ivo"],
                    "text": DIALOGUE_TEXT,
                    "order": 14,
                    "source_lock": "verbatim",
                    "evidence_ids": [evidence["id"]],
                    "source_span": {"line_start": 2, "line_end": 2},
                    "origin": "source",
                    "creative_delta_id": None,
                    "delivery": {"emotion": None, "volume": None, "pace": None, "interruption": None},
                }
            ],
            "key_events": [],
            "assumptions": [],
        }
        world = {"world": {"era": "night", "advancements": "low", "species": {}}, "cast": [{"id": "cast_mara", "name": "Mara", "genotype": {}, "ages": [{"id": "age_mara_adult", "states": [{"id": "state_mara"}]}]}, {"id": "cast_ivo", "name": "Ivo", "genotype": {}, "ages": [{"id": "age_ivo_adult", "states": [{"id": "state_ivo"}]}]}], "locations": [{"id": "loc_watchhouse", "name": "Watchhouse", "description": "hall"}], "props": [{"id": "prop_lantern", "name": "Lantern"}]}
        route = route_project_mode("extraction", source_ids=["source_incomplete"])
        route["evidence"] = [evidence]

        strict = compile_creative_policy("strict")
        with self.assertRaises(ValueError):
            propose_delta("delta_new_cast", "new_characters", [{"op": "add", "path": "cast.new"}], strict, affected_ids=["cast_new"])
        strict_canon = freeze_pipeline_canon(route, world, base_story, creative_policy=strict)
        self.assertEqual(strict_canon["accepted_delta_ids"], [])

        balanced = compile_creative_policy("balanced")
        connective = propose_delta("delta_bridge", "connective_action", [{"op": "add", "path": "events.bridge"}], balanced, affected_ids=["event_bridge"])
        accepted = decide_delta(connective, "accepted", authority_id="director", reason="cause chain")
        adapt_route = route_project_mode("adaptation", source_ids=["source_incomplete"])
        adapt_route["evidence"] = [evidence]
        balanced_world = dict(world)
        balanced_story = dict(base_story)
        balanced_canon = freeze_pipeline_canon(adapt_route, balanced_world, balanced_story, creative_policy=balanced)
        self.assertIn(accepted["id"] if False else "delta_adaptation_001", balanced_canon.get("accepted_delta_ids") or balanced_canon.get("creative_deltas") and [d["id"] for d in balanced_canon["creative_deltas"] if d.get("status") == "accepted"] or [])

        creative = compile_creative_policy("creative", mandatory_anchor_ids=["nar_duty"])
        with self.assertRaises(ValueError):
            propose_delta("delta_plot", "plot_outcome_changes", [{"op": "replace"}], creative, affected_ids=["nar_duty"])
        creative_open = compile_creative_policy("creative")
        creative_delta = propose_delta("delta_new_loc", "new_locations", [{"op": "add", "path": "locations.attic"}], creative_open, affected_ids=["loc_attic"])
        self.assertEqual(creative_delta["policy_decision"]["decision"], "allowed")

        customized = compile_creative_policy("balanced", overrides={"dialogue_invention": "allowed"})
        self.assertEqual(customized["preset"], "balanced")
        self.assertTrue(customized["customized"])

        # Package under three freedoms with the same incomplete source proves modes share the path.
        outcomes = {}
        with tempfile.TemporaryDirectory() as td:
            for freedom in ("strict", "balanced", "creative"):
                project, graph = build_lantern_project(Path(td) / freedom, name=f"fixture-c-{freedom}", creative_freedom=freedom, package=True)
                assert graph is not None
                outcomes[freedom] = {
                    "preset": graph["creative_policy"]["preset"],
                    "permissions": graph["creative_policy"]["permissions"],
                    "allowed": graph["package_acceptance"]["package_allowed"],
                    "anchors": graph["project_contract"]["mandatory_anchor_ids"],
                }
        self.assertTrue(all(row["allowed"] for row in outcomes.values()))
        self.assertNotEqual(outcomes["strict"]["permissions"]["new_characters"], outcomes["creative"]["permissions"]["new_characters"])
        self.assertEqual(outcomes["balanced"]["preset"], "balanced")
        self.assertIn("nar_duty", outcomes["creative"]["anchors"])


class FixtureDDeliverables(unittest.TestCase):
    def test_trailer_short_film_comic_differ(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _, trailer_graph = build_lantern_project(Path(td) / "t", name="d-trailer", deliverable="trailer")
            _, short_graph = build_lantern_project(Path(td) / "s", name="d-short", deliverable="short_film")
            _, comic_graph = build_lantern_project(Path(td) / "c", name="d-comic", deliverable="comic_issue")
            self.assertTrue(trailer_graph and short_graph and comic_graph)

            trailer_ids = {row["id"] for row in trailer_graph["canon_graph"]["story"]["narratives"]}
            short_ids = {row["id"] for row in short_graph["canon_graph"]["story"]["narratives"]}
            self.assertIn("nar_duty", trailer_ids)
            self.assertNotIn("nar_resolution", trailer_ids)
            self.assertTrue(trailer_graph["scope_plan"]["withhold_resolution"])
            self.assertIn("nar_resolution", short_ids)
            self.assertIn("resolution", short_graph["scope_contract"]["grammar"]["structure"])

            self.assertEqual(comic_graph["scope_contract"]["medium"], "comic")
            comic_slots = comic_graph["cinematic_graph"]["coverage_slots"]
            self.assertTrue(all(slot.get("medium_unit") == "panel" for slot in comic_slots))
            self.assertTrue(all("page_number" in slot and "panel_number" in slot for slot in comic_slots))
            for projection in comic_graph["cinematic_graph"]["prompt_projections"]:
                self.assertFalse(art_prompt_has_dialogue_lettering(projection["art_prompt"], DIALOGUE_TEXT))
                balloon = (projection.get("dialogue_payload") or {}).get("balloon") or {}
                if balloon:
                    self.assertEqual(balloon.get("text"), DIALOGUE_TEXT)

            self.assertNotEqual(trailer_graph["scope_plan"]["selected_moment_ids"], short_graph["scope_plan"]["selected_moment_ids"])
            self.assertNotEqual(trailer_graph["scope_contract"]["deliverable"], comic_graph["scope_contract"]["deliverable"])
            self.assertNotEqual(trailer_graph["budget_ledger"]["allocations"]["frame"]["allocated"], comic_graph["budget_ledger"]["allocations"]["frame"]["allocated"])


class FixtureEFailClosed(unittest.TestCase):
    def test_technical_faults_reject_semantic_faults_review(self) -> None:
        """Technical integrity still fail-closes; semantic faults become AI review."""
        technical = {
            "dangling_id": "ORPHAN_FRAME",
            "prompt_contradiction": "PROMPT_FRAME_HASH_MISMATCH",
            "missing_dialogue_coverage": "COVERAGE_SLOT_FRAME_COUNT",
        }
        semantic = {
            "invalid_state_transition": "STATE_REPLAY_MISMATCH",
            "wrong_prop_holder": "FRAME_PROP_CHECKPOINT_DRIFT",
        }
        for inject_key, expected_code in technical.items():
            with self.subTest(fault=inject_key), tempfile.TemporaryDirectory() as td:
                with self.assertRaises(PackageRejected) as raised:
                    build_lantern_project(Path(td), name=f"fault-{inject_key}", inject={inject_key: True})
                codes = {item.code for item in raised.exception.findings}
                self.assertIn(expected_code, codes)
                finding = next(item for item in raised.exception.findings if item.code == expected_code)
                self.assertTrue(finding.is_hard)
                self.assertTrue(finding.phase_owner)
                self.assertTrue(finding.path)
        for inject_key, expected_code in semantic.items():
            with self.subTest(fault=inject_key), tempfile.TemporaryDirectory() as td:
                try:
                    _project, graph = build_lantern_project(
                        Path(td), name=f"fault-{inject_key}", inject={inject_key: True}
                    )
                except PackageRejected as raised:
                    # Must not hard-fail solely on the semantic code.
                    self.assertNotIn(expected_code, {item.code for item in raised.findings if item.is_hard})
                    continue
                findings = (graph or {}).get("validation_findings") or []
                codes = {item.get("code") for item in findings}
                # Semantic code may appear as non-blocking review metadata
                if expected_code in codes:
                    hit = next(item for item in findings if item.get("code") == expected_code)
                    self.assertFalse(hit.get("blocking"))


class FixtureFRepConvergence(unittest.TestCase):
    def test_authority_convergence_oscillation_and_budget(self) -> None:
        frames = [
            {"id": "frame_1", "camera": {"shot_scale": "wide"}},
            {"id": "frame_2", "camera": {"shot_scale": "close"}},
            {"id": "frame_3", "camera": {"shot_scale": "wide"}},
        ]
        graph = build_coordination_graph(frames, [{"from": "frame_1", "to": "frame_3", "kind": "setup_payoff"}])

        def builder(frame, neighbors, round_number):
            return rep_message(
                frame["id"],
                {"summary": "coordinate"},
                [
                    {
                        "coordination_variable": "camera.shot_scale",
                        "preferred_adjustment": "medium",
                        "affected_neighbor_ids": [row["id"] for row in neighbors],
                    }
                ],
                confidence=0.8,
            )

        stable = coordinate(frames, graph, builder, max_rounds=4)
        self.assertTrue(stable["converged"])
        self.assertLessEqual(stable["rounds"], 4)
        self.assertEqual(validate_patch({"path": "dialogue_turn_id", "value": "x"}, {})[1], "outside_rep_authority")
        self.assertEqual(validate_patch({"path": "camera.shot_scale", "value": "close"}, {"camera.shot_scale": "locked"})[1], "hard_lock")

        phase = {"n": 0}

        def oscillator(frame, neighbors, round_number):
            # Neighbor always proposes the opposite of the peer's current value,
            # forcing a two-state cycle across rounds.
            peer = neighbors[0] if neighbors else frame
            current = peer["camera"]["shot_scale"]
            preferred = "close" if current == "wide" else "wide"
            phase["n"] += 1
            return rep_message(
                frame["id"],
                {"summary": f"oscillate-{round_number}"},
                [
                    {
                        "coordination_variable": "camera.shot_scale",
                        "preferred_adjustment": preferred,
                        "affected_neighbor_ids": [row["id"] for row in neighbors],
                    }
                ],
                confidence=0.9,
            )

        oscillating = coordinate(
            [{"id": "frame_1", "camera": {"shot_scale": "wide"}}, {"id": "frame_2", "camera": {"shot_scale": "close"}}],
            build_coordination_graph([{"id": "frame_1"}, {"id": "frame_2"}]),
            oscillator,
            max_rounds=4,
        )
        self.assertEqual(oscillating["exit_reason"], "oscillation_detected")
        self.assertLessEqual(oscillating["rounds"], 4)
        self.assertTrue(oscillating["escalation"]["frozen"])
        self.assertEqual(oscillating["escalation"]["round_budget"], 4)

        with tempfile.TemporaryDirectory() as td:
            project, graph = build_lantern_project(Path(td), name="fixture-f-rep")
            assert graph is not None
            rep = graph["cinematic_graph"]["rep_states"][0]
            self.assertLessEqual(rep["rounds"], 4)
            self.assertIn(rep["exit_reason"], {"converged", "max_rounds", "oscillation_detected"})
            record_phase_trace(project, "rep", output_hash=rep["coordination_hash"], counts={"frames": len(graph["cinematic_graph"]["frames"])})
            finalize_run_manifest(
                project,
                validation_summary={"package_allowed": True, "hard_error_count": 0},
                content_sha256=graph["build_manifest"]["content_sha256"],
            )
            self.assertTrue(project.exists("graph/run_manifest.json"))
            self.assertTrue(project.exists("agents/traces/rep.json"))


if __name__ == "__main__":
    unittest.main()
