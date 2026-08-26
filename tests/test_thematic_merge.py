"""Contract tests for the merged pre-Chrono Thematic semantic pass."""
from __future__ import annotations
import unittest
from pathlib import Path
from storyatom import canon
from storyatom.context import assembly, registries
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS

SEMANTIC=("nar_","ke_","cfl_","thm_")

class ThematicMergeTests(unittest.TestCase):
    def test_narrative_agent_is_retired(self):
        self.assertNotIn("narrative_agent",AGENTS)
    def test_one_agent_owns_four_distinct_families(self):
        self.assertEqual(AGENTS["thematic_agent"].namespaces,SEMANTIC)
        for p in SEMANTIC:
            self.assertEqual(canon.NAMESPACES[p].agent,"thematic_agent")
            self.assertEqual(canon.NAMESPACES[p].wave,"2.7")
            self.assertEqual(canon.NAMESPACES[p].form,canon.NAMED)
    def test_the_pass_is_after_dialogue_before_chrono(self):
        self.assertLess(assembly.wave_number("2.5"),assembly.wave_number("2.7"))
        self.assertLess(assembly.wave_number("2.7"),assembly.wave_number("3"))
        self.assertIn("spk_",AGENTS["thematic_agent"].load_bearing)
        self.assertNotIn("dlg_",AGENTS["thematic_agent"].load_bearing)
        self.assertNotIn("chr_",AGENTS["thematic_agent"].load_bearing)
    def test_chrono_consumes_entire_semantic_map(self):
        for p in SEMANTIC:self.assertIn(p,AGENTS["chrono_agent"].load_bearing)
    def test_semantic_map_is_hidden_from_its_writer_and_visible_to_chrono(self):
        store=Store(Path(":memory:"),"semantic")
        self.addCleanup(store.close)
        at27="\n".join(s.text for s in registries.wave_registries(store,"2.7",scope=None))
        at3="\n".join(s.text for s in registries.wave_registries(store,"3",scope=None))
        for p in SEMANTIC:
            self.assertNotIn(f"## {p}",at27)
            self.assertIn(f"## {p}",at3)
    def test_downstream_semantic_consumers_survive(self):
        for n in ("scene_agent","cuts_agent","page_agent"):
            self.assertIn("nar_",AGENTS[n].load_bearing)
            self.assertIn("ke_",AGENTS[n].load_bearing)
        self.assertIn("cfl_",AGENTS["dlgx_agent"].load_bearing)
        self.assertIn("nar_",AGENTS["viewer_agent"].load_bearing)
        self.assertIn("nar_",AGENTS["beat_agent"].load_bearing)
    def test_theme_does_not_become_picture_or_video_authority(self):
        readers={s.name for s in AGENTS.values() if "thm_" in s.load_bearing}
        self.assertEqual(readers,{"chrono_agent"})
        for n in ("panel_agent","frame_agent","video_prompt_agent"):
            self.assertNotIn("thm_",AGENTS[n].load_bearing)
    def test_no_choreography_scope_leaked_into_this_pr(self):
        self.assertNotIn("choreography_agent",AGENTS)
        self.assertNotIn("cho_",canon.NAMESPACES)

if __name__=="__main__":unittest.main()
