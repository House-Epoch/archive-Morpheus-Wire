"""Frame budget is form data; only scene_agent is seated for it."""

from __future__ import annotations

import unittest

from storyatom.agents.roles import default_prompts, receives_frame_budget
from storyatom.policy import resolve_policy

BUDGET_HEADING = "## THE FRAME BUDGET — 24 frames"


class FrameBudgetSeatingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.prompts = default_prompts()

    def policy(self, *, frame_budget: int = 24, scope: str = "short-film"):
        return resolve_policy(
            "balanced",
            scope,
            project="harbour",
            run="run1",
            frame_budget=frame_budget,
        )

    def test_only_scene_agent_is_seated(self) -> None:
        self.assertTrue(receives_frame_budget("scene_agent"))
        for agent in ("chrono_agent", "beat_agent", "frame_agent", "dlgx_agent"):
            with self.subTest(agent=agent):
                self.assertFalse(receives_frame_budget(agent))

    def test_shared_directive_never_carries_the_budget_section(self) -> None:
        policy = self.policy(frame_budget=24)
        self.assertNotIn("## THE FRAME BUDGET", policy.directive_block(source_rows=10))

    def test_scene_role_prompt_carries_the_budget(self) -> None:
        policy = self.policy(frame_budget=24)
        scene = self.prompts.role_prompt("scene_agent", policy)
        chrono = self.prompts.role_prompt("chrono_agent", policy)
        beat = self.prompts.role_prompt("beat_agent", policy)
        self.assertIn(BUDGET_HEADING, scene)
        self.assertIn("showcase_chr_ids", scene)
        self.assertNotIn("## THE FRAME BUDGET —", chrono)
        self.assertNotIn("## THE FRAME BUDGET —", beat)

    def test_no_budget_means_empty_seat_block(self) -> None:
        policy = self.policy(frame_budget=0)
        self.assertEqual(policy.frame_budget_block(), "")
        scene = self.prompts.role_prompt("scene_agent", policy)
        self.assertNotIn("## THE FRAME BUDGET —", scene)

    def test_film_seat_names_showcase_handoff(self) -> None:
        block = self.policy().frame_budget_block(source_rows=10)
        self.assertIn("author `showcase_chr_ids[]`", block)
        self.assertIn("never removes a `chr_` from the complete `events[]`", block)
        self.assertIn("not a mandatory landing spot or gate", block)

    def test_non_film_seat_keeps_caps_nothing_contract(self) -> None:
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                policy = self.policy(scope=scope, frame_budget=24)
                self.assertFalse(policy.allows_beat_budget())
                self.assertEqual(policy.beat_allowance_block(1), "")
                self.assertIn(
                    "This budget caps nothing on this scope",
                    policy.frame_budget_block(source_rows=10),
                )
                self.assertNotIn(
                    "## THE FRAME BUDGET",
                    policy.directive_block(source_rows=10),
                )


if __name__ == "__main__":
    unittest.main()
