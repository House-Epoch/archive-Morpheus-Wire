"""A quoted line is pointed at, not retyped.

Sending coordinates *and* the text pays for the same line twice, and the copy is
the less trustworthy half — a model retyping speech drops a clause or normalises
a contraction, which is the drift the "never a paraphrase" rule exists to stop
and could not enforce. Coordinates cannot drift, so the text is filled in
mechanically and is verbatim by construction.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.dialogue_coverage import (
    coverage_flags,
    coverage_report,
    line_key,
    unresolved_excerpts,
)
from storyatom.ingest.excerpts import fill_dialogue_lines
from storyatom.ingest.grid import SourceGrid

SOURCE = """The fog had come in early.
Lila stopped at the rail.
It's pulling under the third piling.
Marco said nothing at all.
"""


def _grid() -> SourceGrid:
    grid = SourceGrid()
    grid.add_text("scene.txt", SOURCE)
    return grid


def _at(line_no: int) -> dict:
    return {"in": [line_no, 0], "out": [line_no, 200]}


class FillFromCoordinatesTests(unittest.TestCase):
    def test_a_line_given_as_coordinates_gains_its_text(self):
        block = [{"speaker_id": "cast_1", "speaker_name": "Lila", "excerpt": _at(3)}]
        filled = fill_dialogue_lines(block, _grid())
        self.assertEqual(filled, 1)
        self.assertIn("third piling", block[0]["line"])

    def test_authored_text_is_never_overwritten(self):
        """Dialogue written under freedom is the record; the grid is not."""
        block = [
            {"speaker_id": "cast_1", "line": "A line I wrote myself.", "excerpt": _at(3)}
        ]
        self.assertEqual(fill_dialogue_lines(block, _grid()), 0)
        self.assertEqual(block[0]["line"], "A line I wrote myself.")

    def test_a_non_dialogue_excerpt_is_left_alone(self):
        """Descriptions and scene ranges carry coordinates too.

        Resolving prose into a `line` field on one of those would invent
        dialogue nobody wrote.
        """
        doc = {"excerpts": {"description": [_at(1)], "scene": _at(1)}}
        self.assertEqual(fill_dialogue_lines(doc, _grid()), 0)
        self.assertNotIn("line", doc["excerpts"]["scene"])

    def test_a_pointer_that_lands_nowhere_leaves_no_text(self):
        block = [{"speaker_id": "cast_1", "excerpt": {"in": [900, 0], "out": [900, 5]}}]
        fill_dialogue_lines(block, _grid())
        self.assertFalse(block[0].get("line"))

    def test_it_reaches_lines_nested_anywhere_in_a_phase_document(self):
        doc = {
            "beats": [
                {
                    "events": [
                        {"dialogue_block": [{"speaker_id": "cast_1", "excerpt": _at(3)}]},
                        {"edges": {"dialogue": [{"speaker_id": "cast_2", "excerpt": _at(4)}]}},
                    ]
                }
            ]
        }
        self.assertEqual(fill_dialogue_lines(doc, _grid()), 2)


class BrokenPointerVisibilityTests(unittest.TestCase):
    """A pointer that does not resolve must stay visible as a missing line."""

    def test_a_textless_line_is_still_identified_by_its_coordinates(self):
        key = line_key({"speaker_id": "cast_1", "excerpt": _at(3)})
        self.assertIsNotNone(
            key, "returning None would delete the line from both sides of the comparison"
        )
        self.assertIn("@", key)

    def test_text_wins_over_coordinates_once_it_is_filled(self):
        """Both sides carry text after resolution, so text is the stable key."""
        with_text = line_key(
            {"speaker_id": "cast_1", "line": "It's pulling.", "excerpt": _at(3)}
        )
        plain = line_key({"speaker_id": "cast_1", "line": "It's pulling."})
        self.assertEqual(with_text, plain)

    def test_unresolved_pointers_are_counted(self):
        doc = {
            "beats": [
                {
                    "events": [
                        {
                            "dialogue_block": [
                                {"speaker_id": "cast_1", "excerpt": _at(3)},
                                {"speaker_id": "cast_2", "line": "Fine.", "excerpt": _at(4)},
                            ]
                        }
                    ]
                }
            ]
        }
        self.assertEqual(unresolved_excerpts(doc), 1)
        fill_dialogue_lines(doc, _grid())
        self.assertEqual(unresolved_excerpts(doc), 0)

    def test_an_unresolved_pointer_is_reported_as_an_error(self):
        report = coverage_report(
            by_scene={
                "scene_001": {
                    "beats": [
                        {
                            "id": "b1",
                            "events": [
                                {"id": "e1", "dialogue_block": [{"speaker_id": "cast_1", "excerpt": _at(900)}]}
                            ],
                        }
                    ]
                }
            },
            frames=[],
        )
        flag = next(
            f for f in coverage_flags(report) if f["code"] == "dialogue_excerpt_unresolved"
        )
        self.assertEqual(flag["severity"], "error")


class ContractDeliveryTests(unittest.TestCase):
    """The rules have to reach the agents, in one copy rather than four."""

    def test_the_contract_ships_in_every_system_prompt(self):
        from storyatom.agents.base import AgentBase

        contract = (ROOT / "agent_prompts" / "dialogue_contract.md").read_text(encoding="utf-8")
        self.assertIn("Point at the source", contract)
        self.assertIn("exactly once", contract)

        import inspect

        source = inspect.getsource(AgentBase.build_system)
        self.assertIn("dialogue_contract.md", source)

    def test_the_beat_prompt_no_longer_asks_for_a_beat_level_block(self):
        """The instruction that caused the drop, guarded against returning."""
        prompt = (ROOT / "agent_prompts" / "beat_agent.md").read_text(encoding="utf-8")
        self.assertIn("events[].dialogue_block", prompt)
        self.assertIn("Do not write `dialogue_block` on the beat", prompt)

    def test_all_three_authoring_prompts_state_the_coverage_rule(self):
        for name in ("scene_agent.md", "beat_agent.md", "page_agent.md"):
            prompt = (ROOT / "agent_prompts" / name).read_text(encoding="utf-8")
            self.assertRegex(
                prompt, r"(?i)(exactly one|every (supplied |spoken )?line)",
                f"{name} must state that every supplied line has to land",
            )


if __name__ == "__main__":
    unittest.main()
