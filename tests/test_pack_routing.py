"""Seat-7 routing of the scope and creative-freedom packs.

The packs are assembly, not shared-cache material. Seats 1–6 stay byte-identical
across a wave; named agents attach the right pack(s) in segment 7; unnamed
agents — including dialogue_agent — still assemble and still run, with neither
pack. Density bands stay in the policy block.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from storyatom.agents.roles import (
    BOTH_PACKS_AGENTS,
    FREEDOM_ONLY_AGENTS,
    FREEDOM_PACK,
    SCOPE_PACK,
    default_prompts,
    seat7_packs,
)
from storyatom.context import (
    SEG_ASK,
    SEG_CUT,
    SEG_MANDATE,
    SEG_POLICY,
    SEG_ROLE,
    build,
)
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS, agents_for


SOURCE = (
    "Ren stood on the dock and watched the lantern gutter out.\n"
    "Sett came up behind her with the ledger under his arm.\n"
    '"Get off my dock," she said.\n'
)
FREEDOM_HEADER = "CREATIVE FREEDOM = BALANCED"
SCOPE_HEADERS = (
    "SCOPE = FULL-FEATURE",
    "SCOPE = FEATURE-LENGTH",
    "SCOPE = SHORT-FILM",
    "SCOPE = COMIC",
    "SCOPE = TRAILER",
)
DENSITY_HEADING = "## Density band — for container authors only (waves 4–6)"


class PackRoutingTableTests(unittest.TestCase):
    def test_every_named_agent_is_on_the_roster(self) -> None:
        missing = (FREEDOM_ONLY_AGENTS | BOTH_PACKS_AGENTS) - set(AGENTS)
        self.assertEqual(missing, set())

    def test_the_two_lists_do_not_overlap(self) -> None:
        self.assertEqual(FREEDOM_ONLY_AGENTS & BOTH_PACKS_AGENTS, set())

    def test_freedom_only_table(self) -> None:
        expected = {
            "synopsis_agent",
            "aesthetic_agent",
            "visuals_agent",
            "cultures_agent",
            "species_agent",
            "cast_agent",
            "location_agent",
            "prop_agent",
            "body_roster_agent",
        }
        self.assertEqual(set(FREEDOM_ONLY_AGENTS), expected)
        for name in expected:
            with self.subTest(agent=name):
                self.assertEqual(seat7_packs(name), frozenset({FREEDOM_PACK}))

    def test_both_packs_table(self) -> None:
        expected = {
            "thematic_agent",
            "chrono_agent",
            "dlgx_agent",
            "movement_action_agent",
        }
        self.assertEqual(set(BOTH_PACKS_AGENTS), expected)
        for name in expected:
            with self.subTest(agent=name):
                self.assertEqual(
                    seat7_packs(name), frozenset({SCOPE_PACK, FREEDOM_PACK})
                )

    def test_unnamed_agents_get_neither_pack(self) -> None:
        unnamed = [
            name
            for name in AGENTS
            if name not in FREEDOM_ONLY_AGENTS and name not in BOTH_PACKS_AGENTS
        ]
        self.assertIn("dialogue_agent", unnamed)
        self.assertGreater(len(unnamed), 4)
        for name in unnamed:
            with self.subTest(agent=name):
                self.assertEqual(seat7_packs(name), frozenset())


class PackAttachmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.prompts = default_prompts()
        self.policy = resolve_policy("balanced", "full-feature")

    def segment7(self, agent: str) -> str:
        return self.prompts.role_prompt(agent, self.policy)

    def test_freedom_only_agent_does_not_see_the_scope_pack(self) -> None:
        text = self.segment7("synopsis_agent")
        self.assertIn(FREEDOM_HEADER, text)
        for header in SCOPE_HEADERS:
            self.assertNotIn(header, text)

    def test_both_packs_agent_sees_scope_and_freedom(self) -> None:
        text = self.segment7("chrono_agent")
        self.assertIn(FREEDOM_HEADER, text)
        self.assertIn("SCOPE = FULL-FEATURE", text)
        self.assertIn("SCOPE = FEATURE-LENGTH", text)

    def test_the_two_cases_do_not_see_each_other(self) -> None:
        """One freedom-only seat and one both-packs seat are different attachments."""
        freedom_only = self.segment7("synopsis_agent")
        both = self.segment7("chrono_agent")
        self.assertIn(FREEDOM_HEADER, freedom_only)
        self.assertNotIn("SCOPE = FULL-FEATURE", freedom_only)
        self.assertIn(FREEDOM_HEADER, both)
        self.assertIn("SCOPE = FULL-FEATURE", both)
        self.assertNotEqual(freedom_only, both)

    def test_unnamed_dialogue_agent_sees_neither_pack_and_still_assembles(self) -> None:
        text = self.segment7("dialogue_agent")
        self.assertIn("Extract every saying the source reports", text)
        self.assertIn("# THE STANDING INSTRUCTION", text)
        self.assertNotIn(FREEDOM_HEADER, text)
        for header in SCOPE_HEADERS:
            self.assertNotIn(header, text)
        self.assertIn("dialogue_agent", AGENTS)
        dispatched = [spec.name for spec in agents_for("2.5", self.policy)]
        self.assertIn("dialogue_agent", dispatched)

    def test_skip_does_not_paste_a_pack_into_1_role(self) -> None:
        """A skipped pack is missing from assembly, not copied into the role file."""
        for name in ("dialogue_agent", "synopsis_agent", "chrono_agent"):
            with self.subTest(agent=name):
                role = self.prompts.role_path(name).read_text(encoding="utf-8")
                self.assertNotIn(FREEDOM_HEADER, role)
                for header in SCOPE_HEADERS:
                    self.assertNotIn(header, role)
                blob = self.prompts.role_text(name) or ""
                self.assertNotIn(FREEDOM_HEADER, blob)
                for header in SCOPE_HEADERS:
                    self.assertNotIn(header, blob)


class SharedCacheIsolationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.grid = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        self.policy = resolve_policy(
            "balanced", "full-feature", project="harbour", run="run1"
        )

    def payload(self, name: str):
        return build(
            store=self.store,
            grid=self.grid,
            agent=AGENTS[name],
            policy=self.policy,
        )

    def shared_text(self, payload) -> str:
        return "\n".join(
            seg.text for seg in payload.segments if seg.index <= SEG_CUT
        )

    def test_packs_are_absent_from_seats_one_through_six(self) -> None:
        for name in ("synopsis_agent", "chrono_agent", "dialogue_agent"):
            with self.subTest(agent=name):
                payload = self.payload(name)
                shared = self.shared_text(payload)
                self.assertNotIn(FREEDOM_HEADER, shared)
                for header in SCOPE_HEADERS:
                    self.assertNotIn(header, shared)
                policy = payload.segment(SEG_POLICY)
                self.assertIsNotNone(policy)
                assert policy is not None
                self.assertLess(policy.index, SEG_CUT)

    def test_density_bands_remain_in_the_shared_policy_block(self) -> None:
        payload = self.payload("dialogue_agent")
        policy = payload.segment(SEG_POLICY)
        self.assertIsNotNone(policy)
        assert policy is not None
        self.assertIn(DENSITY_HEADING, policy.text)
        self.assertIn("### For scene_agent / page_agent / cuts_agent (wave 4)", policy.text)
        self.assertRegex(policy.text, r"\*\*\d+–\d+\*\*")

    def test_skipping_a_pack_does_not_slide_later_seats(self) -> None:
        """Seat 7 is shorter when a pack is omitted; 8+ keep their indices."""
        for name in ("dialogue_agent", "synopsis_agent", "chrono_agent"):
            with self.subTest(agent=name):
                payload = self.payload(name)
                self.assertEqual(payload.segment(SEG_POLICY).index, SEG_POLICY)
                self.assertEqual(payload.segment(SEG_ROLE).index, SEG_ROLE)
                self.assertEqual(payload.segment(SEG_MANDATE).index, SEG_MANDATE)
                self.assertLess(payload.segment(SEG_POLICY).index, SEG_CUT)
                self.assertGreater(payload.segment(SEG_MANDATE).index, SEG_ROLE)
                self.assertIsNone(payload.segment(SEG_ASK))

    def test_same_wave_agents_still_share_the_cache_when_packs_differ(self) -> None:
        chrono = self.payload("chrono_agent")
        lore = self.payload("lore_agent")
        self.assertEqual(chrono.shared_prefix_hash, lore.shared_prefix_hash)
        self.assertNotEqual(chrono.prefix_hash, lore.prefix_hash)
        self.assertIn(FREEDOM_HEADER, chrono.segment(SEG_ROLE).text)
        self.assertIn("SCOPE = FULL-FEATURE", chrono.segment(SEG_ROLE).text)
        self.assertNotIn(FREEDOM_HEADER, lore.segment(SEG_ROLE).text)
        self.assertNotIn("SCOPE = FULL-FEATURE", lore.segment(SEG_ROLE).text)


if __name__ == "__main__":
    unittest.main()
