"""Binding architecture checks for choreography/movement split."""
import unittest
import tempfile
from pathlib import Path
from storyatom import canon
from storyatom.agents.runner import _movement_reference_problem, _write_nodes
from storyatom.store import Store, dangling
from storyatom.waves.spec import AGENTS, WAVE_ORDER

class ChoreographyMovementContractTests(unittest.TestCase):
    def test_movement_owner_and_event_references_use_chronology_namespace(self):
        self.assertEqual(canon.validate("mov_chr_0001_0001"), [])
        self.assertTrue(any("hangs off a chr_ node" in problem
                            for problem in canon.validate("mov_cho_0001_0001")))

    def test_unknown_chronology_reference_is_not_silently_resolved(self):
        with tempfile.TemporaryDirectory(prefix="storyatom-movement-contract-") as temp:
            store = Store.open(Path(temp), "movement-contract")
            try:
                store.write_node(
                    cid="mov_chr_0001_0001", type="mov", wave="3.5",
                    authored_by="movement_action_agent", run="run-a",
                    scope="trailer", fields={"chr_events": ["chr_missing"]},
                )
                self.assertEqual([item.cid for item in dangling(store)], ["chr_missing"])
            finally:
                store.close()

    def test_movement_write_accepts_only_resolved_chronology_crosswalks(self):
        with tempfile.TemporaryDirectory(prefix="storyatom-movement-contract-") as temp:
            store = Store.open(Path(temp), "movement-contract")
            try:
                store.write_node(
                    cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
                    run="run-a", scope="trailer", fields={"what": "The engineer checks the console."},
                )
                store.write_node(
                    cid="cho_0001", type="cho", wave="2.7", authored_by="choreography_agent",
                    run="run-a", scope="trailer", fields={"route": "console to hatch"},
                )
                valid = {
                    "cid": "mov_chr_0001_0001",
                    "chr_events": ["chr_0001"],
                    "edges": [{"to": "chr_0001", "type": "performs_on"}],
                }
                self.assertEqual(
                    _movement_reference_problem(valid, store=store, scope="trailer"), ""
                )

                choreography_owner = {
                    **valid,
                    "cid": "mov_cho_0001_0001",
                    "chr_events": ["cho_0001"],
                    "edges": [{"to": "cho_0001", "type": "performs_on"}],
                }
                self.assertIn(
                    "must be a chr_ chronology event",
                    _movement_reference_problem(
                        choreography_owner, store=store, scope="trailer"
                    ),
                )

                unknown = {
                    **valid,
                    "cid": "mov_chr_0002_0001",
                    "chr_events": ["chr_0002"],
                    "edges": [{"to": "chr_0002", "type": "performs_on"}],
                }
                self.assertIn(
                    "does not resolve in scope trailer",
                    _movement_reference_problem(unknown, store=store, scope="trailer"),
                )

                problems = []
                written, _ = _write_nodes(
                    AGENTS["movement_action_agent"],
                    {"nodes": [choreography_owner, unknown]},
                    store=store,
                    run="run-b",
                    scope="trailer",
                    freedom="balanced",
                    problems=problems,
                )
                self.assertEqual(written, [])
                self.assertIsNone(store.node("mov_cho_0001_0001", scope="trailer"))
                self.assertIsNone(store.node("mov_chr_0002_0001", scope="trailer"))
                self.assertEqual(len(problems), 2)
            finally:
                store.close()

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

    def test_choreography_and_movement_emit_authored_provenance(self):
        from storyatom.agents.roles import default_prompts, example_document
        cho = default_prompts().authored_pack("choreography_agent")
        mov = default_prompts().authored_pack("movement_action_agent")
        self.assertIn("`stated` · `implied` · `required` · `authored`", cho)
        self.assertIn("`stated` · `implied` · `required` · `authored`", mov)
        self.assertIn("`authored_from[]`", cho)
        self.assertIn("`authored_from[]`", mov)
        self.assertIn("macro route architecture", cho)
        cho_doc = __import__("json").loads(example_document("choreography_agent") or "{}")
        mov_doc = __import__("json").loads(example_document("movement_action_agent") or "{}")
        self.assertTrue(any(n.get("attested") == "authored" for n in cho_doc["nodes"]))
        self.assertTrue(any(n.get("attested") == "authored" for n in mov_doc["nodes"]))
        authored = next(n for n in cho_doc["nodes"] if n.get("attested") == "authored")
        self.assertNotIn("extent", authored)
        self.assertTrue(authored.get("warrant"))
        self.assertTrue(authored.get("authored_from"))

if __name__ == "__main__":
    unittest.main()
