"""One semantic reading, four graph facts, taken before the index reads it.

`narrative_agent` owned `nar_`/`ke_`/`cfl_` and `thematic_agent` owned `thm_`, and
the two ran as blind siblings at wave 3 over the same moments. That is two halves
of one question — what the story turns on, and what it argues through those turns
— read independently with no mechanism to reconcile them, and the second cannot be
answered honestly without the first in hand.

It is one agent now, and it runs at 2.7 rather than 3. The move matters more than
the merge: beside chrono, the agent deciding what an event **is** could not see
which turns were indispensable, and every way that goes wrong is invisible
afterwards because the index is the only account of what the events are.

Two properties are worth guarding hardest.

**The families did not collapse.** Merging the lenses is not a reason to merge
what they say — a thread, a turn, a pressure and an argument are four different
graph facts with four different downstream readers, and flattening them would turn
every one of those reads into a filter over an undifferentiated bag.

**The name-resolution join is gone.** A thread used to cite its themes as
strings, resolved to `thm_` ids at wave 3.5, purely because the lens writing
threads could not see the lens writing themes. One call means direct ids — so
`test_a_thread_cites_theme_ids_rather_than_names` is the test that would catch a
regression back into the split.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom import canon
from storyatom.context import assembly, registries
from storyatom.context.assembly import SEG_CHOREOGRAPHY
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS

ROOT = Path(__file__).resolve().parents[1]
SEMANTIC = ("nar_", "ke_", "cfl_", "thm_")


class TestTheMerge(unittest.TestCase):

    def test_narrative_agent_no_longer_runs_as_a_separate_lens(self) -> None:
        self.assertNotIn("narrative_agent", AGENTS)

    def test_one_agent_owns_all_four_semantic_namespaces(self) -> None:
        self.assertEqual(AGENTS["thematic_agent"].namespaces, SEMANTIC)
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertEqual(canon.NAMESPACES[prefix].agent, "thematic_agent")

    def test_the_families_did_not_collapse_into_one(self) -> None:
        """Four namespaces, four graph facts, four different downstream readers.

        `scene_agent` wants `nar_` and `ke_`; `dlgx_agent` wants `cfl_`;
        `viewer_agent` wants `nar_`. Flattening would make each of those a filter
        over an undifferentiated bag.
        """
        self.assertEqual(len(set(SEMANTIC)), 4)
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, canon.NAMESPACES)
                self.assertEqual(canon.NAMESPACES[prefix].form, canon.NAMED)

    def test_its_artifacts_are_retired_rather_than_left_orphaned(self) -> None:
        """A role prompt or example for an agent nothing dispatches is a file
        somebody re-adopts."""
        for path in ("agent_prompts/roles/narrative_agent.md",
                     "agent_prompts/notes/narrative_agent.md",
                     "agent_prompts/examples/narrative_agent.json"):
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())


class TestPlacement(unittest.TestCase):

    def test_it_runs_before_the_index(self) -> None:
        self.assertEqual(AGENTS["thematic_agent"].wave, "2.7")
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertLess(
                    assembly.wave_number(canon.NAMESPACES[prefix].wave),
                    assembly.wave_number(canon.NAMESPACES["chr_"].wave),
                )

    def test_the_index_is_load_bearing_on_all_four(self) -> None:
        load = AGENTS["chrono_agent"].load_bearing
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, load)

    def test_it_cannot_read_the_index_because_there_is_none_to_read(self) -> None:
        self.assertNotIn("chr_", AGENTS["thematic_agent"].load_bearing)

    def test_it_is_a_blind_sibling_of_story_space(self) -> None:
        """Neither reads the other — one physical, one semantic — and they share
        a cache prefix. The whole of the dependency is that chrono reads both."""
        semantic = AGENTS["thematic_agent"]
        physical = AGENTS["choreography_agent"]
        self.assertEqual(semantic.wave, physical.wave)
        self.assertNotIn("cho_", semantic.load_bearing)
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertNotIn(prefix, physical.load_bearing)

    def test_it_still_reads_the_dialogue_its_claims_rest_on(self) -> None:
        """A conflict often escalates entirely in speech, and a thread's turn is
        frequently a refusal — both are `dlg_` ids rather than ranges."""
        self.assertIn("dlg_", AGENTS["thematic_agent"].load_bearing)

    def test_the_map_reaches_the_index_and_not_the_lens_that_wrote_it(self) -> None:
        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        at = lambda wave: {  # noqa: E731
            s.index for s in registries.wave_registries(store, wave, scope=None)
        }
        self.assertNotIn(SEG_CHOREOGRAPHY, at("2.7"))
        self.assertIn(SEG_CHOREOGRAPHY, at("3"))

    def test_the_segment_carries_both_pre_index_readings(self) -> None:
        found = set(registries.PRE_INDEX_PREFIXES)
        self.assertIn("cho_", found)
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, found)


class TestDownstreamCompatibility(unittest.TestCase):
    """Every consumer that read these namespaces still receives them."""

    def test_the_wave_four_containers_still_read_threads_and_key_events(self) -> None:
        for name in ("scene_agent", "cuts_agent", "page_agent"):
            with self.subTest(agent=name):
                load = AGENTS[name].load_bearing
                self.assertIn("nar_", load)
                self.assertIn("ke_", load)

    def test_the_authored_dialogue_lens_still_reads_conflicts(self) -> None:
        self.assertIn("cfl_", AGENTS["dlgx_agent"].load_bearing)

    def test_the_viewer_lens_still_reads_threads(self) -> None:
        self.assertIn("nar_", AGENTS["viewer_agent"].load_bearing)

    def test_the_beat_lens_still_reads_threads(self) -> None:
        self.assertIn("nar_", AGENTS["beat_agent"].load_bearing)

    def test_every_consumer_now_reads_a_namespace_minted_strictly_earlier(self) -> None:
        """The merge moved the map up a wave, so nothing that read it lost it —
        and this is the assertion that would fail if a consumer were moved
        earlier than its supplier by some later edit."""
        minted = assembly.wave_number("2.7")
        for spec in AGENTS.values():
            for prefix in SEMANTIC:
                if prefix in spec.load_bearing:
                    with self.subTest(agent=spec.name, prefix=prefix):
                        self.assertGreater(assembly.wave_number(spec.wave), minted)


class TestPromptAndExample(unittest.TestCase):

    def setUp(self) -> None:
        self.role = (ROOT / "agent_prompts" / "roles" / "thematic_agent.md").read_text(
            encoding="utf-8"
        )
        self.example = json.loads(
            (ROOT / "agent_prompts" / "examples" / "thematic_agent.json").read_text(
                encoding="utf-8"
            )
        )

    def test_the_role_prompt_carries_all_four_families(self) -> None:
        for prefix in SEMANTIC:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, self.role)

    def test_the_role_prompt_states_the_index_boundary(self) -> None:
        """It supplies constraint. It does not create event boundaries."""
        self.assertIn("event grain", self.role)
        self.assertIn("Create event boundaries", self.role)

    def test_the_worked_example_demonstrates_all_four(self) -> None:
        found = {cid.split("_")[0] + "_" for cid in
                 (node["cid"] for node in self.example["nodes"])}
        self.assertEqual(found, set(SEMANTIC))

    def test_a_thread_cites_theme_ids_rather_than_names(self) -> None:
        """The join the merge deletes.

        A thread used to carry theme **names** as strings, resolved to `thm_`
        ids at wave 3.5, purely because two blind lenses had to refer to each
        other. One call mints both, so the reference is a real id — and a
        regression back into the split would show up here first.
        """
        thread, = [n for n in self.example["nodes"] if n["cid"].startswith("nar_")]
        self.assertTrue(thread["themes"])
        for cid in thread["themes"]:
            with self.subTest(theme=cid):
                self.assertIs(canon.namespace_for(cid), canon.NAMESPACES["thm_"])
                self.assertIn(
                    cid, [n["cid"] for n in self.example["nodes"]],
                    msg="a thread points at a theme this same call minted",
                )

    def test_a_showcase_can_name_the_thread_it_sits_in(self) -> None:
        """The other direction of the same win, and it was not expressible before."""
        theme, = [n for n in self.example["nodes"] if n["cid"].startswith("thm_")]
        threads = {n["cid"] for n in self.example["nodes"] if n["cid"].startswith("nar_")}
        for shot in theme["showcases"]:
            with self.subTest(extent=shot["extent"]):
                self.assertTrue(set(shot["narratives"]) <= threads)

    def test_no_node_names_an_event(self) -> None:
        text = json.dumps(self.example)
        self.assertEqual(
            [cid for _, _, cid in canon.find_cids(text) if cid.startswith("chr_")], []
        )

    def test_the_four_families_do_not_wear_one_slug(self) -> None:
        """Four families from one call is exactly the condition under which a
        slug gets reused and nobody notices until something points at the wrong
        one."""
        slugs = [node["cid"].split("_", 1)[1] for node in self.example["nodes"]]
        self.assertEqual(len(slugs), len(set(slugs)))

    def test_every_node_is_tagged_at_the_wave_it_now_runs(self) -> None:
        for node in self.example["nodes"]:
            with self.subTest(cid=node["cid"]):
                self.assertEqual(node["tags"]["wave"], "2.7")
                self.assertEqual(node["tags"]["authored_by"], "thematic_agent")

    def test_the_index_prompt_names_what_it_must_not_cut_through(self) -> None:
        chrono = (ROOT / "agent_prompts" / "roles" / "chrono_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("ke_", chrono)
        self.assertIn("swallowed", chrono)
        # And that a weight is not a boundary.
        self.assertIn("not* an event", chrono.replace("**", "*"))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
