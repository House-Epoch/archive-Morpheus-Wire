"""Executable roster invariants for the current Story Atom pipeline."""
from __future__ import annotations

import unittest

from storyatom.canon import NAMESPACES, TAG_VOCABULARY
from storyatom.policy import SCOPE_KEYS, resolve_policy
from storyatom.waves.spec import (
    AGENTS,
    CHAINED_HANDOFFS,
    CHUNK_HANDOFFS,
    DEEPSEEK_WAVES,
    FANOUT_NONE,
    FANOUT_PER_CHUNK,
    FANOUT_PER_ENTITY,
    FANOUT_ROSTER_THEN_EACH,
    FANOUT_SHAPES,
    FRAME_WAVE,
    GATED_WAVE,
    HANDOFF_BOUNDARY_FRAME,
    HANDOFF_NONE,
    IMAGE_WAVES,
    NODES,
    PATCHES,
    PATCH_FIELDS,
    ROSTER_PLAN,
    ROSTER_SHAPES,
    SCOPE,
    SCOPE_SHARED_WAVES,
    SOURCE,
    WAVE_ORDER,
    agents_at,
    agents_for,
    fanout_over_for,
    owner_of_namespace,
    patch_targets_for,
    picture_wave_for,
)

GATED_AGENT = "dlgx_agent"
WAVE_7 = ("blocking_agent", "atmosphere_agent", "sfx_agent")


class TableShapeTests(unittest.TestCase):
    def test_roster_has_unique_names_and_expected_alignment_agents(self) -> None:
        self.assertEqual(len(AGENTS), 33)
        self.assertEqual(len(AGENTS), len(set(AGENTS)))
        self.assertIn("body_roster_agent", AGENTS)
        self.assertIn("presence_agent", AGENTS)
        self.assertNotIn("state_tracker_agent", AGENTS)
        self.assertIn("package_agent", AGENTS)
        self.assertIn("video_prompt_agent", AGENTS)

    def test_every_agent_uses_valid_protocol_vocabulary(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertIn(spec.wave, WAVE_ORDER)
                self.assertIn(spec.wave, TAG_VOCABULARY["wave"])
                self.assertIn(spec.kind, TAG_VOCABULARY["kind"])
                self.assertIn(spec.fanout, FANOUT_SHAPES)
                self.assertIn(spec.emits, (NODES, PATCHES))
                self.assertIn(spec.chunk_handoff, CHUNK_HANDOFFS)

    def test_every_pipeline_wave_has_a_declared_stage(self) -> None:
        for wave in WAVE_ORDER:
            with self.subTest(wave=wave):
                self.assertTrue(agents_at(wave))

    def test_package_agent_is_mechanical_and_not_llm_dispatched(self) -> None:
        self.assertEqual([spec.name for spec in agents_at("8")], ["package_agent"])
        self.assertEqual(agents_for("8", resolve_policy(None, "comic")), [])

    def test_assistant_is_outside_wave_roster(self) -> None:
        self.assertNotIn("assistant_agent", AGENTS)


class NamespaceOwnershipTests(unittest.TestCase):
    def test_no_two_agents_mint_same_namespace(self) -> None:
        claimed: dict[str, str] = {}
        for name, spec in AGENTS.items():
            for prefix in spec.namespaces:
                self.assertNotIn(prefix, claimed, f"{prefix} minted by {claimed.get(prefix)} and {name}")
                claimed[prefix] = name

    def test_every_agent_namespace_exists_in_canon(self) -> None:
        for name, spec in AGENTS.items():
            for prefix in spec.namespaces:
                with self.subTest(agent=name, prefix=prefix):
                    self.assertIn(prefix, NAMESPACES)

    def test_canon_and_machine_roster_agree_on_owner_and_wave(self) -> None:
        for prefix, namespace in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                owners = [name for name, spec in AGENTS.items() if prefix in spec.namespaces]
                self.assertEqual(owners, [namespace.agent])
                self.assertEqual(owner_of_namespace(prefix), namespace.agent)
                self.assertEqual(AGENTS[namespace.agent].wave, namespace.wave)

    def test_body_identity_is_early_and_singular(self) -> None:
        self.assertEqual(owner_of_namespace("xtr_"), "body_roster_agent")
        self.assertEqual(owner_of_namespace("crd_"), "body_roster_agent")
        self.assertEqual(AGENTS["body_roster_agent"].wave, "2")
        self.assertEqual(set(AGENTS["body_roster_agent"].namespaces), {"xtr_", "crd_"})

    def test_presence_mints_nothing(self) -> None:
        presence = AGENTS["presence_agent"]
        self.assertEqual(presence.namespaces, ())
        self.assertEqual(presence.emits, PATCHES)
        self.assertEqual(presence.patch_fields, ("applies",))

    def test_load_bearing_entries_are_known_inputs(self) -> None:
        for name, spec in AGENTS.items():
            for entry in spec.load_bearing:
                with self.subTest(agent=name, input=entry):
                    self.assertTrue(entry in (SOURCE, SCOPE) or entry in NAMESPACES)

    def test_no_namespace_minter_reads_its_own_output(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertFalse(set(spec.namespaces) & set(spec.load_bearing))


class CausalOrderTests(unittest.TestCase):
    def test_prechrono_siblings_run_after_dialogue_and_before_chrono(self) -> None:
        self.assertLess(WAVE_ORDER.index("2.5"), WAVE_ORDER.index("2.7"))
        self.assertLess(WAVE_ORDER.index("2.7"), WAVE_ORDER.index("3"))
        thematic = AGENTS["thematic_agent"]
        choreography = AGENTS["choreography_agent"]
        self.assertEqual(thematic.wave, choreography.wave)
        self.assertNotIn("cho_", thematic.load_bearing)
        self.assertNotIn("thm_", choreography.load_bearing)
        self.assertNotIn("chr_", choreography.load_bearing)

    def test_chrono_consumes_semantic_and_physical_maps(self) -> None:
        chrono = AGENTS["chrono_agent"]
        self.assertTrue({"nar_", "ke_", "cfl_", "thm_", "cho_"}.issubset(chrono.load_bearing))
        self.assertEqual(set(chrono.namespaces), {"chr_", "lane_"})

    def test_arc_is_real_stage_between_chrono_and_movement(self) -> None:
        self.assertEqual(AGENTS["arc_agent"].wave, "3.4")
        self.assertEqual(NAMESPACES["arc_"].wave, "3.4")
        self.assertLess(WAVE_ORDER.index("3"), WAVE_ORDER.index("3.4"))
        self.assertLess(WAVE_ORDER.index("3.4"), WAVE_ORDER.index("3.5"))
        self.assertIn("arc_", AGENTS["movement_action_agent"].load_bearing)

    def test_movement_does_not_reread_choreography(self) -> None:
        movement = AGENTS["movement_action_agent"]
        self.assertNotIn("cho_", movement.load_bearing)
        self.assertIn("chr_", movement.load_bearing)
        self.assertIn("arc_", movement.load_bearing)


class ModelTierTests(unittest.TestCase):
    def test_only_waves_five_and_six_use_deepseek(self) -> None:
        self.assertEqual(DEEPSEEK_WAVES, ("5", "6"))
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                expected = "deepseek-v4" if spec.wave in DEEPSEEK_WAVES else "grok-4.3"
                self.assertEqual(spec.model, expected)

    def test_deepseek_agents_are_beat_panel_frame(self) -> None:
        cheap = {name for name, spec in AGENTS.items() if spec.model == "deepseek-v4"}
        self.assertEqual(cheap, {"beat_agent", "panel_agent", "frame_agent"})

    def test_authored_dialogue_is_strong_model(self) -> None:
        self.assertEqual(AGENTS[GATED_AGENT].model, "grok-4.3")
        self.assertNotIn(GATED_WAVE, DEEPSEEK_WAVES)


class VisionTests(unittest.TestCase):
    def test_images_are_read_only_at_waves_one_and_two(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertEqual(spec.reads_images, spec.wave in IMAGE_WAVES)


class ScopeSensitivityTests(unittest.TestCase):
    def test_nothing_before_chrono_branches(self) -> None:
        for wave in ("1", "2", "2.5", "2.7"):
            for spec in agents_at(wave):
                with self.subTest(agent=spec.name):
                    self.assertFalse(spec.scope_sensitive)

    def test_chrono_is_only_scope_sensitive_wave_three_agent(self) -> None:
        sensitive = {spec.name for spec in agents_at("3") if spec.scope_sensitive}
        self.assertEqual(sensitive, {"chrono_agent"})

    def test_postchrono_authored_tail_is_scope_sensitive(self) -> None:
        for wave in ("3.2", "3.4", "3.5", "4", "5", "6", "7", "9"):
            for spec in agents_at(wave):
                if spec.name == "package_agent":
                    continue
                with self.subTest(agent=spec.name):
                    self.assertTrue(spec.scope_sensitive or spec.name == GATED_AGENT)

    def test_shared_front_half_includes_prechrono_maps(self) -> None:
        for wave in ("1", "2", "2.5", "2.7"):
            self.assertIn(wave, SCOPE_SHARED_WAVES)


class PatchAuthorityTests(unittest.TestCase):
    def test_wave_seven_is_exactly_three_picture_lenses(self) -> None:
        self.assertEqual([spec.name for spec in agents_at("7")], list(WAVE_7))
        seen: dict[str, str] = {}
        for name in WAVE_7:
            spec = AGENTS[name]
            self.assertEqual(spec.emits, PATCHES)
            self.assertEqual(spec.namespaces, ())
            self.assertEqual(spec.fanout, FANOUT_PER_CHUNK)
            for field in spec.patch_fields:
                self.assertNotIn(field, seen)
                seen[field] = name
        self.assertEqual(seen, {
            "position": "blocking_agent",
            "bearing": "blocking_agent",
            "light": "atmosphere_agent",
            "weather": "atmosphere_agent",
            "sound": "sfx_agent",
        })
        self.assertEqual(set(PATCH_FIELDS), set(seen))

    def test_presence_is_only_nonrender_semantic_patcher(self) -> None:
        patchers = {name for name, spec in AGENTS.items() if spec.emits == PATCHES}
        self.assertEqual(patchers, set(WAVE_7) | {"presence_agent", "video_prompt_agent"})
        self.assertEqual(AGENTS["presence_agent"].wave, "3.5")
        self.assertEqual(AGENTS["presence_agent"].patch_fields, ("applies",))

    def test_video_is_terminal_patcher(self) -> None:
        video = AGENTS["video_prompt_agent"]
        self.assertEqual(video.wave, "9")
        self.assertEqual(video.emits, PATCHES)
        self.assertEqual(video.namespaces, ())
        self.assertTrue({"frame_", "mov_", "arc_", "cast_", "age_"}.issubset(video.load_bearing))
        self.assertNotIn("cho_", video.load_bearing)

    def test_no_chained_wave_seven_agent_remains(self) -> None:
        self.assertEqual({name for name, spec in AGENTS.items() if spec.runs_chained}, set())
        self.assertEqual(AGENTS["blocking_agent"].chunk_handoff, HANDOFF_BOUNDARY_FRAME)
        self.assertNotIn(HANDOFF_BOUNDARY_FRAME, CHAINED_HANDOFFS)


class FanoutTests(unittest.TestCase):
    def test_declared_entity_fanouts(self) -> None:
        expected = {
            "location_agent": "loc_",
            "arc_agent": "cast_",
            "movement_action_agent": "chr_",
            "beat_agent": "scene_",
            "panel_agent": "page_",
        }
        for name, prefix in expected.items():
            with self.subTest(agent=name):
                self.assertEqual(AGENTS[name].fanout_over, prefix)

    def test_every_non_none_fanout_has_declared_unit(self) -> None:
        policy = resolve_policy(None, "full-feature")
        for name, spec in AGENTS.items():
            if spec.fanout == FANOUT_NONE:
                continue
            with self.subTest(agent=name):
                self.assertTrue(fanout_over_for(spec, policy) is not None or spec.roster_unit is not None)

    def test_fanout_vocab_has_no_continuation_loop(self) -> None:
        self.assertEqual(FANOUT_SHAPES, (
            FANOUT_NONE, FANOUT_ROSTER_THEN_EACH, FANOUT_PER_ENTITY, FANOUT_PER_CHUNK,
        ))
        self.assertNotIn("continuations", FANOUT_SHAPES)

    def test_frame_and_wave_seven_share_scope_container(self) -> None:
        expected = {
            "full-feature": "scene_",
            "feature-length": "scene_",
            "short-film": "scene_",
            "trailer": "cut_",
        }
        for scope, prefix in expected.items():
            policy = resolve_policy(None, scope)
            frame_specs = agents_for(FRAME_WAVE, policy)
            self.assertEqual(len(frame_specs), 1)
            self.assertEqual(frame_specs[0].fanout_over, prefix)
            for spec in agents_for("7", policy):
                self.assertEqual(spec.fanout_over, prefix)

    def test_comic_uses_panel_as_picture_unit(self) -> None:
        policy = resolve_policy(None, "comic")
        self.assertEqual(agents_for("6", policy), [])
        self.assertEqual(picture_wave_for(policy), "5")
        self.assertEqual(patch_targets_for(policy), ("panel_",))
        self.assertEqual([spec.name for spec in agents_for("5", policy)], ["panel_agent"])


class FreedomGateTests(unittest.TestCase):
    def test_only_dlgx_is_freedom_gated(self) -> None:
        gated = {name for name, spec in AGENTS.items() if spec.freedom_gated}
        self.assertEqual(gated, {GATED_AGENT})

    def test_strict_skips_dlgx(self) -> None:
        policy = resolve_policy("strict", "full-feature")
        self.assertEqual(agents_for(GATED_WAVE, policy), [])


if __name__ == "__main__":
    unittest.main()
