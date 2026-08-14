"""The per-scene beat allowance, from the budget to the one call that spends it.

`tests/test_budget.py` proves the arithmetic. This proves the delivery, and the
three properties it proves are the ones that are silent when they break:

1. **It renders once, in the wave-5 call, and nowhere else.** The allowance is
   the only cap a frame budget sets. A second statement of it anywhere — in the
   resolved run policy, in another agent's payload — is two answers to the one
   question an agent is held to, and a reader who sees both picks one.
2. **It is absent where no budget was submitted.** Nothing is capped then, and a
   rendered zero reads as a cap of nothing rather than as no cap at all.
3. **It divides by the scenes wave 4 actually made.** A divisor taken from the
   scene band instead would hand every call an allowance that no scene in the
   piece is a share of, and every call would report having held it.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.budget import derive
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import SCOPE_KEYS, resolve_policy, resolve_scope
from storyatom.store.db import Store
from storyatom.waves.runner import WaveRunner
from storyatom.waves.spec import AGENTS

from tests.test_wave_runner import FakeClient, FakePool, StubPrompts, answer

SOURCE = (
    "Ren stood on the dock and watched the lantern gutter out.\n"
    "Sett came up behind her with the ledger under his arm.\n"
    '"Get off my dock," she said.\n'
)

HEADING = "## YOUR BEAT ALLOWANCE FOR THIS SCENE"


class AllowanceTestCase(unittest.TestCase):
    """One store, some scenes, and whatever the wave-5 call was actually sent."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-allowance-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = Store(self.tmp / "store.db", "harbour")
        self.addCleanup(self.store.close)
        self.grid = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])

    def policy(self, *, frame_budget: int = 400, scope: str = "feature-length"):
        return resolve_policy(
            "balanced", scope, project="harbour", run="run1", frame_budget=frame_budget
        )

    def seed_scenes(self, count: int, *, scope: str = "feature-length") -> None:
        for n in range(1, count + 1):
            self.store.write_node(
                cid=f"scene_{n:04d}", type="scene", wave="4",
                authored_by="scene_agent", run="run1", scope=scope,
                fields={"events": ["chr_0001"]},
            )

    def prompts_for(self, agent: str, *, policy) -> list[str]:
        """Every user prompt this agent's fan-out was sent."""
        client = FakeClient(lambda n, user: answer([{"cid": f"beat_scene_0001_{n:04d}"}]))
        runner = WaveRunner(
            store=self.store,
            grid=self.grid,
            policy=policy,
            client_pool=FakePool(client, max_concurrency=8, gate_waves=()),
            prompts=StubPrompts(),
        )
        asyncio.run(runner.run_agent(AGENTS[agent]))
        return [user for _system, user in client.prompts]


class ItRendersOnceInTheBeatCall(AllowanceTestCase):

    def test_the_beat_call_carries_it(self) -> None:
        self.seed_scenes(19)
        prompts = self.prompts_for("beat_agent", policy=self.policy())
        self.assertEqual(len(prompts), 19)
        for user in prompts:
            self.assertEqual(user.count(HEADING), 1)

    def test_the_run_policy_block_does_not(self) -> None:
        """Segment 2.5 is the cached prefix and the divisor does not exist yet."""
        block = self.policy().directive_block(source_rows=1503)
        self.assertNotIn(HEADING, block)
        self.assertNotIn("YOUR BEAT ALLOWANCE", block)

    def test_no_other_agent_is_handed_it(self) -> None:
        """A number addressed to somebody else is a number that gets adopted."""
        self.seed_scenes(4)
        for agent in ("chrono_agent", "scene_agent"):
            with self.subTest(agent=agent):
                for user in self.prompts_for(agent, policy=self.policy()):
                    self.assertNotIn(HEADING, user)

    def test_only_a_scope_s_own_wave5_agent_can_ever_be_handed_it(self) -> None:
        """The structural half of "nobody else gets it", which the fan-out
        tests cannot reach.

        `frame_agent` is the agent this matters most for and it is the one a
        payload test cannot check: its wave-6 fan-out needs a seeded chunking
        to assemble at all, so an empty run would pass this vacuously. The
        emitter's whole condition is `spec.name == scope.wave5_agent`, so the
        honest assertion is that no scope in the table names a wave-5 agent
        that could put this figure in front of wave 6 or wave 3.
        """
        wave5 = {resolve_scope(key).wave5_agent for key in SCOPE_KEYS} - {None}
        self.assertEqual(wave5, {"beat_agent", "panel_agent"})
        for agent in ("frame_agent", "chrono_agent", "scene_agent", "cuts_agent"):
            with self.subTest(agent=agent):
                self.assertNotIn(agent, wave5)

    def test_the_comic_wave5_agent_is_named_but_still_handed_nothing(self) -> None:
        """`panel_agent` IS comic's wave 5, so the name check alone is not enough.

        It is the one agent that passes the emitter's condition and must still
        get an empty block — a `panel_` is the drawn image, banded 1–1, and
        three quarters of a frame budget in panels would contradict that.
        """
        policy = self.policy(scope="comic")
        self.assertEqual(policy.scope.wave5_agent, "panel_agent")
        self.assertFalse(policy.allows_beat_budget())
        self.assertEqual(policy.beat_allowance_block(19), "")

    def test_the_budget_section_points_at_the_cap_without_stating_it(self) -> None:
        """The prefix says where the cap is; only the slice says how big it is."""
        block = self.policy().directive_block(source_rows=1503)
        self.assertIn("The cap is on `beat_`, at wave 5", block)
        self.assertIn("`beat_agent`'s — one allowance per scene", block)
        self.assertIn("That is the only cap this budget sets", block)
        # Wave 3 is told to aim at the piece; the hard allowance stays at wave 5.
        self.assertIn("The index at wave 3 aims at this piece.", block)


class ItIsAbsentWithNoBudget(AllowanceTestCase):

    def test_no_budget_renders_no_allowance(self) -> None:
        self.seed_scenes(19)
        for user in self.prompts_for("beat_agent", policy=self.policy(frame_budget=0)):
            self.assertNotIn(HEADING, user)

    def test_the_block_is_empty_rather_than_zero(self) -> None:
        self.assertEqual(self.policy(frame_budget=0).beat_allowance_block(19), "")
        self.assertEqual(self.policy(frame_budget=0).beat_allowance(19), 0.0)

    def test_no_scenes_is_no_allowance_and_never_a_division_by_zero(self) -> None:
        self.assertEqual(self.policy().beat_allowance_block(0), "")
        self.assertEqual(self.policy().beat_allowance(0), 0.0)

    def test_a_scope_the_budget_does_not_cap_gets_nothing(self) -> None:
        """Comic's wave-5 unit is the drawn image; trailer has no wave 5."""
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                policy = self.policy(scope=scope)
                self.assertFalse(policy.allows_beat_budget())
                self.assertEqual(policy.beat_allowance_block(19), "")
                self.assertIn(
                    "This budget caps nothing on this scope",
                    policy.directive_block(source_rows=1503),
                )


class ItDividesByTheScenesThatExist(AllowanceTestCase):

    def test_the_divisor_is_counted_not_predicted(self) -> None:
        """19 scenes in the store, and 19 is what the arithmetic divides by.

        The scene band for this scope is 24–70 at this source length. If the
        divisor were ever taken from a band, this is where it would show.
        """
        self.seed_scenes(19)
        policy = self.policy()
        band = policy.band("scene", source_rows=len(self.grid.rows))
        self.assertNotEqual(band.floor, 19)

        user = self.prompts_for("beat_agent", policy=policy)[0]
        self.assertIn("Wave 4 cut **19 scenes**", user)
        self.assertIn(f"{derive(400).beats_total} / 19", user)
        self.assertNotIn(f"/ {band.floor}", user)

    def test_a_different_scene_count_moves_the_figure(self) -> None:
        self.seed_scenes(6)
        user = self.prompts_for("beat_agent", policy=self.policy())[0]
        expected = derive(400).beats_per_scene(6)
        self.assertIn("Wave 4 cut **6 scenes**", user)
        self.assertIn(f"**{expected:.1f} beats** for this", user)

    def test_the_arithmetic_is_the_budget_modules_own(self) -> None:
        for scenes in (1, 6, 19, 70):
            with self.subTest(scenes=scenes):
                self.assertAlmostEqual(
                    self.policy().beat_allowance(scenes),
                    derive(400).beats_per_scene(scenes),
                    places=9,
                )

    def test_the_block_shows_the_division_it_did(self) -> None:
        """A number with its arithmetic beside it is checkable; one alone is not."""
        block = self.policy().beat_allowance_block(19)
        budget = derive(400)
        self.assertIn(f"400 frames x {budget.beat_share:g}", block)
        self.assertIn(f"**{budget.beats_total} beats** for the whole piece", block)
        self.assertIn("actually made", block)

    def test_it_is_named_an_average_and_not_a_quota(self) -> None:
        block = self.policy().beat_allowance_block(19)
        self.assertIn("never a quota", block)
        self.assertIn("earns more than its share", block)
        self.assertIn("flat while sitting inside every number it was given", block)


class TheBeatBandDefersToIt(AllowanceTestCase):
    """Two answers to "how many beats in this scene" is the defect to avoid."""

    def test_a_budget_supersedes_the_beat_band(self) -> None:
        policy = self.policy()
        self.assertIn("beat", policy.superseded_bands())
        block = policy.directive_block(source_rows=1503)
        self.assertIn("Beats in one scene: **superseded", block)
        self.assertNotIn("Beats in one scene: **5–14**", block)

    def test_with_no_budget_the_band_governs_as_it_always_did(self) -> None:
        policy = self.policy(frame_budget=0)
        self.assertEqual(policy.superseded_bands(), ())
        self.assertIn(
            "Beats in one scene: **5–14**", policy.directive_block(source_rows=1503)
        )


if __name__ == "__main__":
    unittest.main()
