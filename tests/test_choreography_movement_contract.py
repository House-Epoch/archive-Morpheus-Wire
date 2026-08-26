"""Binding architecture checks for choreography/movement split."""
import unittest
from storyatom.waves.spec import AGENTS, WAVE_ORDER

class ChoreographyMovementContractTests(unittest.TestCase):
    def test_prechrono_readings_are_independent_siblings(self):
        thematic=AGENTS["thematic_agent"]
        cho=AGENTS["choreography_agent"]
        self.assertEqual(thematic.wave,"2.7")
        self.assertEqual(cho.wave,"2.7")
        self.assertNotIn("cho_",thematic.load_bearing)
        for prefix in ("nar_","ke_","cfl_","thm_"):
            self.assertNotIn(prefix,cho.load_bearing)
        self.assertNotIn("chr_",cho.load_bearing)

    def test_chrono_consumes_both_preindex_readings(self):
        load=AGENTS["chrono_agent"].load_bearing
        for prefix in ("nar_","ke_","cfl_","thm_","cho_"):
            self.assertIn(prefix,load)

    def test_arc_is_a_real_stage_before_movement(self):
        self.assertEqual(AGENTS["arc_agent"].wave,"3.4")
        self.assertEqual(AGENTS["movement_action_agent"].wave,"3.5")
        self.assertLess(WAVE_ORDER.index("3.4"),WAVE_ORDER.index("3.5"))
        self.assertIn("arc_",AGENTS["movement_action_agent"].load_bearing)

    def test_movement_is_direct_grounding_for_render_consumers(self):
        for name in ("frame_agent","panel_agent","sfx_agent","clip_planner_agent"):
            self.assertIn("mov_",AGENTS[name].load_bearing,name)

    def test_choreography_is_not_direct_picture_blocking_authority(self):
        for name in ("frame_agent","panel_agent","clip_planner_agent"):
            self.assertNotIn("cho_",AGENTS[name].load_bearing,name)

    def test_picture_and_video_character_context_remains_available(self):
        for name in ("frame_agent","panel_agent","clip_planner_agent"):
            self.assertIn("arc_",AGENTS[name].load_bearing,name)

    def test_video_preserves_prior_contracts(self):
        load=AGENTS["clip_planner_agent"].load_bearing
        for prefix in ("age_","arc_","mov_","xtr_","crd_"):
            self.assertIn(prefix,load)

if __name__ == "__main__":
    unittest.main()
