"""Frame budget is form data; only scene_agent is seated for it.

Under CREATIVE the same integer is a story-size commission for the agents
that author the index. Scene still grounds container selection to that
budget. Neither block is shared-prefix.
"""

from __future__ import annotations

import unittest

from storyatom.agents.roles import (
    default_prompts,
    receives_frame_budget,
    receives_story_size,
)
from storyatom.policy import resolve_policy

BUDGET_HEADING = "## THE FRAME BUDGET — 24 frames"
SIZE_HEADING = "## THE COMMISSIONED SIZE — 24 frames"


class FrameBudgetSeatingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.prompts = default_prompts()

    def policy(
        self,
        *,
        frame_budget: int = 24,
        scope: str = "short-film",
        freedom: str = "balanced",
    ):
        return resolve_policy(
            freedom,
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

    def test_story_size_seats_on_index_authors_only(self) -> None:
        for agent in ("synopsis_agent", "thematic_agent", "chrono_agent"):
            with self.subTest(agent=agent):
                self.assertTrue(receives_story_size(agent))
        for agent in ("scene_agent", "beat_agent", "cast_agent", "dlgx_agent"):
            with self.subTest(agent=agent):
                self.assertFalse(receives_story_size(agent))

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
        # BALANCED never treats a picture count as a generation target.
        self.assertNotIn("## THE COMMISSIONED SIZE —", chrono)
        self.assertNotIn("## THE COMMISSIONED SIZE —", scene)

    def test_creative_index_authors_receive_commissioned_size(self) -> None:
        policy = self.policy(frame_budget=24, freedom="creative")
        for agent in ("synopsis_agent", "thematic_agent", "chrono_agent"):
            with self.subTest(agent=agent):
                text = self.prompts.role_prompt(agent, policy)
                self.assertIn(SIZE_HEADING, text)
                self.assertIn("24 distinct happenings", text)
                self.assertNotIn("## THE FRAME BUDGET —", text)
        scene = self.prompts.role_prompt("scene_agent", policy)
        self.assertIn(BUDGET_HEADING, scene)
        self.assertIn("Ground the selection to the budget", scene)
        self.assertNotIn("## THE COMMISSIONED SIZE —", scene)

    def test_creative_48_commissions_one_happening_per_picture(self) -> None:
        policy = self.policy(frame_budget=48, freedom="creative")
        chrono = self.prompts.role_prompt("chrono_agent", policy)
        self.assertIn("## THE COMMISSIONED SIZE — 48 frames", chrono)
        self.assertIn("48 distinct happenings", chrono)

    def test_creative_8_still_commissions_a_full_story(self) -> None:
        policy = self.policy(frame_budget=8, freedom="creative")
        chrono = self.prompts.role_prompt("chrono_agent", policy)
        self.assertIn("20 distinct happenings", chrono)
        self.assertIn("Splitting one seed beat into two", chrono)
        self.assertNotIn("invent the lunch, the punch", chrono)

    def test_strict_and_balanced_never_commission_a_generation_size(self) -> None:
        for freedom in ("strict", "balanced"):
            with self.subTest(freedom=freedom):
                policy = self.policy(frame_budget=24, freedom=freedom)
                self.assertEqual(policy.story_size_block(), "")
                chrono = self.prompts.role_prompt("chrono_agent", policy)
                self.assertNotIn("## THE COMMISSIONED SIZE —", chrono)

    def test_shared_directive_never_carries_commissioned_size(self) -> None:
        policy = self.policy(frame_budget=24, freedom="creative")
        shared = policy.directive_block(source_rows=10)
        self.assertNotIn("## THE COMMISSIONED SIZE", shared)
        self.assertNotIn("Your only size rule is complete coverage", shared)

    def test_no_budget_means_empty_seat_block(self) -> None:
        policy = self.policy(frame_budget=0)
        self.assertEqual(policy.frame_budget_block(), "")
        scene = self.prompts.role_prompt("scene_agent", policy)
        self.assertNotIn("## THE FRAME BUDGET —", scene)

    def test_film_seat_names_showcase_handoff(self) -> None:
        block = self.policy().frame_budget_block(source_rows=10)
        self.assertIn("`showcase_chr_ids[]`", block)
        self.assertIn("Skim.", block)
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
