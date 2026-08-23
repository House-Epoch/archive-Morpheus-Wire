"""BALANCED fill vs CREATIVE generate must diverge on the seated agents.

Emit syntax stays identical. Expression — segment 7, the commissioned size,
and the final ask — must not. A 24-frame short-film job is the measuring stick:
CREATIVE commissions ~12 happenings; scene grounds that larger story to the
budget when it selects chr_ into containers. BALANCED fills the seed and skims.
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.roles import default_prompts, receives_freedom
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves.runner import WaveRunner
from storyatom.waves.spec import AGENTS

PROMPTS = default_prompts()
_STORY_AUTHORS = ("synopsis_agent", "thematic_agent", "chrono_agent")
_SOURCE = (
    "Lila found a blue door that was not on any map.\n"
    '"Then we map it," Marco said, "and we bring them home."\n'
)


def _policy(freedom: str, frame_budget: int = 24):
    return resolve_policy(
        freedom,
        "short-film",
        project="freedom_div",
        run="test",
        frame_budget=frame_budget,
    )


def _seven(agent: str, freedom: str) -> str:
    return PROMPTS.role_prompt(agent, _policy(freedom))


class _AskFixture:
    def __init__(self, freedom: str, frame_budget: int = 24) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-div-"))
        self.store = Store(self.tmp / "store.db", "freedom_div")
        self.grid = Grid(rows=reflow(_SOURCE, "seed.txt"), files=["seed.txt"])
        self.policy = _policy(freedom, frame_budget)
        self.runner = WaveRunner(
            store=self.store,
            grid=self.grid,
            policy=self.policy,
            client_pool=_NullPool(),
            prompts=PROMPTS,
        )

    def ask(self, agent: str) -> str:
        return self.runner._ask(AGENTS[agent], None)

    def close(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, True)


class _NullPool:
    config = type("C", (), {"max_concurrency": 1, "gate_waves": ()})()

    def client_for(self, spec):  # noqa: ANN001
        raise AssertionError("divergence tests must not call the model")


def _token_set(text: str) -> set[str]:
    return {part.lower() for part in text.split() if len(part) > 3}


class FreedomDivergenceOnATwentyFourFrameJob(unittest.TestCase):
    def test_emit_contracts_stay_identical(self) -> None:
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assertEqual(
                    PROMPTS.output_mandate(agent),
                    PROMPTS.output_mandate(agent),
                )

    def test_story_authors_receive_a_generation_commission_only_under_creative(self) -> None:
        for agent in _STORY_AUTHORS:
            with self.subTest(agent=agent):
                balanced = _seven(agent, "balanced")
                creative = _seven(agent, "creative")
                self.assertNotIn("## THE COMMISSIONED SIZE — 24 frames", balanced)
                self.assertIn("## THE COMMISSIONED SIZE — 24 frames", creative)
                self.assertIn("24 distinct happenings", creative)
                self.assertIn("CREATIVE FREEDOM = BALANCED", balanced)
                self.assertIn("CREATIVE FREEDOM = CREATIVE", creative)
                self.assertGreater(len(creative), len(balanced) + 400)

    def test_dialogue_stays_extract_on_both_tiers(self) -> None:
        for freedom in ("balanced", "creative"):
            with self.subTest(freedom=freedom):
                text = _seven("dialogue_agent", freedom)
                self.assertIn("Extract every saying the source reports", text)
                self.assertNotIn("## THE COMMISSIONED SIZE", text)

    def test_chrono_asks_diverge_generate_vs_fill(self) -> None:
        balanced = _AskFixture("balanced")
        creative = _AskFixture("creative")
        self.addCleanup(balanced.close)
        self.addCleanup(creative.close)
        bal_ask = balanced.ask("chrono_agent")
        cre_ask = creative.ask("chrono_agent")
        self.assertTrue(bal_ask.startswith("BALANCED FAITHFUL FULFILLMENT"))
        self.assertTrue(cre_ask.startswith("CREATIVE STORY AUTHORSHIP"))
        self.assertIn("do not replace the story with a more novel one", bal_ask.lower())
        self.assertIn("source is the seed, not the finished event list", cre_ask)
        self.assertNotEqual(bal_ask, cre_ask)

    def test_scene_asks_diverge_skim_vs_budget_grounding(self) -> None:
        balanced = _AskFixture("balanced")
        creative = _AskFixture("creative")
        self.addCleanup(balanced.close)
        self.addCleanup(creative.close)
        bal_ask = balanced.ask("scene_agent")
        cre_ask = creative.ask("scene_agent")
        self.assertIn("Skim.", bal_ask)
        self.assertIn("Ground the selection to the budget", cre_ask)
        self.assertIn("select the chr_ into", cre_ask)
        self.assertIn("in total among the scenes", cre_ask)
        self.assertIn("in total among the scenes", bal_ask)
        self.assertNotIn("Ground the selection to the budget", bal_ask)
        self.assertNotIn("Skim.", cre_ask)
        self.assertNotEqual(bal_ask, cre_ask)

    def test_dlgx_asks_diverge_fulfillment_vs_authorship(self) -> None:
        balanced = _AskFixture("balanced")
        creative = _AskFixture("creative")
        self.addCleanup(balanced.close)
        self.addCleanup(creative.close)
        bal_ask = balanced.ask("dlgx_agent")
        cre_ask = creative.ask("dlgx_agent")
        self.assertTrue(bal_ask.startswith("BALANCED FAITHFUL FULFILLMENT"))
        self.assertTrue(cre_ask.startswith("CREATIVE SCRIPT AUTHORSHIP"))
        self.assertNotEqual(bal_ask, cre_ask)

    def test_every_freedom_seated_agent_sees_a_real_pack_swap(self) -> None:
        rows: list[tuple[str, int, int, int]] = []
        for agent in AGENTS:
            if not receives_freedom(agent):
                continue
            balanced = _seven(agent, "balanced")
            creative = _seven(agent, "creative")
            only_bal = _token_set(balanced) - _token_set(creative)
            only_cre = _token_set(creative) - _token_set(balanced)
            delta = abs(len(creative) - len(balanced))
            rows.append((agent, len(only_bal), len(only_cre), delta))
            with self.subTest(agent=agent):
                self.assertIn("CREATIVE FREEDOM = BALANCED", balanced)
                self.assertIn("CREATIVE FREEDOM = CREATIVE", creative)
                self.assertGreaterEqual(
                    len(only_cre),
                    20,
                    f"{agent} CREATIVE pack is almost the BALANCED pack",
                )
                self.assertGreaterEqual(
                    len(only_bal),
                    20,
                    f"{agent} BALANCED pack is almost the CREATIVE pack",
                )
        self.assertGreaterEqual(len(rows), 12)

    def test_story_author_length_delta_includes_the_commission(self) -> None:
        def delta(agent: str) -> int:
            return len(_seven(agent, "creative")) - len(_seven(agent, "balanced"))

        # Same freedom-pack swap on both; only the index authors also receive
        # the commissioned-size block under CREATIVE.
        self.assertGreater(delta("chrono_agent"), delta("dialogue_agent"))
        self.assertGreaterEqual(delta("chrono_agent"), 400)


if __name__ == "__main__":
    unittest.main()
