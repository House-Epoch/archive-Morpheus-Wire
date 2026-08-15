"""Story-space, moved to where it can still change the index.

The reading this covers already existed. `movement_action_agent` carried it at
wave 3.5 — walk the lanes, find the actor who is at the harbour and then at the
tower, author the crossing, mark it `required`. It was right, and it was one wave
too late to matter: `chr_` is minted at wave 3, so a lens at 3.5 that discovers a
conversation continuing down a hallway, or a storm-out that has to land
somewhere, records the finding against an index that was already decided without
it.

So the change is an **ordering** change and the tests are mostly about ordering.
`choreography_agent` runs at 2.7, `chrono_agent` is load-bearing on `cho_`, and
the acyclicity is the wave number rather than a promise in a prompt: a registry
carries only namespaces minted strictly earlier than the wave reading it, so
there is no `chr_` in choreography's payload to cite. `test_choreography_cannot_
read_the_index_because_there_is_none_to_read` is that property asserted where a
future edit would trip over it.

The other half is the narrowing. Movement keeps the whole event-local layer and
loses the discovery of position — which is not a thing a test can prove about
prose, so what is proved is the contract around it: the load-bearing columns, the
payload segment, and the two invariants a gate can see.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom import canon
from storyatom.assistant.gate_report import (
    CHOREOGRAPHY_BROKEN,
    DIRECTIVES,
    gate_report,
)
from storyatom.context import assembly, registries
from storyatom.context.assembly import SEG_CHOREOGRAPHY, SEG_DIALOGUE, SEG_LENSES
from storyatom.graph.derive import pointers_for
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.store.query import VERDICT_BY_EDGE, choreography_problems
from storyatom.waves.spec import AGENTS, WAVE_ORDER

ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
# 1 · The ordering, which is the whole of the change
# --------------------------------------------------------------------------- #

class TestOrdering(unittest.TestCase):

    def test_choreography_runs_between_dialogue_and_the_index(self) -> None:
        order = list(WAVE_ORDER)
        self.assertEqual(
            order[order.index("2.5"):order.index("3") + 1], ["2.5", "2.7", "3"]
        )

    def test_the_wave_label_is_a_number_because_everything_reads_it_as_one(self) -> None:
        """`assembly.wave_number` parses labels as floats, so "2.5b" would raise.

        Which is why the wave is 2.7 rather than the 2.5b the plan sketched: the
        label is not a name, it is a position, and one that cannot be read as a
        position breaks every ordering in the system at once.
        """
        self.assertEqual(assembly.wave_number("2.7"), 2.7)
        for label in WAVE_ORDER:
            with self.subTest(wave=label):
                self.assertIsInstance(assembly.wave_number(label), float)

    def test_the_agent_sits_at_that_wave_and_mints_the_namespace(self) -> None:
        spec = AGENTS["choreography_agent"]
        self.assertEqual(spec.wave, "2.7")
        self.assertEqual(spec.namespaces, ("cho_",))
        self.assertEqual(canon.NAMESPACES["cho_"].agent, "choreography_agent")
        self.assertEqual(canon.NAMESPACES["cho_"].wave, "2.7")

    def test_it_is_one_call_over_the_whole_source(self) -> None:
        """Continuity is a single walk. A fan-out hands each call a piece of a
        path and asks it not to notice the joins."""
        spec = AGENTS["choreography_agent"]
        self.assertEqual(spec.fanout, "none")
        self.assertIsNone(spec.fanout_over)

    def test_choreography_cannot_read_the_index_because_there_is_none_to_read(self) -> None:
        """The acyclicity, and it is the wave number rather than a promise.

        A registry carries only namespaces minted strictly earlier than the wave
        reading it. `chr_` is wave 3 and choreography is 2.7, so the index is not
        in its payload — not withheld from it, absent from it. Nothing has to
        remember the rule for it to hold.
        """
        self.assertNotIn("chr_", AGENTS["choreography_agent"].load_bearing)
        self.assertLess(
            assembly.wave_number(canon.NAMESPACES["cho_"].wave),
            assembly.wave_number(canon.NAMESPACES["chr_"].wave),
        )

    def test_the_index_is_load_bearing_on_story_space(self) -> None:
        """The point of moving it. Chrono reads the walk and indexes against it."""
        self.assertIn("cho_", AGENTS["chrono_agent"].load_bearing)

    def test_chrono_remains_the_only_minter_of_events(self) -> None:
        """Choreography supplies constraint. It does not decide what an event is."""
        self.assertEqual(AGENTS["chrono_agent"].namespaces, ("chr_", "lane_"))
        for spec in AGENTS.values():
            if spec.name != "chrono_agent":
                with self.subTest(agent=spec.name):
                    self.assertNotIn("chr_", spec.namespaces)


# --------------------------------------------------------------------------- #
# 2 · The payload
# --------------------------------------------------------------------------- #

class TestPayloadSegment(unittest.TestCase):
    """4c, and why it is not filed under the wave-3 registries."""

    def test_story_space_rides_in_its_own_segment_before_the_lenses(self) -> None:
        self.assertLess(SEG_DIALOGUE, SEG_CHOREOGRAPHY)
        self.assertLess(SEG_CHOREOGRAPHY, SEG_LENSES)
        self.assertIn(SEG_CHOREOGRAPHY, assembly.SEGMENT_ORDER)

    def test_the_prefix_is_derived_from_canon_rather_than_transcribed(self) -> None:
        """4c carries both pre-index readings — the physical and the semantic."""
        self.assertIn("cho_", registries.PRE_INDEX_PREFIXES)

    def test_it_reaches_the_index_and_not_the_lens_that_wrote_it(self) -> None:
        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        at = lambda wave: {  # noqa: E731
            segment.index for segment in registries.wave_registries(
                store, wave, scope=None
            )
        }
        # The continuity lens does not read continuity.
        self.assertNotIn(SEG_CHOREOGRAPHY, at("2.7"))
        # Chrono is the first consumer, and it is the reason 4c exists.
        self.assertIn(SEG_CHOREOGRAPHY, at("3"))
        self.assertIn(SEG_CHOREOGRAPHY, at("3.5"))
        self.assertIn(SEG_CHOREOGRAPHY, at("6"))

    def test_it_still_reads_the_dialogue_it_walks_the_source_against(self) -> None:
        """Whether an exchange keeps going while two people move is answerable
        from the lines and their coordinates and from very little else."""
        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        found = {
            segment.index
            for segment in registries.wave_registries(store, "2.7", scope=None)
        }
        self.assertIn(SEG_DIALOGUE, found)
        self.assertIn("dlg_", AGENTS["choreography_agent"].load_bearing)


# --------------------------------------------------------------------------- #
# 3 · The narrowing
# --------------------------------------------------------------------------- #

class TestMovementNarrowed(unittest.TestCase):

    def test_movement_reads_story_space_rather_than_deriving_it(self) -> None:
        self.assertIn("cho_", AGENTS["movement_action_agent"].load_bearing)

    def test_movement_stays_event_local_and_per_event(self) -> None:
        spec = AGENTS["movement_action_agent"]
        self.assertEqual(spec.wave, "3.5")
        self.assertEqual(spec.fanout_over, "chr_")
        self.assertEqual(spec.namespaces, ("mov_",))

    def test_movement_gained_the_bodies_an_event_is_performed_by(self) -> None:
        """A happening with a crowd in it is performed by the crowd too."""
        load = AGENTS["movement_action_agent"].load_bearing
        for prefix in ("xtr_", "crd_", "prop_", "subloc_"):
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, load)

    def test_the_role_prompt_hands_the_discovery_upstream(self) -> None:
        text = (ROOT / "agent_prompts" / "roles"
                / "movement_action_agent.md").read_text(encoding="utf-8")
        self.assertIn("cho_", text)
        # The failure that replaced "leaving the gap unfilled".
        self.assertIn("Re-deriving the journey", text)
        self.assertNotIn("### Leaving the gap unfilled", text)

    def test_the_old_failure_heading_no_longer_collides_with_an_agent_name(self) -> None:
        """It was called "Choreography" and meant *do not produce a fight
        breakdown*. With a `choreography_agent` in the roster that heading reads
        as an instruction about another lens."""
        text = (ROOT / "agent_prompts" / "roles"
                / "movement_action_agent.md").read_text(encoding="utf-8")
        self.assertNotIn("\n### Choreography\n", text)

    def test_chrono_is_told_what_the_walk_lets_the_index_hold(self) -> None:
        text = (ROOT / "agent_prompts" / "roles" / "chrono_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("cho_", text)
        self.assertIn("conversation in motion", text)


# --------------------------------------------------------------------------- #
# 4 · The graph relations
# --------------------------------------------------------------------------- #

class TestPointers(unittest.TestCase):

    def test_story_space_declares_who_and_where(self) -> None:
        found = {pointer.field for pointer in pointers_for("cho_")}
        self.assertEqual(found, {"actors", "co_present", "place", "from", "to"})

    def test_presence_is_reversed_the_way_every_other_presence_pointer_is(self) -> None:
        """The entry declares it and the sentence is *Lyra appears in this
        position*, not the position appears in Lyra."""
        for field in ("actors", "co_present"):
            with self.subTest(field=field):
                pointer, = [p for p in pointers_for("cho_") if p.field == field]
                self.assertEqual(pointer.type, "appears_in")
                self.assertTrue(pointer.reverse)
                self.assertEqual(pointer.targets, ("cast_", "xtr_", "crd_"))

    def test_a_traversal_names_both_of_its_places(self) -> None:
        """The pair is what lets chrono index an exit with a destination."""
        fields = {p.field: p for p in pointers_for("cho_")}
        for field in ("from", "to"):
            with self.subTest(field=field):
                self.assertEqual(fields[field].targets, ("loc_", "subloc_"))

    def test_nothing_here_adds_to_the_closed_edge_vocabulary(self) -> None:
        for pointer in pointers_for("cho_"):
            with self.subTest(field=pointer.field):
                self.assertIn(pointer.type, VERDICT_BY_EDGE)

    def test_no_pointer_on_story_space_targets_the_index(self) -> None:
        for pointer in pointers_for("cho_"):
            with self.subTest(field=pointer.field):
                self.assertNotIn("chr_", pointer.targets)


# --------------------------------------------------------------------------- #
# 5 · The two invariants a gate can see
# --------------------------------------------------------------------------- #

class TestGateInvariants(unittest.TestCase):

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        self.grid = Grid(rows=reflow("Ren stood on the dock.\n", "harbour.txt"),
                         files=["harbour.txt"])
        self.policy = resolve_policy(
            "balanced", "full-feature", project="harbour", run="run1"
        )

    def write(self, cid: str, **fields) -> None:
        self.store.write_node(
            cid=cid, type="cho", wave="2.7", authored_by="choreography_agent",
            run="run1", fields=fields,
        )

    def kinds(self) -> set[str]:
        return {f.kind for f in gate_report(self.store, self.grid, policy=self.policy).findings}

    def test_a_well_formed_walk_reports_nothing(self) -> None:
        self.write("cho_0001", actors=["cast_ren"], place="subloc_kitchen",
                   attested="stated", extent=[1402, 1431])
        self.write("cho_0002", actors=["cast_ren"], **{"from": "subloc_kitchen"},
                   to="subloc_bathroom", attested="required")
        self.assertEqual(choreography_problems(self.store), [])
        self.assertNotIn(CHOREOGRAPHY_BROKEN, self.kinds())

    def test_a_required_bridge_carrying_an_extent_is_reported(self) -> None:
        """It is the claim that the source never mentions this, so a row range
        on it attests the claim to text that does not say it. A false citation
        reads as evidence in a way an absent one never does."""
        self.write("cho_0003", actors=["cast_ren"], attested="required",
                   extent=[1447, 1448])
        why = [reason for cid, reason in choreography_problems(self.store)
               if cid == "cho_0003"]
        self.assertTrue(any("required bridge" in reason for reason in why))
        self.assertIn(CHOREOGRAPHY_BROKEN, self.kinds())

    def test_story_space_naming_the_index_it_runs_before_is_reported(self) -> None:
        """The loop the wave order makes impossible, gated anyway — an invariant
        that cannot be violated by construction is exactly the one worth a check,
        because the construction is what a later edit would change."""
        self.write("cho_0004", actors=["cast_ren"], place="subloc_hall",
                   attested="implied", relation="after chr_0044 she is here")
        why = [reason for cid, reason in choreography_problems(self.store)
               if cid == "cho_0004"]
        self.assertTrue(any("chr_0044" in reason for reason in why))
        self.assertIn(CHOREOGRAPHY_BROKEN, self.kinds())

    def test_an_empty_registry_is_not_a_finding(self) -> None:
        self.assertNotIn(CHOREOGRAPHY_BROKEN, self.kinds())

    def test_the_finding_carries_a_directive(self) -> None:
        self.assertTrue(DIRECTIVES[CHOREOGRAPHY_BROKEN].strip())


# --------------------------------------------------------------------------- #
# 6 · The worked example
# --------------------------------------------------------------------------- #

class TestWorkedExample(unittest.TestCase):

    def setUp(self) -> None:
        self.example = json.loads(
            (ROOT / "agent_prompts" / "examples"
             / "choreography_agent.json").read_text(encoding="utf-8")
        )
        self.nodes = self.example["nodes"]

    def test_it_demonstrates_all_three_attestations(self) -> None:
        found = {node["attested"] for node in self.nodes}
        self.assertEqual(found, {"stated", "implied", "required"})

    def test_the_required_bridge_carries_no_extent(self) -> None:
        required = [n for n in self.nodes if n["attested"] == "required"]
        self.assertTrue(required)
        for node in required:
            with self.subTest(cid=node["cid"]):
                self.assertNotIn("extent", node)
                self.assertTrue(node["evidence"])

    def test_it_demonstrates_a_conversation_in_motion(self) -> None:
        """The case the old ordering could not represent at all."""
        self.assertTrue(any(node.get("in_motion") for node in self.nodes))

    def test_no_entry_names_an_event(self) -> None:
        text = json.dumps(self.example)
        self.assertEqual(
            [cid for _, _, cid in canon.find_cids(text) if cid.startswith("chr_")],
            [],
        )

    def test_every_id_is_a_source_ordered_choreography_ordinal(self) -> None:
        cids = [node["cid"] for node in self.nodes]
        self.assertEqual(cids, sorted(cids))
        for cid in cids:
            with self.subTest(cid=cid):
                self.assertEqual(canon.validate(cid), [])
                self.assertIs(canon.namespace_for(cid), canon.NAMESPACES["cho_"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
