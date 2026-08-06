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
from storyatom.ingest.excerpts import (
    dialogue_candidates,
    fill_dialogue_lines,
    format_dialogue_index,
    spoken_text,
)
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


class DialogueIndexTests(unittest.TestCase):
    """Locating speech is mechanical, so the phase should not be asked to do it.

    A comic run recorded 15 of the source's 468 spoken lines, and another 39.
    The scene phase is segmenting a long source and summarising each sequence;
    transcribing several hundred individual lines while doing that is a second
    job, and it loses. A speaker tag and a quoted span are both regexes.
    """

    def test_it_finds_tagged_and_quoted_speech(self):
        grid = SourceGrid()
        grid.add_text(
            "s.txt",
            "The hall was loud.\n"
            'KIRYA:  “I told you.”\n'
            'She said, “and I meant it.”\n'
            "Nobody answered.\n",
        )
        found = dialogue_candidates(grid)
        self.assertEqual([c["line"] for c in found], [2, 3])
        self.assertEqual(found[0]["speaker"], "KIRYA")
        self.assertIsNone(found[1]["speaker"], "a quoted line need not name its speaker")

    def test_an_index_entry_points_at_its_own_line(self):
        """The coordinates it hands out must resolve back to the same words."""
        grid = SourceGrid()
        grid.add_text("s.txt", "Narration.\nLYRA:  “Yeah!”\n")
        entry = dialogue_candidates(grid)[0]
        block = [{"speaker_id": "cast_1", "excerpt": entry["excerpt"]}]
        fill_dialogue_lines(block, grid)
        self.assertEqual(block[0]["line"], entry["said"])

    def test_prose_without_speech_yields_nothing(self):
        grid = SourceGrid()
        grid.add_text("s.txt", "The fog came in early.\nHe waited.\n")
        self.assertEqual(dialogue_candidates(grid), [])
        self.assertEqual(format_dialogue_index([]), "")

    def test_the_block_states_its_own_truncation(self):
        """A list that quietly stops reads as a source that runs out of speech."""
        many = [
            {"line": n, "speaker": "A", "said": "x" * 100, "excerpt": {}}
            for n in range(1, 200)
        ]
        block = format_dialogue_index(many, max_chars=2000)
        self.assertIn("further lines omitted", block)
        self.assertIn("still have to be routed", block)

    def test_the_block_names_the_total(self):
        grid = SourceGrid()
        grid.add_text("s.txt", 'A:  “one”\nB:  “two”\n')
        block = format_dialogue_index(dialogue_candidates(grid))
        self.assertIn("2 spoken lines", block)
        # It must ask for the pointer only it can supply, and must not read as
        # "already handled" — that framing cost 92% of a run's dialogue.
        self.assertIn("cast_age_state", block)
        self.assertNotIn("already located", block)


class HandoffTests(unittest.TestCase):
    """Each hop is handed the lines it owns, as a list that has to be exhausted.

    The container carried them anyway — a scene's `dialogue` reaches the beat
    phase inside DIRECT TARGET. What that does not say is how many there are or
    that all of them must land, so they read as context rather than as work.
    """

    def _block(self, container, unit="event"):
        from storyatom.pipeline import PipelineOrchestrator

        return PipelineOrchestrator._dialogue_to_place(container, unit=unit)

    def test_it_counts_the_lines_and_names_the_unit(self):
        block = self._block(
            {
                "dialogue": [
                    {"speaker_id": "cast_1", "line": "One.", "excerpt": {"in": [3, 0]}},
                    {"speaker_id": "cast_2", "line": "Two.", "excerpt": {"in": [4, 0]}},
                ]
            },
            unit="panel",
        )
        self.assertIn("2 line(s)", block)
        self.assertIn("exactly one panel", block)
        self.assertIn("One.", block)
        # The row is named by its `dlg_id` now rather than by raw coordinates:
        # one identity for a spoken line, short enough that a re-ask can list
        # every outstanding one instead of quoting them back.
        self.assertIn("dlg_00003", block)
        self.assertIn("dlg_00004", block)

    def test_the_scene_pointer_shape_is_understood(self):
        """The scene phase attributes with `cast_age_state`, not `speaker_id`."""
        block = self._block(
            {
                "dialogue": [
                    {
                        "cast_age_state": {"cast_id": "cast_kirya"},
                        "line": "I told you.",
                        "excerpt": {"in": [13, 0]},
                    }
                ]
            }
        )
        self.assertIn("cast_kirya", block)

    def test_a_line_still_unresolved_is_listed_rather_than_hidden(self):
        block = self._block(
            {"dialogue": [{"speaker_id": "cast_1", "excerpt": {"in": [9, 0]}}]}
        )
        self.assertIn("dlg_00009", block)
        self.assertIn("points at source", block)

    def test_a_silent_container_produces_nothing(self):
        self.assertEqual(self._block({}), "")
        self.assertEqual(self._block({"dialogue": []}), "")


class DeliveryAccuracyTests(unittest.TestCase):
    """What a coordinate delivers must be the words said, not the source block.

    Ranges resolve whole-line — `excerpt_line_bounds` reads `in[0]`/`out[0]` and
    the second element is the line's indent, not a column. So a screenplay line
    arrives with its speaker tag, and a multi-line range arrives with the
    narration and the other speakers inside it. Measured on a live comic, one
    entry attributed to a single character resolved to four source lines
    carrying two voices and two stage directions; written into `line` unchanged
    that is a balloon with somebody else's dialogue in it. 7 of that issue's 15
    dialogue excerpts were that shape.
    """

    def test_a_speaker_tag_is_not_part_of_what_was_said(self):
        said, voices = spoken_text('KIRYA:  “I told you the High Forest throws the best parties!”')
        self.assertEqual(said, "I told you the High Forest throws the best parties!")
        self.assertEqual(voices, 1)

    def test_a_range_over_an_exchange_keeps_the_line_it_starts_on(self):
        block = (
            'LYRA:  “This place is great!”\n'
            "Lyra cried.\n"
            "Kirya laughed.\n"
            'KIRYA:  “You say that about anywhere with food and drums.”'
        )
        said, voices = spoken_text(block)
        self.assertEqual(said, "This place is great!")
        self.assertEqual(voices, 2, "both voices counted so the loss can be reported")

    def test_narration_around_a_quote_is_dropped(self):
        said, _ = spoken_text('Bok caught her wrist. “Don\'t go,” he said.')
        self.assertEqual(said, "Don't go,")

    def test_an_unquoted_line_still_yields_its_text(self):
        said, _ = spoken_text("LYRON: Lyra.")
        self.assertEqual(said, "Lyra.")

    def test_empty_stays_empty(self):
        self.assertEqual(spoken_text("   "), ("", 0))

    def test_the_filled_line_carries_the_voice_count_when_coarse(self):
        block = [
            {
                "speaker_id": "cast_1",
                "excerpt": {"in": [1, 0], "out": [4, 0]},
            }
        ]
        grid = SourceGrid()
        grid.add_text(
            "s.txt",
            'LYRA:  “This place is great!”\nLyra cried.\nKirya laughed.\nKIRYA:  “You say that.”\n',
        )
        fill_dialogue_lines(block, grid)
        self.assertEqual(block[0]["line"], "This place is great!")
        self.assertEqual(block[0]["excerpt_voices"], 2)

    def test_a_coarse_range_is_reported_as_an_error(self):
        report = coverage_report(
            scenes=[{"dialogue": [{"speaker_id": "cast_1", "line": "A.", "excerpt_voices": 3}]}],
            by_scene={},
            frames=[],
        )
        flag = next(
            f
            for f in coverage_flags(report)
            if f["code"] == "dialogue_excerpt_covers_several_speakers"
        )
        self.assertEqual(flag["severity"], "error")

    def test_a_clean_single_line_range_raises_nothing(self):
        report = coverage_report(
            scenes=[{"dialogue": [{"speaker_id": "cast_1", "line": "A."}]}],
            by_scene={"s": {"beats": [{"id": "b", "events": [{"id": "e", "dialogue_block": [{"speaker_id": "cast_1", "line": "A."}]}]}]}},
            frames=[{"dialogue_block": [{"speaker_id": "cast_1", "line": "A."}]}],
        )
        self.assertEqual(
            [f for f in coverage_flags(report) if "excerpt" in f["code"]], []
        )


class SceneAttributionShapeTests(unittest.TestCase):
    """The scene phase attributes with `cast_age_state`, not `speaker_id`.

    Found on a live comic run, not in a fixture. The scene phase emits exactly
    what it is asked for — a coordinate and a speaker pointer, no text:

        {"excerpt": {"in": [13, 0], "out": [13, 48], "token": "dg:01"},
         "cast_age_state": {"cast_id": "cast_kirya", ...}}

    Recognising only `speaker_id` meant none of it resolved and every line
    keyed onto an empty speaker: 46 supplied lines, 0 filled, nothing matching
    anything downstream.
    """

    def _scene_line(self, line_no: int, cast: str) -> dict:
        return {
            "excerpt": {"in": [line_no, 0], "out": [line_no, 200], "token": "dg:01", "cat": "dg"},
            "cast_age_state": {"cast_id": cast, "age_id": "age_1", "state_id": "state_1"},
        }

    def test_a_scene_pointer_line_resolves(self):
        block = [self._scene_line(3, "cast_1")]
        self.assertEqual(fill_dialogue_lines(block, _grid()), 1)
        self.assertIn("third piling", block[0]["line"])

    def test_the_speaker_comes_from_the_pointer(self):
        scene_shape = self._scene_line(3, "cast_1")
        scene_shape["line"] = "It's pulling under the third piling."
        panel_shape = {
            "speaker_id": "cast_1",
            "line": "It's pulling under the third piling.",
        }
        self.assertEqual(
            line_key(scene_shape), line_key(panel_shape),
            "a scene line and the panel that letters it must be the same line",
        )

    def test_a_pointer_line_is_not_silently_uncounted(self):
        self.assertIsNotNone(line_key(self._scene_line(3, "cast_1")))


class SuppliedDialogueIsTruthTests(unittest.TestCase):
    """Supplied dialogue binds unless the tier licenses authoring.

    `dialogue_may_add` already states this — false at strict and balanced, true
    only at creative — and nothing was reading it. A live comic at balanced
    lettered 28 of 46 supplied lines and invented 6, against a tier that permits
    neither, and the run reported no error at all.
    """

    def _report(self, tier: str):
        from storyatom.policy import FREEDOMS

        return coverage_report(
            scenes=[
                {
                    "dialogue": [
                        {"speaker_id": "cast_1", "line": "A supplied line."},
                        {"speaker_id": "cast_1", "line": "Another supplied line."},
                    ]
                }
            ],
            pages=[{"panels": [{"dialogue": [{"speaker_id": "cast_1", "line": "One I made up."}]}]}],
            frames=[{"dialogue_block": [{"speaker_id": "cast_1", "line": "One I made up."}]}],
            freedom=FREEDOMS[tier],
        )

    def test_a_lost_supplied_line_is_an_error_where_authoring_is_forbidden(self):
        for tier in ("strict", "balanced"):
            report = self._report(tier)
            self.assertTrue(report["supplied_is_binding"], tier)
            dropped = [f for f in coverage_flags(report) if f["code"] == "dialogue_dropped"]
            self.assertTrue(dropped, tier)
            self.assertEqual({f["severity"] for f in dropped}, {"error"}, tier)

    def test_creative_may_depart_so_the_same_loss_is_only_a_warning(self):
        report = self._report("creative")
        self.assertFalse(report["supplied_is_binding"])
        dropped = [f for f in coverage_flags(report) if f["code"] == "dialogue_dropped"]
        self.assertEqual({f["severity"] for f in dropped}, {"warning"})

    def test_inventing_a_line_is_reported_only_where_it_is_not_permitted(self):
        beyond = [
            f
            for f in coverage_flags(self._report("balanced"))
            if f["code"] == "dialogue_authored_beyond_freedom"
        ]
        self.assertEqual(len(beyond), 1)
        self.assertEqual(beyond[0]["severity"], "warning")
        self.assertEqual(
            [
                f
                for f in coverage_flags(self._report("creative"))
                if f["code"] == "dialogue_authored_beyond_freedom"
            ],
            [],
        )

    def test_transport_stays_an_error_at_every_tier(self):
        """Losing a placed line between panel and frame is never editorial."""
        from storyatom.policy import FREEDOMS

        for tier in ("strict", "balanced", "creative"):
            report = coverage_report(
                pages=[{"panels": [{"dialogue": [{"speaker_id": "cast_1", "line": "Lettered."}]}]}],
                frames=[],
                freedom=FREEDOMS[tier],
            )
            by_name = {h["name"]: h for h in report["hops"]}
            self.assertEqual(by_name["panel_to_frame"]["severity"], "error", tier)


class HopSeverityTests(unittest.TestCase):
    """Without a tier the check cannot know, so it does not block."""

    def test_an_unspecified_tier_leaves_the_scene_hop_advisory(self):
        report = coverage_report(
            scenes=[{"dialogue": [{"speaker_id": "cast_1", "line": "Not lettered."}]}],
            pages=[{"panels": [{"dialogue": [{"speaker_id": "cast_1", "line": "Something else."}]}]}],
            frames=[{"dialogue_block": [{"speaker_id": "cast_1", "line": "Something else."}]}],
        )
        by_name = {h["name"]: h for h in report["hops"]}
        self.assertEqual(by_name["scene_to_panel"]["severity"], "warning")
        self.assertEqual(by_name["panel_to_frame"]["severity"], "error")

    def test_the_film_scene_hop_stays_an_error(self):
        """A film scope has no licence to re-voice between scene and beat."""
        report = coverage_report(
            scenes=[{"dialogue": [{"speaker_id": "cast_1", "line": "Placed nowhere."}]}],
            by_scene={},
            frames=[],
        )
        flag = next(f for f in coverage_flags(report) if f["code"] == "dialogue_dropped")
        self.assertEqual(flag["severity"], "error")

    def test_dialogue_the_phase_authored_is_not_a_duplicate(self):
        """Placed-but-not-supplied is new writing, not a repetition."""
        report = coverage_report(
            scenes=[],
            pages=[{"panels": [{"dialogue": [{"speaker_id": "cast_1", "line": "Mine."}]}]}],
            frames=[{"dialogue_block": [{"speaker_id": "cast_1", "line": "Mine."}]}],
        )
        self.assertEqual(
            [f for f in coverage_flags(report) if f["code"] == "dialogue_over_placed"], []
        )

    def test_a_genuine_repetition_is_still_reported(self):
        report = coverage_report(
            by_scene={
                "s1": {"beats": [{"id": "b1", "events": [{"id": "e1", "dialogue_block": [{"speaker_id": "cast_1", "line": "Once."}]}]}]}
            },
            frames=[
                {"dialogue_block": [{"speaker_id": "cast_1", "line": "Once."}]},
                {"dialogue_block": [{"speaker_id": "cast_1", "line": "Once."}]},
            ],
        )
        flag = next(f for f in coverage_flags(report) if f["code"] == "dialogue_over_placed")
        self.assertEqual(flag["severity"], "warning")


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
        self.assertIn("The id *is* the line", contract)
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
