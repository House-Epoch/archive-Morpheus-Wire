"""Executable roster invariants for the aligned Story Atom pipeline."""
from __future__ import annotations

import unittest

from storyatom.canon import NAMESPACES, TAG_VOCABULARY
from storyatom.policy import SCOPE_KEYS, resolve_policy
from storyatom.waves.spec import (
    AGENTS, CHAINED_HANDOFFS, CHUNK_HANDOFFS, DEEPSEEK_WAVES,
    FANOUT_NONE, FANOUT_PER_CHUNK, FANOUT_PER_ENTITY,
    FANOUT_SHAPES, FRAME_WAVE, GATED_WAVE, HANDOFF_BOUNDARY_FRAME,
    HANDOFF_EXIT_STATE, HANDOFF_HOLDS, IMAGE_WAVES,
    NODES, PATCHES, PATCH_FIELDS, ROSTER_PLAN, ROSTER_SHAPES, SCOPE,
    PACKAGE_AUTHOR, PACKAGE_NAMESPACES, PACKAGE_WAVE, SCOPE_SHARED_WAVES, SOURCE,
    VIDEO_AGENT_NAMES, VIDEO_WAVES, WAVE_ORDER,
    agents_at, agents_for, fanout_over_for, owner_of_namespace, patch_targets_for,
    picture_wave_for,
)

GATED_AGENT = "dlgx_agent"
WAVE_7 = ("blocking_agent", "atmosphere_agent", "sfx_agent")


class TableShapeTests(unittest.TestCase):
    def test_morpheus_profile_excludes_viewer_but_global_roster_keeps_it(self) -> None:
        standalone = resolve_policy("balanced", "feature-length")
        morpheus = resolve_policy("balanced", "feature-length", consumer="morpheus")

        self.assertIn("viewer_agent", [spec.name for spec in agents_for("3.5", standalone)])
        self.assertNotIn("viewer_agent", [spec.name for spec in agents_for("3.5", morpheus)])
        self.assertIn("movement_action_agent", [spec.name for spec in agents_for("3.5", morpheus)])
        self.assertIn("states_agent", [spec.name for spec in agents_for("3.5", morpheus)])
        self.assertIn("presence_agent", [spec.name for spec in agents_for("3.5", morpheus)])

    def test_roster_rows_have_unique_names(self) -> None:
        rows = [spec.name for wave in WAVE_ORDER for spec in agents_at(wave)]
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual(set(rows), set(AGENTS))
        self.assertIn("body_roster_agent", rows)
        self.assertNotIn("state_tracker_agent", rows)

    def test_every_agent_uses_valid_protocol_vocabulary(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertIn(spec.wave, WAVE_ORDER)
                if spec.emits == NODES:
                    self.assertIn(spec.wave, TAG_VOCABULARY["wave"])
                else:
                    self.assertTrue(
                        spec.wave in TAG_VOCABULARY["wave"] or spec.wave in VIDEO_WAVES,
                        spec.wave,
                    )
                self.assertIn(spec.kind, TAG_VOCABULARY["kind"])
                self.assertIn(spec.fanout, FANOUT_SHAPES)
                self.assertIn(spec.emits, (NODES, PATCHES))
                self.assertIn(spec.chunk_handoff, CHUNK_HANDOFFS)

    def test_every_pipeline_wave_has_a_declared_stage(self) -> None:
        # Wave 11 stays in WAVE_ORDER (the consumer still passes
        # `--waves 9 10 11`) but dispatches nobody now that the performance
        # agent authors both video fields at wave 10 — the same shape as
        # wave 8, the package wave.
        for wave in WAVE_ORDER:
            if wave in (PACKAGE_WAVE, VIDEO_WAVES[-1]):
                self.assertEqual(agents_at(wave), [])
                continue
            self.assertTrue(agents_at(wave), wave)

    def test_wave_eight_has_no_agent(self) -> None:
        self.assertEqual(agents_at("8"), [])
        self.assertNotIn("package_agent", AGENTS)
        self.assertEqual(PACKAGE_AUTHOR, "assemble")
        for scope in SCOPE_KEYS:
            policy = resolve_policy(None, scope)
            self.assertEqual(agents_for("8", policy), [])


class NamespaceOwnershipTests(unittest.TestCase):
    def test_no_two_rows_mint_same_namespace(self) -> None:
        claimed: dict[str, str] = {}
        for wave in WAVE_ORDER:
            for spec in agents_at(wave):
                for prefix in spec.namespaces:
                    self.assertNotIn(prefix, claimed, f"{prefix} minted by {claimed.get(prefix)} and {spec.name}")
                    claimed[prefix] = spec.name

    def test_canon_and_machine_roster_agree(self) -> None:
        for prefix, namespace in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                owners = [spec.name for wave in WAVE_ORDER for spec in agents_at(wave) if prefix in spec.namespaces]
                if prefix == "spk_":
                    self.assertEqual(owners, [])
                    self.assertEqual(namespace.agent, "speech_tags")
                    continue
                if prefix in PACKAGE_NAMESPACES:
                    self.assertEqual(owners, [])
                    self.assertEqual(namespace.agent, PACKAGE_AUTHOR)
                    self.assertEqual(namespace.wave, PACKAGE_WAVE)
                    self.assertEqual(owner_of_namespace(prefix), PACKAGE_AUTHOR)
                    self.assertNotIn(PACKAGE_AUTHOR, AGENTS)
                    continue
                self.assertEqual(owners, [namespace.agent])
                self.assertEqual(owner_of_namespace(prefix), namespace.agent)
                self.assertEqual(AGENTS[namespace.agent].wave, namespace.wave)

    def test_body_identity_has_real_dependency_stage(self) -> None:
        body = AGENTS["body_roster_agent"]
        self.assertEqual(body.wave, "2.2")
        self.assertEqual(NAMESPACES["xtr_"].wave, "2.2")
        self.assertEqual(NAMESPACES["crd_"].wave, "2.2")
        self.assertIn("cast_", body.load_bearing)
        self.assertLess(WAVE_ORDER.index("0.5"), WAVE_ORDER.index("1"))
        self.assertLess(WAVE_ORDER.index("2"), WAVE_ORDER.index("2.2"))
        self.assertLess(WAVE_ORDER.index("2.2"), WAVE_ORDER.index("2.5"))

    def test_presence_mints_nothing(self) -> None:
        presence = AGENTS["presence_agent"]
        self.assertEqual(presence.namespaces, ())
        self.assertEqual(presence.emits, PATCHES)
        self.assertEqual(presence.patch_fields, ("applies",))

    def test_load_bearing_entries_are_known(self) -> None:
        for name, spec in AGENTS.items():
            for entry in spec.load_bearing:
                with self.subTest(agent=name, input=entry):
                    self.assertTrue(entry in (SOURCE, SCOPE) or entry in NAMESPACES)

    def test_no_minter_reads_own_output(self) -> None:
        for name, spec in AGENTS.items():
            self.assertFalse(set(spec.namespaces) & set(spec.load_bearing), name)


class CausalOrderTests(unittest.TestCase):
    def test_body_roster_precedes_dialogue_and_prechrono_maps(self) -> None:
        self.assertLess(WAVE_ORDER.index("2.2"), WAVE_ORDER.index("2.5"))
        self.assertLess(WAVE_ORDER.index("2.5"), WAVE_ORDER.index("2.7"))
        self.assertIn("xtr_", AGENTS["dialogue_agent"].load_bearing)
        self.assertEqual(AGENTS["dialogue_agent"].fanout, FANOUT_NONE)

    def test_prechrono_siblings_are_independent(self) -> None:
        thematic = AGENTS["thematic_agent"]; choreography = AGENTS["choreography_agent"]
        self.assertEqual(thematic.wave, choreography.wave)
        self.assertNotIn("cho_", thematic.load_bearing)
        self.assertNotIn("thm_", choreography.load_bearing)
        self.assertNotIn("chr_", choreography.load_bearing)
        self.assertTrue({"xtr_", "crd_"}.issubset(choreography.load_bearing))

    def test_chrono_consumes_both_preindex_maps(self) -> None:
        chrono = AGENTS["chrono_agent"]
        self.assertTrue({"nar_", "ke_", "cfl_", "thm_", "cho_", "xtr_", "crd_"}.issubset(chrono.load_bearing))

    def test_arc_is_real_stage_before_movement(self) -> None:
        self.assertEqual(AGENTS["arc_agent"].wave, "3.4")
        self.assertEqual(NAMESPACES["arc_"].wave, "3.4")
        self.assertLess(WAVE_ORDER.index("3"), WAVE_ORDER.index("3.4"))
        self.assertLess(WAVE_ORDER.index("3.4"), WAVE_ORDER.index("3.5"))

    def test_movement_reads_choreography_as_spatial_authority(self) -> None:
        movement = AGENTS["movement_action_agent"]
        self.assertIn("cho_", movement.load_bearing)
        self.assertTrue({"chr_", "arc_", "xtr_", "crd_"}.issubset(movement.load_bearing))


class ModelTierAndVisionTests(unittest.TestCase):
    def test_only_expand_prompt_changes_to_openai_sol_high(self) -> None:
        self.assertEqual(DEEPSEEK_WAVES, ("5", "6"))
        for name, spec in AGENTS.items():
            if name == "expand_prompt_agent":
                self.assertEqual(spec.model, "openai-sol")
                self.assertEqual(spec.reasoning_effort, "high")
            elif name in {"dialogue_agent", "chrono_agent"}:
                self.assertEqual((spec.model, spec.reasoning_effort), ("openai-sol", "medium"))
            elif name == "dlgx_agent":
                self.assertEqual((spec.model, spec.reasoning_effort), ("grok-4.6", "high"))
            else:
                expected = "deepseek-v4" if spec.wave in DEEPSEEK_WAVES else "grok-4.3"
                self.assertEqual(spec.model, expected, name)
                self.assertIsNone(spec.reasoning_effort, name)

    def test_image_reading_is_declared_explicitly(self) -> None:
        self.assertEqual(IMAGE_WAVES, ("1", "2", "2.2"))
        for name, spec in AGENTS.items():
            self.assertEqual(spec.reads_images, spec.wave in IMAGE_WAVES, name)


class ScopeSensitivityTests(unittest.TestCase):
    def test_shared_front_half_includes_body_and_prechrono_maps(self) -> None:
        for wave in ("1", "2", "2.2", "2.5", "2.7"):
            self.assertIn(wave, SCOPE_SHARED_WAVES)
            for spec in agents_at(wave):
                self.assertFalse(spec.scope_sensitive, spec.name)

    def test_chrono_is_only_scope_sensitive_wave_three_agent(self) -> None:
        sensitive = {spec.name for spec in agents_at("3") if spec.scope_sensitive}
        self.assertEqual(sensitive, {"chrono_agent"})

    def test_postchrono_semantic_agents_are_scope_sensitive(self) -> None:
        for wave in ("3.2", "3.4", "3.5", "4", "5", "6", "7", "9", "10", "11"):
            for spec in agents_at(wave):
                self.assertTrue(spec.scope_sensitive, spec.name)


class PatchAuthorityTests(unittest.TestCase):
    def test_wave_seven_picture_fields_are_disjoint(self) -> None:
        seen: dict[str, str] = {}
        self.assertEqual([spec.name for spec in agents_at("7")], list(WAVE_7))
        for name in WAVE_7:
            spec = AGENTS[name]
            self.assertEqual(spec.emits, PATCHES)
            for field in spec.patch_fields:
                self.assertNotIn(field, seen)
                seen[field] = name
        self.assertEqual(seen, {
            "position": "blocking_agent", "bearing": "blocking_agent",
            "living_world": "atmosphere_agent",
            "sound": "sfx_agent",
        })
        self.assertEqual(set(PATCH_FIELDS), set(seen))

    def test_patchers_are_exactly_expected_agents(self) -> None:
        patchers = {spec.name for wave in WAVE_ORDER for spec in agents_at(wave) if spec.emits == PATCHES}
        self.assertEqual(patchers, set(WAVE_7) | {"presence_agent", *VIDEO_AGENT_NAMES})

    def test_video_layers_are_terminal_and_do_not_read_choreo(self) -> None:
        self.assertEqual(WAVE_ORDER[-3:], VIDEO_WAVES)
        # video_acting_agent (wave 10) and video_motion_agent (wave 11) were
        # merged into one video_performance_agent at wave 10, which owns both
        # patch fields. Wave 11 stays declared but dispatches nobody.
        expected = {
            "clip_planner_agent": "9",
            "video_performance_agent": "10",
        }
        for name, wave in expected.items():
            video = AGENTS[name]
            self.assertEqual(video.wave, wave)
            self.assertNotIn("cho_", video.load_bearing)
            self.assertTrue({"frame_", "mov_", "arc_", "cast_", "age_"}.issubset(video.load_bearing))
        self.assertEqual(AGENTS["clip_planner_agent"].patch_fields, ("video_clip_plan_v2",))
        self.assertEqual(
            AGENTS["video_performance_agent"].patch_fields,
            ("video_acting_plan_v2", "video_motion_plan_v2"),
        )

    def test_blocking_chains_on_exit_state(self) -> None:
        self.assertEqual(
            {name for name, spec in AGENTS.items() if spec.runs_chained},
            {"blocking_agent"},
        )
        self.assertEqual(AGENTS["blocking_agent"].chunk_handoff, HANDOFF_EXIT_STATE)
        self.assertEqual(AGENTS["viewer_agent"].chunk_handoff, "none")
        self.assertEqual(AGENTS["viewer_agent"].fanout, FANOUT_NONE)
        self.assertIn(HANDOFF_EXIT_STATE, CHAINED_HANDOFFS)
        self.assertIn(HANDOFF_HOLDS, CHAINED_HANDOFFS)
        self.assertNotIn(HANDOFF_BOUNDARY_FRAME, CHAINED_HANDOFFS)


class FanoutTests(unittest.TestCase):
    def test_declared_entity_fanouts(self) -> None:
        expected = {
            "beat_agent": "scene_",
            "panel_agent": "page_",
        }
        for name, prefix in expected.items():
            self.assertEqual(AGENTS[name].fanout_over, prefix)

    def test_location_arc_and_movement_run_once(self) -> None:
        for name in ("location_agent", "arc_agent", "movement_action_agent"):
            with self.subTest(agent=name):
                spec = AGENTS[name]
                self.assertEqual(spec.fanout, FANOUT_NONE)
                self.assertIsNone(spec.fanout_over)
                self.assertIsNone(spec.roster_emits)

    def test_dlgx_runs_once_over_complete_story(self) -> None:
        dlgx = AGENTS["dlgx_agent"]
        self.assertEqual(dlgx.fanout, FANOUT_NONE)
        self.assertIsNone(dlgx.fanout_over)
        self.assertIsNone(dlgx.roster_emits)
        self.assertIsNone(dlgx.roster_unit)

    def test_non_none_fanout_has_declared_unit(self) -> None:
        policy = resolve_policy(None, "full-feature")
        for name, spec in AGENTS.items():
            if spec.fanout == FANOUT_NONE: continue
            self.assertTrue(fanout_over_for(spec, policy) is not None or spec.roster_unit is not None, name)

    def test_comic_skips_frame_wave_and_patches_panels(self) -> None:
        policy = resolve_policy(None, "comic")
        self.assertEqual(agents_for(FRAME_WAVE, policy), [])
        self.assertEqual(picture_wave_for(policy), "5")
        self.assertEqual(patch_targets_for(policy), ("panel_",))

    def test_frame_and_video_waves_resolve_same_scope_chunk(self) -> None:
        for scope in SCOPE_KEYS:
            policy = resolve_policy(None, scope)
            for wave in ("6", "7", "9", "10", "11"):
                for spec in agents_for(wave, policy):
                    self.assertEqual(spec.fanout_over, policy.scope.wave4_container + "_")


if __name__ == "__main__":
    unittest.main()
