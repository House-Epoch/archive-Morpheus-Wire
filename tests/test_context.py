"""Contract §4 — the payload.

What is worth testing here is not that a string comes back. It is the four
properties that are silent when they break: the system message is the same for
everybody, the role prompt is at segment 7 rather than in front of the source,
segments come out most-stable-first, and a fan-out's prefix does not move. A run
with any of those broken still produces answers — it just pays full price for
every one of them, and nothing in the output says so.

`AgentSpec` lives in `waves/spec.py`, which is being written beside this. `build`
reads `.name` and `.wave` off it and nothing else, so the stand-in below is the
whole surface — it is a stand-in for a sibling module, never for the code under
test. Role prompts come from `agents/roles.py` for the same reason and are passed
in explicitly here, which also keeps the tests off the prompt files on disk.
"""

from __future__ import annotations

import dataclasses
import json
import re
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from storyatom import canon
from storyatom.agents import roles
from storyatom.context import (
    GENERIC_SYSTEM,
    SEGMENT_ORDER,
    SEG_ANCHOR,
    SEG_ASK,
    SEG_CUT,
    SEG_CHOREOGRAPHY,
    SEG_DIALOGUE,
    SEG_LENSES,
    SEG_MANDATE,
    SEG_POLICY,
    SEG_ROLE,
    SEG_SLICE,
    SEG_SOURCE,
    SEG_SYSTEM,
    SEG_WAVE1,
    SEG_WAVE2,
    STANDING_INSTRUCTION,
    build,
    serialize,
    wave_registries,
)
from storyatom.context import assembly, registries, working_set
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store

SOURCE = (
    "Ren stood on the dock and watched the lantern gutter out.\n"
    "Sett came up behind her with the ledger under his arm.\n"
    '"Get off my dock," she said.\n'
)


@dataclass(frozen=True)
class Spec:
    """The two attributes `build` reads off an AgentSpec."""

    name: str
    wave: str


class ContextTestCase(unittest.TestCase):
    """A store with one node in most of the namespaces a payload reads."""

    def setUp(self) -> None:
        self.grid = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        self.policy = resolve_policy(
            "balanced", "full-feature", project="harbour", run="run1"
        )
        self._seed()

    def _seed(self) -> None:
        write = self.store.write_node
        # Scope-independent, like everything at wave 1: written with no scope, so
        # `registry` returns it for a comic read and a feature read alike. One
        # synopsis serves every cut, which is the reason it is written this far up.
        write(cid="syn_main", type="syn", wave="1",
              authored_by="synopsis_agent", run="run1",
              fields={"premise": "A harbourmaster's daughter is asked for the "
                                 "one book she keeps, by the one person who "
                                 "already knows she keeps it.",
                      "not_this": "Not a theft, and not a mystery about the "
                                  "ledger — everyone knows what is in it."})
        write(cid="aes_saltbleached", type="aes", wave="1",
              authored_by="aesthetic_agent", run="run1", fields={"register": "procedural"})
        write(cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
              run="run1", fields={"name": "Ren", "station": "harbourmaster's daughter"},
              body="Ren keeps the tide book in her coat.\nShe does not talk about it.")
        write(cid="cast_sett", type="cast", wave="2", authored_by="cast_agent",
              run="run1", fields={"name": "Sett", "aliases": ["the clerk"]})
        write(cid="prop_ledger", type="prop", wave="2", authored_by="prop_agent",
              run="run1", fields={"name": "the ledger"})
        write(cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent",
              run="run1", fields={"speaker": "cast_ren", "text": "Get off my dock.",
                                  "extent": "(r0003-r0003)"})
        write(cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"summary": "cast_ren watches the lantern gutter out",
                                  "extent": "(r0001-r0001)"})
        write(cid="arc_ren", type="arc", wave="3.5", authored_by="arc_agent",
              run="run1", fields={"of": "cast_ren"})
        write(cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
              run="run1", fields={"events": ["chr_0001"]})
        write(cid="frame_0001", type="frame", wave="6", authored_by="frame_agent",
              run="run1", fields={"shot": "wide"})

    # ---- helpers --------------------------------------------------------

    def payload(self, agent: Spec, **kwargs):
        params = {
            "role_prompt": f"# {agent.name}\nYou index things.",
            "output_mandate": "# OUTPUT\nReturn JSON.",
        }
        params.update(kwargs)
        return build(store=self.store, grid=self.grid, agent=agent,
                     policy=self.policy, **params)

    def indices(self, payload) -> list[float]:
        return [seg.index for seg in payload.segments]


# --------------------------------------------------------------------------- #
# Segment 1 — the string the whole cache rests on
# --------------------------------------------------------------------------- #

class TestGenericSystem(ContextTestCase):

    def test_system_message_is_byte_identical_for_every_agent(self) -> None:
        agents = [
            Spec("aesthetic_agent", "1"), Spec("cast_agent", "2"),
            Spec("dialogue_agent", "2.5"), Spec("chrono_agent", "3"),
            Spec("arc_agent", "3.5"), Spec("scene_agent", "4"),
            Spec("beat_agent", "5"), Spec("frame_agent", "6"),
            Spec("blocking_agent", "7"),
        ]
        systems = {self.payload(agent).system for agent in agents}
        self.assertEqual(len(systems), 1)
        self.assertEqual(systems.pop(), GENERIC_SYSTEM)

    def test_generic_system_names_no_agent_and_no_namespace(self) -> None:
        """A single agent name in segment 1 is a per-agent prefix in disguise."""
        for namespace in canon.NAMESPACES.values():
            self.assertNotIn(namespace.prefix, GENERIC_SYSTEM)
            self.assertNotIn(namespace.agent, GENERIC_SYSTEM)

    def test_generic_system_is_the_whole_system_message(self) -> None:
        payload = self.payload(Spec("chrono_agent", "3"))
        self.assertEqual(payload.system, GENERIC_SYSTEM)
        self.assertEqual(payload.segments[0].index, SEG_SYSTEM)
        self.assertEqual(payload.segments[0].varies_by, "never")
        # Segment 1 is the system message and is not repeated in the user turn.
        self.assertNotIn(GENERIC_SYSTEM, payload.user)


class TestStandingInstruction(unittest.TestCase):

    def test_all_seven_rules_are_present_in_order(self) -> None:
        openers = [
            "1. **The source is fixed-width.**",
            "2. **The registries above you are complete.**",
            "3. **Read names, write ids.**",
            "4. **You are blind to your siblings.**",
            "5. **Your slice is at the end.**",
            "6. **You own one namespace.**",
            "7. **Nothing you write will be corrected.**",
        ]
        positions = []
        for opener in openers:
            self.assertIn(opener, STANDING_INSTRUCTION)
            positions.append(STANDING_INSTRUCTION.index(opener))
        self.assertEqual(positions, sorted(positions))

    def test_point_seven_keeps_the_sentence_that_changes_behaviour(self) -> None:
        # Compared with the wrapping collapsed: the rule is the sentence, not the
        # column it happens to break at.
        flat = " ".join(STANDING_INSTRUCTION.split())
        self.assertIn(
            "No code checks your output, coerces its shape or fixes your ids.", flat
        )
        self.assertIn("What you write is what the graph holds.", flat)


# --------------------------------------------------------------------------- #
# Order
# --------------------------------------------------------------------------- #

class TestSegmentOrder(ContextTestCase):

    def test_segments_come_out_in_index_order(self) -> None:
        payload = self.payload(
            Spec("beat_agent", "5"), slice_text="scene_0001", ask="Beat it out."
        )
        self.assertEqual(self.indices(payload), list(SEGMENT_ORDER))

    def test_every_wave_emits_a_strictly_increasing_prefix_of_the_order(self) -> None:
        for wave in ("1", "2", "2.5", "3", "3.5", "4", "5", "6", "7"):
            with self.subTest(wave=wave):
                payload = self.payload(
                    Spec("some_agent", wave), slice_text="x", ask="y"
                )
                indices = self.indices(payload)
                self.assertEqual(indices, sorted(indices))
                self.assertEqual(len(indices), len(set(indices)))
                for index in indices:
                    self.assertIn(index, SEGMENT_ORDER)

    def test_the_ordering_invariant_actually_raises(self) -> None:
        """`python -O` strips `assert`, so the check is a raise and is tested."""
        good = assembly.Segment(SEG_SOURCE, "source", "s", "project")
        bad = assembly.Segment(SEG_SYSTEM, "system", "g", "never")
        with self.assertRaises(RuntimeError):
            assembly._assert_order([good, bad], Spec("chrono_agent", "3"))

    def test_the_role_prompt_is_segment_seven_in_the_user_turn(self) -> None:
        role = "# cast_agent\nDeclare every person in the source."
        payload = self.payload(Spec("cast_agent", "2"), role_prompt=role)
        segment = payload.segment(SEG_ROLE)
        self.assertIsNotNone(segment)
        self.assertEqual(segment.text, role)
        self.assertEqual(segment.varies_by, "agent")
        self.assertIn(role, payload.user)
        self.assertNotIn(role, payload.system)
        # And it arrives after the source, which is the whole point of putting it
        # at 7 rather than at 1.
        self.assertLess(payload.user.index("# SOURCE"), payload.user.index(role))


# --------------------------------------------------------------------------- #
# Where the two framing blocks land
# --------------------------------------------------------------------------- #

class TestRunPolicySegment(ContextTestCase):
    """Segment 2.5 — the run policy, in the shared region and not last.

    It used to close segment 7, which cost twice: twenty-nine byte-identical
    copies of one string in the one segment the cache cannot share, and a generic
    directive in the recency slot ahead of the role prompt's own prohibitions.
    """

    def test_the_policy_is_byte_identical_for_every_agent(self) -> None:
        agents = [
            Spec("lore_agent", "3"), Spec("chrono_agent", "3"),
            Spec("location_agent", "2"), Spec("beat_agent", "5"),
            Spec("blocking_agent", "7"),
        ]
        blocks = {self.payload(agent).segment(SEG_POLICY).text for agent in agents}
        self.assertEqual(len(blocks), 1)
        self.assertIn("# RESOLVED RUN POLICY (binding)", blocks.pop())

    def test_the_policy_is_inside_the_shared_cacheable_region(self) -> None:
        # Two agents in one wave share segments 1..6, and the policy is now one
        # of them. If it drifts out of that region it becomes per-agent again.
        self.assertLess(SEG_POLICY, SEG_CUT)
        chrono = self.payload(Spec("chrono_agent", "3"))
        lore = self.payload(Spec("lore_agent", "3"))
        self.assertEqual(chrono.shared_prefix_hash, lore.shared_prefix_hash)

    def test_the_policy_is_not_in_the_role_prompt_any_more(self) -> None:
        role = "# lore_agent\nRecover what the story leans on. Leave the gap."
        payload = self.payload(Spec("lore_agent", "3"), role_prompt=role)
        self.assertNotIn("RESOLVED RUN POLICY", payload.segment(SEG_ROLE).text)
        # And it arrives before the role prompt rather than after it, which is
        # the whole point: it is run framing, not the last word on the job.
        self.assertLess(
            payload.user.index("# RESOLVED RUN POLICY"), payload.user.index(role)
        )

    def test_the_source_size_lifts_the_band_floor_in_this_segment(self) -> None:
        """The lift the prompt set used to apply, applied where the grid is."""
        long_source = Grid(
            rows=reflow("Ren waited.\n" * 2000, "harbour.txt"), files=["harbour.txt"]
        )
        short = self.payload(Spec("scene_agent", "4")).segment(SEG_POLICY).text
        long = build(
            store=self.store, grid=long_source, agent=Spec("scene_agent", "4"),
            policy=self.policy, role_prompt="# scene_agent\nCut it.",
            output_mandate="# OUTPUT\nReturn JSON.",
        ).segment(SEG_POLICY).text
        self.assertNotEqual(short, long)


class TestRoleAnchor(ContextTestCase):
    """Segment 9.5 — the job, restated, where recency actually lands.

    A payload is 78k-150k tokens with the agent's job at segment 7, in the
    middle. This is the last thing before the ask, and it is derived from segment
    7 rather than authored, so it cannot describe a prompt this call is not
    carrying.
    """

    ROLE = (
        "# lore_agent\n\n"
        "Wave 3. You answer what happened before this that the story assumes.\n\n"
        "## Your job\n\nRecover the lean.\n\n"
        "## How you will go wrong\n\n"
        "### You will write cosmology\n\n"
        "Given three ruins you will build a five-thousand-year timeline.\n"
    )

    def test_the_anchor_is_the_last_thing_before_the_ask(self) -> None:
        payload = self.payload(
            Spec("lore_agent", "3"), role_prompt=self.ROLE,
            slice_text="lore_0001", ask="Answer for the whole source.",
        )
        indices = self.indices(payload)
        self.assertEqual(indices[-3:], [SEG_SLICE, SEG_ANCHOR, SEG_ASK])

    def test_the_anchor_carries_the_job_the_failure_and_the_namespace(self) -> None:
        payload = self.payload(Spec("lore_agent", "3"), role_prompt=self.ROLE)
        text = payload.segment(SEG_ANCHOR).text
        self.assertIn("what happened before this that the story assumes", text)
        self.assertIn("You will write cosmology", text)
        self.assertIn("`lore_`", text)

    def test_the_anchor_is_derived_from_the_role_prompt_it_ships_with(self) -> None:
        """Not from disk. A summary of a prompt that was not sent is a lie."""
        other = (
            "# lore_agent\n\nWave 3. You answer nothing at all.\n\n"
            "## How you will go wrong\n\n### You will answer\n\nDo not.\n"
        )
        first = self.payload(Spec("lore_agent", "3"), role_prompt=self.ROLE)
        second = self.payload(Spec("lore_agent", "3"), role_prompt=other)
        self.assertIn("You will write cosmology", first.segment(SEG_ANCHOR).text)
        self.assertIn("You will answer", second.segment(SEG_ANCHOR).text)

    def test_a_wave_seven_anchor_names_the_field_and_not_a_prefix(self) -> None:
        payload = self.payload(
            Spec("blocking_agent", "7"),
            role_prompt="# blocking_agent\n\nWave 7. You answer where bodies stand.\n",
        )
        text = payload.segment(SEG_ANCHOR).text
        self.assertIn("You mint nothing", text)
        self.assertIn("`position`", text)

    def test_an_anchor_is_two_to_three_hundred_tokens_not_a_second_role_prompt(self) -> None:
        # Four characters to the token is the rough rule this is sized against.
        # The failure mode is an anchor that grows until it competes with the
        # prompt it summarises.
        for name, wave in (("lore_agent", "3"), ("beat_agent", "5"),
                           ("location_agent", "2"), ("blocking_agent", "7")):
            with self.subTest(agent=name):
                text = roles.role_anchor(
                    name, (Path("agent_prompts/roles") / f"{name}.md").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertLessEqual(len(text), 1600)
                self.assertGreater(len(text), 400)

    def test_the_anchor_is_omitted_when_the_caller_says_so(self) -> None:
        payload = self.payload(Spec("lore_agent", "3"), role_anchor="")
        self.assertIsNone(payload.segment(SEG_ANCHOR))

    def test_the_anchor_does_not_move_a_fanouts_prefix(self) -> None:
        # It varies by agent, and it sits below PREFIX_THROUGH, so it is free.
        agent = Spec("beat_agent", "5")
        first = self.payload(agent, slice_text="scene_0001", ask="Beat it.")
        second = self.payload(agent, slice_text="scene_0002", ask="Beat it.")
        self.assertEqual(first.prefix_hash, second.prefix_hash)
        self.assertEqual(
            first.segment(SEG_ANCHOR).text, second.segment(SEG_ANCHOR).text
        )


# --------------------------------------------------------------------------- #
# The hash
# --------------------------------------------------------------------------- #

class TestPrefixHash(ContextTestCase):

    def test_two_agents_in_one_wave_share_the_cached_prefix(self) -> None:
        """Segments 1..6 are what two agents in a wave hold in common.

        `prefix_hash` covers 1..8 and cannot be equal here, because segment 7 is
        the role prompt and two agents have different jobs. The shared part is the
        part the provider's cache is being asked to match, and it is exact.
        """
        chrono = self.payload(Spec("chrono_agent", "3"))
        lore = self.payload(Spec("lore_agent", "3"))

        shared_chrono = [s for s in chrono.segments if s.index <= SEG_CUT]
        shared_lore = [s for s in lore.segments if s.index <= SEG_CUT]
        self.assertEqual(
            [(s.index, s.name, s.text) for s in shared_chrono],
            [(s.index, s.name, s.text) for s in shared_lore],
        )
        self.assertEqual(chrono.shared_prefix_hash, lore.shared_prefix_hash)
        self.assertNotEqual(chrono.prefix_hash, lore.prefix_hash)

    def test_a_fanout_varying_slice_and_ask_keeps_one_prefix_hash(self) -> None:
        agent = Spec("frame_agent", "6")
        hashes = {
            self.payload(
                agent, slice_text=f"evt_{n:04d} — the slice for this call",
                ask=f"Compose the frame for evt_{n:04d}.",
            ).prefix_hash
            for n in range(1, 6)
        }
        self.assertEqual(len(hashes), 1)

    def test_changing_the_role_prompt_changes_the_hash(self) -> None:
        agent = Spec("chrono_agent", "3")
        first = self.payload(agent, role_prompt="# chrono_agent\nIndex events.")
        second = self.payload(agent, role_prompt="# chrono_agent\nIndex events. ")
        self.assertNotEqual(first.prefix_hash, second.prefix_hash)

    def test_changing_the_output_mandate_changes_the_hash(self) -> None:
        agent = Spec("chrono_agent", "3")
        first = self.payload(agent, output_mandate="# OUTPUT\nReturn JSON.")
        second = self.payload(agent, output_mandate="# OUTPUT\nReturn JSON lines.")
        self.assertNotEqual(first.prefix_hash, second.prefix_hash)

    def test_changing_the_ask_does_not_change_the_hash(self) -> None:
        agent = Spec("chrono_agent", "3")
        first = self.payload(agent, ask="Index rows 1-40.")
        second = self.payload(agent, ask="Index rows 41-80.")
        self.assertNotEqual(first.user, second.user)
        self.assertEqual(first.prefix_hash, second.prefix_hash)

    def test_changing_the_slice_does_not_change_the_hash(self) -> None:
        agent = Spec("beat_agent", "5")
        first = self.payload(agent, slice_text="scene_0001", ask="Beat it out.")
        second = self.payload(agent, slice_text="scene_0002", ask="Beat it out.")
        self.assertNotEqual(first.user, second.user)
        self.assertEqual(first.prefix_hash, second.prefix_hash)

    # ---- wave 7, which is where the live run stopped --------------------

    def _two_wave_seven_chunk_payloads(self):
        """One agent, two chunks, with the first chunk's own write in between.

        This is the wave-7 fan-out as the runner drives it, reduced to the two
        calls whose hashes have to agree. A wave-7 lens patches frames, so by the
        time the second chunk is assembled the store already holds what the first
        chunk wrote. Segments 1..8 have to be blind to that, which is only true
        while `frame_` rides in the slice at segment 9.
        """
        agent = Spec("blocking_agent", "7")
        first = self.payload(
            agent,
            slice_text="cut_0001\n## THIS CHUNK'S FRAMES — 1, in delivery order",
            ask="Patch the frames of cut_0001.",
        )
        # Exactly the write the first call produces: one lens, one field it owns,
        # on the one frame its chunk carried.
        self.store.patch_field(
            "frame_0001", "position", "left of the lantern",
            author="blocking_agent", run="run1", kind="write",
        )
        second = self.payload(
            agent,
            slice_text="cut_0002\n## THIS CHUNK'S FRAMES — 1, in delivery order",
            ask="Patch the frames of cut_0002.",
        )
        return first, second

    def test_two_wave_seven_chunk_calls_hash_one_prefix(self) -> None:
        first, second = self._two_wave_seven_chunk_payloads()
        # The calls really are different calls — the assertion below is about
        # segments 1..8, not about two identical payloads trivially agreeing.
        self.assertNotEqual(first.user, second.user)
        self.assertEqual(first.prefix_hash, second.prefix_hash)

    def test_the_same_two_calls_diverge_if_frames_ride_above_segment_nine(self) -> None:
        """The counterfactual, so the test above is a proof and not a claim.

        `frame_` is minted at wave 6, so the ordinary rule in `registries` would
        put it in the cut registry at segment 6 for every wave-7 call. Put it
        back there and the two calls above stop agreeing — which is the failure
        that stopped the live run at wave 7, since the runner halts the wave when
        a fan-out's prefix moves under it.
        """
        moved = tuple(
            dataclasses.replace(spec, prefixes=spec.prefixes + ("frame_",))
            if spec.index == SEG_CUT
            else spec
            for spec in registries._SEGMENTS
        )
        with mock.patch.object(registries, "_SEGMENTS", moved):
            first, second = self._two_wave_seven_chunk_payloads()
            # The move landed: frames are in the hashed prefix now, not the slice.
            self.assertIn("frame_0001", first.segment(SEG_CUT).text)
            self.assertNotEqual(first.prefix_hash, second.prefix_hash)

    def test_moving_text_between_segments_changes_the_hash(self) -> None:
        """Index and name are hashed beside the text, so a rearrangement shows."""
        segments = [
            assembly.Segment(SEG_SYSTEM, "system", "AB", "never"),
            assembly.Segment(SEG_SOURCE, "source", "", "project"),
        ]
        moved = [
            assembly.Segment(SEG_SYSTEM, "system", "A", "never"),
            assembly.Segment(SEG_SOURCE, "source", "B", "project"),
        ]
        self.assertNotEqual(
            assembly._hash(segments, assembly.PREFIX_THROUGH),
            assembly._hash(moved, assembly.PREFIX_THROUGH),
        )


# --------------------------------------------------------------------------- #
# Images
# --------------------------------------------------------------------------- #

class TestImages(ContextTestCase):

    IMAGES = [(Path("assets/harbour.png"), "image/png")]

    def test_images_ride_at_waves_one_and_two(self) -> None:
        for wave in ("1", "2"):
            with self.subTest(wave=wave):
                payload = self.payload(Spec("cast_agent", wave), images=self.IMAGES)
                self.assertEqual(payload.images, self.IMAGES)

    def test_images_at_wave_three_raise(self) -> None:
        with self.assertRaises(ValueError) as caught:
            self.payload(Spec("chrono_agent", "3"), images=self.IMAGES)
        self.assertIn("waves 1 and 2", str(caught.exception))

    def test_images_are_refused_from_wave_two_point_five_onward(self) -> None:
        for wave in ("2.5", "3.5", "4", "5", "6", "7"):
            with self.subTest(wave=wave):
                with self.assertRaises(ValueError):
                    self.payload(Spec("some_agent", wave), images=self.IMAGES)

    def test_a_later_wave_with_no_images_is_fine_and_carries_none(self) -> None:
        payload = self.payload(Spec("frame_agent", "6"))
        self.assertEqual(payload.images, [])


# --------------------------------------------------------------------------- #
# Which registries a wave gets
# --------------------------------------------------------------------------- #

class TestWaveRegistries(ContextTestCase):

    def segments_at(self, wave: str) -> dict[float, str]:
        return {
            seg.index: seg.text
            for seg in wave_registries(self.store, wave, scope=None)
        }

    def test_wave_one_reads_no_registries_at_all(self) -> None:
        self.assertEqual(self.segments_at("1"), {})
        payload = self.payload(Spec("aesthetic_agent", "1"))
        # 2.5 is the run policy and 9.5 the role anchor: neither is a registry,
        # and both ride on every call in the system whatever the wave carries.
        self.assertEqual(
            self.indices(payload),
            [SEG_SYSTEM, SEG_SOURCE, SEG_POLICY, SEG_ROLE, SEG_MANDATE, SEG_ANCHOR],
        )

    def test_each_wave_gets_the_segments_context_assembly_lists(self) -> None:
        expected = {
            "1": [],
            "2": [SEG_WAVE1],
            "2.5": [SEG_WAVE1, SEG_WAVE2],
            # 2.7 reads the dialogue it walks the source against, and not its
            # own registry — the continuity lens does not read continuity.
            "2.7": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE],
            # From 3 on, story-space is in the payload. chrono is the first
            # consumer and the reason the segment exists.
            "3": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_CHOREOGRAPHY],
            "3.5": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_CHOREOGRAPHY, SEG_LENSES],
            "4": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_CHOREOGRAPHY, SEG_LENSES],
            "5": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_CHOREOGRAPHY, SEG_LENSES,
                  SEG_CUT],
            "6": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_CHOREOGRAPHY, SEG_LENSES,
                  SEG_CUT],
            "7": [SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_CHOREOGRAPHY, SEG_LENSES,
                  SEG_CUT],
        }
        for wave, indices in expected.items():
            with self.subTest(wave=wave):
                self.assertEqual(sorted(self.segments_at(wave)), indices)

    def test_an_agent_never_reads_the_namespace_it_is_writing(self) -> None:
        """Which is also what keeps a fan-out's prefix from moving under it.

        `arc_agent` fans out per character at 3.5. If segment 5 carried `arc_` at
        3.5, every call after the first would read the arcs the earlier calls had
        just written, and the prefix would differ on every one of them.
        """
        at_three_five = self.segments_at("3.5")[SEG_LENSES]
        self.assertIn("## chr_", at_three_five)
        self.assertNotIn("## arc_", at_three_five)

        at_four = self.segments_at("4")[SEG_LENSES]
        self.assertIn("## chr_", at_four)
        self.assertIn("## arc_", at_four)
        self.assertIn("arc_ren", at_four)

    def test_the_cut_so_far_grows_and_excludes_frames(self) -> None:
        at_five = self.segments_at("5")[SEG_CUT]
        self.assertIn("scene_0001", at_five)
        self.assertNotIn("## beat_", at_five)      # wave 5 is writing beats now
        self.assertNotIn("## frame_", at_five)

        at_seven = self.segments_at("7")[SEG_CUT]
        self.assertIn("## beat_", at_seven)
        # Frames are the per-chunk subject and arrive in the slice, never as a
        # registry repeated on every call.
        self.assertNotIn("## frame_", at_seven)
        self.assertNotIn("frame_0001", at_seven)

    def test_segment_4b_carries_both_dialogue_namespaces_and_never_merges_them(self) -> None:
        # At wave 3 only the extract exists: dlgx_agent runs at 3.2 and has not
        # been called yet, so printing "## dlgx_" here would tell wave 3 the
        # authored set is empty rather than that it does not exist.
        at_three = self.segments_at("3")[SEG_DIALOGUE]
        self.assertIn("## dlg_", at_three)
        self.assertIn("dlg_0001", at_three)
        self.assertNotIn("## dlgx_", at_three)

        # And dlgx_agent does not read its own registry at 3.2 either.
        self.assertNotIn("## dlgx_", self.segments_at("3.2")[SEG_DIALOGUE])

        # From 3.5 on it rides BESIDE the extract, as its own block. Empty on a
        # STRICT run, and readable as empty, which is how the tier is checked at
        # all — and never folded into one list, because a coverage read over a
        # merged list counts invented lines as source coverage.
        at_three_five = self.segments_at("3.5")[SEG_DIALOGUE]
        self.assertIn("## dlg_", at_three_five)
        self.assertIn("## dlgx_", at_three_five)
        self.assertLess(
            at_three_five.index("## dlg_"), at_three_five.index("## dlgx_")
        )


class TestSynopsis(ContextTestCase):
    """One reading of what the story is, carried once, reaching everybody.

    The four properties worth asserting are the four the design rests on: it is
    in the wave-1 block, it is invisible to the wave that writes it, it reaches
    the far end of the pipeline as well as the near end, and a run that has no
    synopsis renders without one rather than raising.
    """

    def segments_at(self, wave: str, *, scope: str | None = None) -> dict[float, str]:
        return {
            seg.index: seg.text
            for seg in wave_registries(self.store, wave, scope=scope)
        }

    def test_it_is_declared_at_wave_one_and_lands_in_the_wave_one_segment(self) -> None:
        self.assertEqual(canon.NAMESPACES["syn_"].wave, "1")
        self.assertIn("syn_", registries.WAVE_1_PREFIXES)
        # Derived from canon's own order rather than transcribed here, and first
        # in it: the synopsis is read for orientation before the four
        # world-register lenses are read for their content.
        self.assertEqual(registries.WAVE_1_PREFIXES[0], "syn_")
        self.assertEqual(
            registries.WAVE_1_PREFIXES, ("syn_", "aes_", "vis_", "cul_", "spc_")
        )
        block = self.segments_at("2")[SEG_WAVE1]
        self.assertIn("## syn_ — synopsis_agent, wave 1 — 1 declared", block)
        self.assertIn("syn_main", block)

    def test_the_wave_that_writes_it_cannot_read_it(self) -> None:
        # Wave 1 has no segment 3 at all, so all five lenses run blind to each
        # other exactly as their prompts promise.
        self.assertEqual(self.segments_at("1"), {})
        payload = self.payload(Spec("synopsis_agent", "1"))
        self.assertIsNone(payload.segment(SEG_WAVE1))

    def test_it_renders_once_and_reaches_wave_three_and_wave_seven_alike(self) -> None:
        for wave in ("3", "7"):
            with self.subTest(wave=wave):
                payload = self.payload(Spec("chrono_agent", wave))
                block = payload.segment(SEG_WAVE1)
                self.assertIsNotNone(block)
                self.assertIn("syn_main", block.text)
                # Once. A second copy would be a second account of one story in
                # one payload, which is the failure this lens is shaped around.
                self.assertEqual(payload.user.count("syn_main"), 1)
                self.assertEqual(payload.user.count("## syn_"), 1)

    def test_every_agent_from_wave_two_on_carries_it(self) -> None:
        for wave in ("2", "2.5", "3", "3.2", "3.5", "4", "5", "6", "7"):
            with self.subTest(wave=wave):
                self.assertIn("syn_main", self.segments_at(wave)[SEG_WAVE1])

    def test_it_is_scope_independent_and_reaches_every_cut(self) -> None:
        # Written with no scope, so `registry` returns it for every medium. One
        # synopsis serves the comic, the feature, the short and the trailer.
        for scope in ("full-feature", "short-film", "comic", "trailer"):
            with self.subTest(scope=scope):
                self.assertIn(
                    "syn_main", self.segments_at("4", scope=scope)[SEG_WAVE1]
                )

    def test_a_run_with_no_synopsis_renders_without_one(self) -> None:
        # Absent, not empty and not a raise. An older project, or a run whose
        # wave-1 call returned nothing usable, still assembles every payload
        # behind it — `_block` says the namespace is undeclared and the rest of
        # the ground is unaffected.
        empty = Store(Path(":memory:"), "no-synopsis")
        self.addCleanup(empty.close)
        empty.write_node(cid="aes_saltbleached", type="aes", wave="1",
                         authored_by="aesthetic_agent", run="run1",
                         fields={"register": "procedural"})
        payload = build(
            store=empty, grid=self.grid, agent=Spec("chrono_agent", "3"),
            policy=self.policy,
            role_prompt="# chrono_agent\nYou index things.",
            output_mandate="# OUTPUT\nReturn JSON.",
        )
        block = payload.segment(SEG_WAVE1)
        self.assertIsNotNone(block)
        self.assertIn("## syn_", block.text)
        self.assertIn("(nothing declared in this namespace)", block.text)
        self.assertNotIn("syn_main", block.text)
        self.assertIn("aes_saltbleached", block.text)

    def test_it_carries_no_coordinate_and_no_id(self) -> None:
        """The boundary, made structural rather than requested.

        A node with no coordinate cannot be resolved onto chrono's index, so it
        cannot be joined to, cited or argued with — which is the whole reason a
        whole-piece reading is safe to write upstream of the four lenses whose
        territory it brushes. The worked example is the artifact that has to hold
        the line, because it is the shape every call of this lens is taught.
        """
        example = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "agent_prompts" / "examples" / "synopsis_agent.json"
            ).read_text(encoding="utf-8")
        )
        (node,) = example["nodes"]
        self.assertEqual(node["cid"], "syn_main")
        self.assertEqual(example["edges"], [])
        for banned in ("evidence", "extent", "span", "kind", "edges"):
            self.assertNotIn(banned, node)
        # Its own id aside, no field names an id in any namespace — at wave 1
        # none of them exist yet — and no field carries a row coordinate.
        prose = json.dumps(
            {k: v for k, v in node.items() if k not in ("cid", "tags")}
        )
        self.assertEqual(canon.find_cids(prose), [])
        self.assertIsNone(re.search(r"\br\d{4}\b", prose))


# --------------------------------------------------------------------------- #
# Read full: complete, and in an order that does not move
# --------------------------------------------------------------------------- #

class TestSerialize(ContextTestCase):

    def test_a_registry_arrives_complete_and_untruncated(self) -> None:
        for n in range(2, 152):
            self.store.write_node(
                cid=f"dlg_{n:04d}", type="dlg", wave="2.5",
                authored_by="dialogue_agent", run="run1",
                fields={"speaker": "cast_ren", "text": f"line {n}"},
            )
        text = serialize(self.store, ("dlg_",), scope=None)
        self.assertIn("151 declared", text)
        for n in range(1, 152):
            self.assertIn(f"dlg_{n:04d}", text)

    def test_serialize_is_byte_stable_across_calls(self) -> None:
        prefixes = ("cast_", "prop_", "dlg_")
        first = serialize(self.store, prefixes, scope=None)
        second = serialize(self.store, prefixes, scope=None)
        self.assertEqual(first, second)

    def test_ordinal_namespaces_order_by_ordinal_not_by_cid(self) -> None:
        """Zero-padding usually makes the two agree; a malformed id is where the
        difference shows, and the malformed id still appears rather than being
        dropped for being unreadable."""
        self.store.write_node(cid="dlg_00011", type="dlg", wave="2.5",
                              authored_by="dialogue_agent", run="run1", fields={})
        self.store.write_node(cid="dlg_0002", type="dlg", wave="2.5",
                              authored_by="dialogue_agent", run="run1", fields={})
        text = serialize(self.store, ("dlg_",), scope=None)
        self.assertLess(text.index("dlg_0002"), text.index("dlg_00011"))

    def test_fields_keep_the_order_the_agent_wrote_them_in(self) -> None:
        self.store.write_node(
            cid="loc_harbour", type="loc", wave="2", authored_by="location_agent",
            run="run1", fields={"zebra": 1, "apple": 2, "middle": 3},
        )
        text = serialize(self.store, ("loc_",), scope=None)
        self.assertLess(text.index("zebra"), text.index("apple"))
        self.assertLess(text.index("apple"), text.index("middle"))

    def test_an_empty_namespace_says_so_rather_than_disappearing(self) -> None:
        text = serialize(self.store, ("fac_",), scope=None)
        self.assertIn("## fac_", text)
        self.assertIn("0 declared", text)
        self.assertIn("nothing declared", text)

    def test_a_prefix_canon_does_not_own_is_reported_not_dropped(self) -> None:
        text = serialize(self.store, ("nope_",), scope=None)
        self.assertIn("## nope_", text)
        self.assertIn("no namespace", text)

    def test_the_guid_never_reaches_the_payload(self) -> None:
        node = self.store.node("cast_ren")
        text = serialize(self.store, ("cast_",), scope=None)
        self.assertIn("cast_ren", text)
        self.assertNotIn(node.guid, text)

    def test_a_stale_node_says_it_is_stale(self) -> None:
        self.store.flag_stale(
            [("cast_ren", "cul_harbour_idiom changed")], author="agent:x", run="run1"
        )
        text = serialize(self.store, ("cast_",), scope=None)
        self.assertIn("stale: cul_harbour_idiom changed", text)


# --------------------------------------------------------------------------- #
# The slice is not a ranking
# --------------------------------------------------------------------------- #

class TestSlice(ContextTestCase):

    def test_the_slice_is_carried_verbatim(self) -> None:
        given = "chr_0001 chr_0002\n\n  ragged   spacing kept  "
        payload = self.payload(Spec("beat_agent", "5"), slice_text=given)
        self.assertIn(given, payload.user)

    def test_the_source_is_never_trimmed_for_a_later_wave(self) -> None:
        early = self.payload(Spec("aesthetic_agent", "1"))
        late = self.payload(Spec("blocking_agent", "7"))
        self.assertEqual(
            early.segment(SEG_SOURCE).text, late.segment(SEG_SOURCE).text
        )
        self.assertIn("r0003|", early.segment(SEG_SOURCE).text)


# --------------------------------------------------------------------------- #
# The working set — a join over the store, and never a search
# --------------------------------------------------------------------------- #

class TestWorkingSet(unittest.TestCase):
    """`working_set.resolve` on its own, where the two hops can be seen apart.

    The runner test proves segment 9 carries the result and still hashes one
    prefix. What is proved here is the shape of the walk itself, because both of
    its failure modes are quiet: a hop that is too narrow leaves an agent
    composing against ids, and a hop that is too wide hands one scene the whole
    manuscript with the registries paid for twice.
    """

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        write = self.store.write_node
        write(cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
              run="run1", fields={"name": "Ren"})
        write(cid="cast_sett", type="cast", wave="2", authored_by="cast_agent",
              run="run1", fields={"name": "Sett"})
        write(cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"}, body="cast_ren turns")
        write(cid="chr_0009", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"}, body="cast_ren, much later")
        # `mov_` is owned by `chr_`, and its FIELD NAME opens with that prefix.
        write(cid="mov_chr_0001_0001", type="mov", wave="3.5",
              authored_by="movement_action_agent", run="run1",
              fields={"chr_events": ["chr_0001"], "actors": ["cast_ren"]})
        write(cid="mov_chr_0009_0001", type="mov", wave="3.5",
              authored_by="movement_action_agent", run="run1",
              fields={"chr_events": ["chr_0009"], "actors": ["cast_ren"]})
        # `state_` is owned by `cast_`, and names the `chr_` that caused it.
        write(cid="state_ren_oilskin", type="state", wave="3.5",
              authored_by="states_agent", run="run1",
              fields={"cast_id": "cast_ren", "cause": "she went out at chr_0009"})
        write(cid="state_sett_dry", type="state", wave="3.5",
              authored_by="states_agent", run="run1",
              fields={"cast_id": "cast_sett"})
        write(cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
              run="run1", fields={"events": ["chr_0001"],
                                  "cast_present": ["cast_ren"]})

    def resolve(self, *prefixes: str, hops: int = 3):
        return working_set.resolve(
            self.store, [self.store.node("scene_0001")],
            prefixes=prefixes, scope=None, max_hops=hops,
        )

    def cids(self, *prefixes: str) -> list[str]:
        return [node.cid for node in self.resolve(*prefixes).nodes]

    def test_a_forward_hop_follows_an_id_the_slice_wrote(self) -> None:
        self.assertEqual(self.cids("chr_"), ["chr_0001"])

    def test_a_reverse_hop_follows_the_ownership_the_canon_declares(self) -> None:
        # `mov_` hangs off `chr_`, `state_` off `cast_`; the scene names both
        # owners and neither of the owned ids.
        self.assertEqual(self.cids("mov_"), ["mov_chr_0001_0001"])
        self.assertEqual(self.cids("state_"), ["state_ren_oilskin"])

    def test_a_field_name_that_reads_as_a_cid_owns_nothing(self) -> None:
        """`chr_events` is the key on every `mov_` and `find_cids` sees a `chr_`.

        Matched on the prefix alone, every motion in the piece hangs off every
        chunk. Matched against declared handles, a field name joins nothing —
        and is not reported as a missing id either.
        """
        found = self.resolve("mov_", "chr_")
        self.assertNotIn("mov_chr_0009_0001", [node.cid for node in found.nodes])
        self.assertNotIn("chr_events", found.unresolved)

    def test_a_forward_hop_does_not_become_a_new_place_to_search_from(self) -> None:
        """`state_ren_oilskin` names `chr_0009` in prose, so the event resolves.

        The event is a pointer this agent's own material wrote and following it
        is the job. Treating it as a new owner and collecting every motion that
        hangs off it is a search — it is how one scene's wardrobe came back
        holding motions from the far end of the piece.
        """
        found = self.resolve("state_", "chr_", "mov_")
        cids = [node.cid for node in found.nodes]
        self.assertIn("chr_0009", cids)
        self.assertNotIn("mov_chr_0009_0001", cids)

    def test_the_root_is_a_seed_and_never_a_result(self) -> None:
        self.assertNotIn("scene_0001", self.cids("scene_", "chr_"))

    def test_the_order_is_the_roster_s_then_the_registry_s(self) -> None:
        self.assertEqual(
            self.cids("mov_", "chr_"), ["mov_chr_0001_0001", "chr_0001"]
        )
        self.assertEqual(
            self.cids("chr_", "mov_"), ["chr_0001", "mov_chr_0001_0001"]
        )

    def test_a_named_input_is_not_a_namespace_and_is_dropped(self) -> None:
        self.assertEqual(
            working_set.prefixes_for(("source", "chr_", "scope", "mov_")),
            ("chr_", "mov_"),
        )

    def test_an_id_no_node_declares_is_reported_once_and_never_renamed(self) -> None:
        self.store.write_node(
            cid="beat_0001", type="beat", wave="5", authored_by="beat_agent",
            run="run1",
            fields={"scene_id": "scene_0001", "events": [{"evt_id": "evt_0001"}]},
        )
        found = self.resolve("beat_", "evt_")
        self.assertEqual([node.cid for node in found.nodes], ["beat_0001"])
        self.assertEqual(found.unresolved, ["evt_0001"])
        # And the store is untouched: reporting is not repairing.
        self.assertIsNone(self.store.node("evt_0001"))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
