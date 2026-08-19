"""The guide authors a scene showcase without changing the full partition."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves.runner import WaveRunner
from storyatom.waves.spec import AGENTS

from tests.test_wave_runner import FakeClient, FakePool, StubPrompts, answer

SOURCE = "Ren watches the lantern.\nSett carries the ledger.\n"
HEADING = "## GLOBAL FRAME-BUDGET ORIENTATION"


class AuthoredAllocationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-allocation-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = Store(self.tmp / "store.db", "harbour")
        self.addCleanup(self.store.close)
        self.grid = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])

    def policy(self, *, frame_budget: int = 24, scope: str = "short-film"):
        return resolve_policy(
            "balanced", scope, project="harbour", run="run1",
            frame_budget=frame_budget,
        )

    def seed_scene(self) -> None:
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4",
            authored_by="scene_agent", run="run1", scope="short-film",
            fields={"events": ["chr_0001", "chr_0002"],
                    "showcase_chr_ids": ["chr_0001"]},
        )

    def scene_prompt(self, *, frame_budget: int) -> str:
        client = FakeClient(
            lambda _n, _user: answer([{
                "cid": "scene_0001",
                "events": ["chr_0001", "chr_0002"],
                "showcase_chr_ids": ["chr_0001"],
            }])
        )
        runner = WaveRunner(
            store=self.store,
            grid=self.grid,
            policy=self.policy(frame_budget=frame_budget),
            client_pool=FakePool(client, max_concurrency=1, gate_waves=()),
            prompts=StubPrompts(),
        )
        asyncio.run(runner.run_agent(AGENTS["scene_agent"]))
        return client.prompts[0][1]

    def beat_prompt(self, *, frame_budget: int = 24) -> str:
        self.seed_scene()
        client = FakeClient(
            lambda _n, _user: answer([{"cid": "beat_scene_0001_0001"}])
        )
        runner = WaveRunner(
            store=self.store,
            grid=self.grid,
            policy=self.policy(frame_budget=frame_budget),
            client_pool=FakePool(client, max_concurrency=1, gate_waves=()),
            prompts=StubPrompts(),
        )
        asyncio.run(runner.run_agent(AGENTS["beat_agent"]))
        return client.prompts[0][1]

    def test_policy_names_the_agent_owned_guide_chain(self) -> None:
        block = self.policy().directive_block(source_rows=len(self.grid.rows))
        self.assertIn("authors `showcase_chr_ids[]`", block)
        self.assertIn("never removes a `chr_` from the complete `events[]`", block)
        self.assertIn("THE FRAME BUDGET — 24 frames", block)
        self.assertIn("orientation is not a scene allocation", block)
        self.assertIn("not a mandatory landing spot or gate", block)
        self.assertNotIn("budget is a target and it is never a gate", block)
        self.assertNotIn("one frame per beat plus a second", block)

    def test_neutral_orientation_reaches_the_beat_call_with_authored_showcase(self) -> None:
        prompt = self.beat_prompt()
        self.assertEqual(prompt.count(HEADING), 1)
        self.assertNotIn("frame_count_guide", prompt)
        self.assertIn("whole-piece guide is 24 frames", prompt)
        self.assertIn("neutral arithmetic is about 24.0 frames per scene", prompt)
        self.assertIn("not a cap, quota, authored allocation, or field", prompt)
        self.assertIn("showcase_chr_ids", prompt)
        self.assertIn("chr_0001", prompt)

    def test_numeric_guide_asks_scene_for_approximate_best_moments(self) -> None:
        prompt = self.scene_prompt(frame_budget=24)
        self.assertIn("submitted whole-piece guide is 24 frames", prompt)
        self.assertIn("approximately the strongest story-bearing chr_ moments", prompt)
        self.assertIn("not an exact quota", prompt)
        self.assertIn("partition every authored chr_ exactly once", prompt)

    def test_auto_asks_scene_to_show_every_partitioned_event(self) -> None:
        prompt = self.scene_prompt(frame_budget=0)
        self.assertIn("No frame guide was submitted (auto)", prompt)
        self.assertIn("exact copy of that scene's complete events[]", prompt)

    def test_no_budget_emits_no_exact_total_section(self) -> None:
        prompt = self.beat_prompt(frame_budget=0)
        self.assertNotIn(HEADING, prompt)
        self.assertEqual(self.policy(frame_budget=0).beat_allowance_block(1), "")

    def test_no_scenes_emits_no_total_section(self) -> None:
        self.assertEqual(self.policy().beat_allowance_block(0), "")

    def test_non_film_scopes_keep_their_existing_contract(self) -> None:
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                policy = self.policy(scope=scope)
                self.assertFalse(policy.allows_beat_budget())
                self.assertEqual(policy.beat_allowance_block(1), "")
                self.assertIn(
                    "This budget caps nothing on this scope",
                    policy.directive_block(source_rows=len(self.grid.rows)),
                )


if __name__ == "__main__":
    unittest.main()
