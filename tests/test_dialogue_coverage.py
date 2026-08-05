"""Every authored line reaches a frame or a panel, for every scope that renders one.

A dropped line leaves no trace. A frame that lost its dialogue and a frame that
never had any are the same object, so the run completes, the wiki renders, and
the piece is quietly missing its words. Both live faults on this repo were of
that shape and neither raised anything:

  - the beat rollup stamped onto every silent frame — 3 lines became 12
    placements, 196 became 277
  - the guard that fixed it dropped a multi-event beat's rollup outright when no
    event claimed it — 3 authored lines placed 0 times, measured here

So these assert the count in both directions, not merely that dialogue exists.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.dialogue_coverage import (
    beat_lines,
    coverage_flags,
    coverage_report,
    line_key,
    normalize_line_text,
    panel_lines,
    scene_lines,
    unplaced_from_scene,
)
from storyatom.graph.normalize import normalize_beats_for_scene
from storyatom.graph.pages import synthesise_containers
from storyatom.graph.slice import map_frame_from_parents
from storyatom.policy import resolve_scope

# The three scopes the user renders dialogue in. The two film scopes share one
# phase plan, which is why one code path serves both — asserted below rather
# than assumed, so a future scope that diverges fails here instead of silently
# escaping coverage.
FILM_SCOPES = ("full-feature", "feature-length", "short-film")


def _line(speaker: str, text: str) -> dict:
    return {"speaker_id": speaker, "speaker_name": speaker.title(), "line": text}


def _frames_for(beat: dict) -> list[dict]:
    return [
        map_frame_from_parents(
            {"shot_description": "a shot"},
            event=event,
            beat=beat,
            parent_scene_id="scene_001",
            parent_beat_id=beat["id"],
            event_id=event["id"],
        )
        for event in beat["events"]
    ]


def _beat(spec: dict) -> dict:
    return normalize_beats_for_scene("scene_001", {"beats": [spec]}, [])["beats"][0]


class FilmDialogueCoverageTests(unittest.TestCase):
    """beats -> frames, the path the three film scopes all run."""

    def test_the_film_scopes_share_the_path_under_test(self):
        for scope in FILM_SCOPES:
            plan = resolve_scope(scope).phase_plan
            self.assertIn("beats", plan, scope)
            self.assertIn("frames", plan, scope)

    def test_an_orphaned_beat_rollup_is_placed_rather_than_lost(self):
        """The regression. Three authored lines placed zero times before this."""
        beat = _beat(
            {
                "id": "b1",
                "order": 1,
                "dialogue_block": [_line("cast_1", "One."), _line("cast_1", "Two."), _line("cast_1", "Three.")],
                "events": [{"id": f"e{i}", "description": "x"} for i in (1, 2, 3)],
            }
        )
        frames = _frames_for(beat)
        report = coverage_report(by_scene={"scene_001": {"beats": [beat]}}, frames=frames)
        self.assertEqual(report["stages"][-1]["lines"], 3)
        self.assertEqual(coverage_flags(report), [])

    def test_the_fallback_marks_where_it_guessed(self):
        """Placing three lines on one shot is wrong staging and the right count.

        It is recoverable because it is visible; a vanished line is not.
        """
        beat = _beat(
            {
                "id": "b1",
                "order": 1,
                "dialogue_block": [_line("cast_1", "One.")],
                "events": [{"id": "e1", "description": "x"}, {"id": "e2", "description": "y"}],
            }
        )
        frames = _frames_for(beat)
        self.assertEqual(frames[0].get("dialogue_assignment"), "beat_fallback")
        self.assertNotIn("dialogue_assignment", frames[1])

    def test_a_silent_shot_in_a_speaking_beat_gains_nothing(self):
        """The original fault, still fixed — the guard must not have been undone."""
        beat = _beat(
            {
                "id": "b1",
                "order": 1,
                "events": [
                    {"id": "e1", "dialogue_block": [_line("cast_1", "Six years.")]},
                    *[{"id": f"e{i}", "description": "silent"} for i in (2, 3, 4, 5, 6)],
                ],
            }
        )
        frames = _frames_for(beat)
        report = coverage_report(by_scene={"scene_001": {"beats": [beat]}}, frames=frames)
        self.assertEqual(report["stages"][-1]["lines"], 1, "6 frames, 1 line, 1 placement")
        self.assertEqual(coverage_flags(report), [])

    def test_a_scene_of_mixed_beats_loses_nothing(self):
        beats = [
            _beat(
                {
                    "id": "b1",
                    "order": 1,
                    "events": [
                        {"id": "e1", "dialogue_block": [_line("cast_1", "Where were you?")]},
                        {"id": "e2", "description": "she looks away"},
                        {"id": "e3", "edges": {"dialogue": [_line("cast_2", "Out.")]}},
                    ],
                }
            ),
            _beat(
                {
                    "id": "b2",
                    "order": 2,
                    "dialogue_block": [_line("cast_1", "That is not an answer.")],
                    "events": [{"id": "f1", "description": "a"}, {"id": "f2", "description": "b"}],
                }
            ),
            _beat({"id": "b3", "order": 3, "events": [{"id": "g1", "description": "rain"}]}),
        ]
        frames = [frame for beat in beats for frame in _frames_for(beat)]
        report = coverage_report(by_scene={"scene_001": {"beats": beats}}, frames=frames)
        self.assertEqual(report["stages"][0]["lines"], 3)
        self.assertEqual(report["stages"][-1]["lines"], 3)
        self.assertEqual(coverage_flags(report), [])

    def test_a_line_spoken_twice_is_placed_twice(self):
        """Repetition is ordinary writing; set comparison would call it a drop."""
        beat = _beat(
            {
                "id": "b1",
                "order": 1,
                "events": [
                    {"id": "e1", "dialogue_block": [_line("cast_1", "No.")]},
                    {"id": "e2", "dialogue_block": [_line("cast_1", "No.")]},
                ],
            }
        )
        report = coverage_report(
            by_scene={"scene_001": {"beats": [beat]}}, frames=_frames_for(beat)
        )
        self.assertEqual(report["stages"][-1]["lines"], 2)
        self.assertEqual(coverage_flags(report), [])


class ComicDialogueCoverageTests(unittest.TestCase):
    """pages -> panels -> frames, with no frame phase after to catch a loss."""

    def _issue(self, pages: list[dict]) -> tuple[dict, list[dict]]:
        issue = {"pages": pages}
        _scenes, _beats, frames, _remarks = synthesise_containers(
            issue,
            {"scenes": [{"id": "scene_001", "number": 1, "title": "T", "summary": "s"}]},
            {},
            {},
            {},
        )
        return issue, frames.get("frames") or []

    def test_the_comic_scope_runs_no_frame_phase(self):
        """Which is why a line the page phase drops has nowhere left to be caught."""
        plan = resolve_scope("comic").phase_plan
        self.assertIn("pages", plan)
        self.assertNotIn("frames", plan)

    def test_every_lettered_line_reaches_a_panel_frame(self):
        issue, frames = self._issue(
            [
                {
                    "page": 1,
                    "scene_id": "scene_001",
                    "main_location_id": "loc_1",
                    "time_of_day": "dusk",
                    "layout": "grid",
                    "panels": [
                        {"image": "a", "dialogue": [_line("cast_1", "One."), _line("cast_2", "Two.")]},
                        {"image": "b", "dialogue": [_line("cast_1", "Three.")]},
                        {"image": "c"},
                    ],
                }
            ]
        )
        report = coverage_report(pages=issue["pages"], frames=frames)
        self.assertEqual(report["stages"][0]["lines"], 3)
        self.assertEqual(report["stages"][-1]["lines"], 3)
        self.assertEqual(coverage_flags(report), [])

    def test_a_line_stranded_on_a_page_is_an_error_not_a_silence(self):
        """The page phase is the only phase that letters, so nothing reads these."""
        issue, frames = self._issue(
            [
                {
                    "page": 1,
                    "scene_id": "scene_001",
                    "main_location_id": "loc_1",
                    "layout": "grid",
                    "dialogue": [_line("cast_1", "Nobody will ever read me.")],
                    "panels": [{"image": "a", "dialogue": [_line("cast_1", "But they read me.")]}],
                }
            ]
        )
        report = coverage_report(pages=issue["pages"], frames=frames)
        self.assertEqual(report["orphaned_above_container"], 1)
        flag = next(f for f in coverage_flags(report) if f["code"] == "dialogue_above_any_panel")
        self.assertEqual(flag["severity"], "error")

    def test_a_blank_line_is_not_a_dropped_line(self):
        issue, frames = self._issue(
            [
                {
                    "page": 1,
                    "scene_id": "scene_001",
                    "main_location_id": "loc_1",
                    "layout": "grid",
                    "panels": [
                        {"image": "a", "dialogue": [{"speaker_id": "cast_1", "line": "   "}]},
                    ],
                }
            ]
        )
        report = coverage_report(pages=issue["pages"], frames=frames)
        self.assertEqual(report["stages"][0]["lines"], 0)
        self.assertEqual(coverage_flags(report), [])


class RoutingTests(unittest.TestCase):
    """Dialogue must be *assigned* to an event or a panel, not merely present.

    The fallback in the frame builder keeps an unassigned line from vanishing,
    but placing three lines on one shot is a guess standing in for an authoring
    decision. These cover the checks that make the agent do the assigning.
    """

    def test_a_beat_holding_lines_its_events_do_not_is_an_error(self):
        remarks: list[dict] = []
        normalize_beats_for_scene(
            "scene_001",
            {
                "beats": [
                    {
                        "id": "b1",
                        "order": 1,
                        "dialogue_block": [_line("cast_1", "One."), _line("cast_1", "Two.")],
                        "events": [{"id": "e1", "description": "x"}, {"id": "e2", "description": "y"}],
                    }
                ]
            },
            remarks,
        )
        flag = next(r for r in remarks if r["code"] == "beat_dialogue_unassigned")
        self.assertEqual(
            flag["severity"], "error",
            "only errors are carried back into the next pass, and being told is the fix",
        )
        self.assertIn("One.", flag["message"])

    def test_a_beat_whose_events_own_their_lines_is_clean(self):
        remarks: list[dict] = []
        normalize_beats_for_scene(
            "scene_001",
            {
                "beats": [
                    {
                        "id": "b1",
                        "order": 1,
                        "events": [{"id": "e1", "dialogue_block": [_line("cast_1", "One.")]}],
                    }
                ]
            },
            remarks,
        )
        self.assertEqual([r for r in remarks if r["code"] == "beat_dialogue_unassigned"], [])

    def test_supplied_scene_lines_that_reach_no_event_are_named(self):
        """Named, not counted — an agent can act on which lines it missed."""
        scene = {
            "id": "scene_001",
            "dialogue_block": [
                _line("cast_1", "Where were you?"),
                _line("cast_2", "Out."),
                _line("cast_1", "That is not an answer."),
            ],
        }
        beats = [
            _beat(
                {
                    "id": "b1",
                    "order": 1,
                    "events": [{"id": "e1", "dialogue_block": [_line("cast_1", "Where were you?")]}],
                }
            )
        ]
        missing = unplaced_from_scene(scene, beats, kind="beat")
        self.assertEqual(sorted(missing), ["out.", "that is not an answer."])

    def test_a_fully_placed_scene_reports_nothing_unplaced(self):
        scene = {"id": "scene_001", "dialogue_block": [_line("cast_1", "One.")]}
        beats = [
            _beat({"id": "b1", "order": 1, "events": [{"id": "e1", "dialogue_block": [_line("cast_1", "One.")]}]})
        ]
        self.assertEqual(unplaced_from_scene(scene, beats, kind="beat"), [])

    def test_the_panel_side_uses_the_same_check(self):
        scene = {"id": "scene_001", "dialogue_block": [_line("cast_1", "A."), _line("cast_1", "B.")]}
        pages = [{"panels": [{"dialogue": [_line("cast_1", "A.")]}, {"image": "silent"}]}]
        self.assertEqual(unplaced_from_scene(scene, pages, kind="panel"), ["b."])

    def test_a_reworded_line_counts_as_unplaced(self):
        """The prompts require the full spoken text, so a paraphrase is a loss."""
        scene = {"id": "scene_001", "dialogue_block": [_line("cast_1", "It is pulling under the third piling.")]}
        beats = [
            _beat({"id": "b1", "order": 1, "events": [{"id": "e1", "dialogue_block": [_line("cast_1", "It's pulling.")]}]})
        ]
        self.assertEqual(len(unplaced_from_scene(scene, beats, kind="beat")), 1)

    def test_the_shipped_beat_example_places_dialogue_on_events_only(self):
        """The example is a shape contract — the agent copies what it is shown.

        It previously carried the same line on the beat and on the event, which
        is the shape that produced the unassigned rollups in the first place.
        """
        import json

        doc = json.loads((ROOT / "schemas" / "beat_graph_example.json").read_text(encoding="utf-8"))
        for beat in doc.get("beats") or []:
            self.assertEqual(
                beat.get("dialogue_block") or [], [],
                "the example must not teach authoring dialogue at beat level",
            )
            self.assertTrue(
                any((e.get("dialogue_block") or []) for e in beat.get("events") or []),
                "and it must still demonstrate a line on the event that speaks it",
            )


class SpanNormalisationTests(unittest.TestCase):
    """Two phases pointing at one line may resolve different text.

    Measured on a live short film: the scene phase edges the whole source line
    and picks up the speaker tag — `KIRYA:  "I told you..."` — while the beat
    phase points at the speech alone. Both correct, both the same line, and
    compared literally they were two: 28% of a correctly-routed piece read as
    lost. Normalising the presentation lifted the match from 72% to 87% on that
    run, and the shortfall from 108 keys to 52.
    """

    def test_a_speaker_tag_does_not_make_two_lines_out_of_one(self):
        self.assertEqual(
            line_key({"speaker_id": "cast_1", "line": 'KIRYA:  “I told you.”'}),
            line_key({"speaker_id": "cast_1", "line": "I told you."}),
        )

    def test_a_multi_word_tag_is_handled(self):
        self.assertEqual(
            normalize_line_text('ELDERLY DANCER:  “After you learn the first one!”'),
            "after you learn the first one!",
        )

    def test_prose_is_never_mistaken_for_a_tag(self):
        """A sentence with a lowercase letter early is not a speaker tag."""
        self.assertEqual(
            normalize_line_text("She said: it was over."), "she said: it was over."
        )

    def test_normalisation_is_not_a_fuzzy_match(self):
        """Nothing inside the speech is touched, so a reword is still a reword."""
        self.assertNotEqual(
            line_key({"speaker_id": "cast_1", "line": "It is pulling under the third piling."}),
            line_key({"speaker_id": "cast_1", "line": "It's pulling."}),
        )

    def test_a_line_that_is_only_a_speaker_tag_falls_back_to_coordinates(self):
        """Stripping to nothing must not silently uncount the line."""
        key = line_key(
            {"speaker_id": "cast_1", "line": "KIRYA:", "excerpt": {"in": [3, 0], "out": [3, 9]}}
        )
        self.assertIsNotNone(key)
        self.assertIn("@", key)


class CoverageArithmeticTests(unittest.TestCase):
    def test_identity_is_speaker_plus_normalised_text(self):
        self.assertEqual(
            line_key({"speaker_id": "cast_1", "line": "Two   words"}),
            line_key({"speaker_id": "cast_1", "line": "two words"}),
        )
        self.assertNotEqual(
            line_key({"speaker_id": "cast_1", "line": "Hello"}),
            line_key({"speaker_id": "cast_2", "line": "Hello"}),
            "the same words from two mouths are two lines",
        )
        self.assertIsNone(line_key({"speaker_id": "cast_1", "line": "  "}))
        self.assertIsNone(line_key("not a dict"))

    def test_the_rollup_is_not_counted_beside_the_events_it_summarises(self):
        """Counting both would double every line and report 100% duplication."""
        by_scene = {
            "scene_001": {
                "beats": [
                    {
                        "id": "b1",
                        "dialogue_block": [_line("cast_1", "One.")],
                        "events": [{"id": "e1", "dialogue_block": [_line("cast_1", "One.")]}],
                    }
                ]
            }
        }
        self.assertEqual(sum(beat_lines(by_scene).values()), 1)

    def test_a_partial_placement_is_a_drop_of_the_difference(self):
        report = coverage_report(
            by_scene={
                "scene_001": {
                    "beats": [
                        {
                            "id": "b1",
                            "events": [
                                {"id": "e1", "dialogue_block": [_line("cast_1", "No."), _line("cast_1", "No.")]}
                            ],
                        }
                    ]
                }
            },
            frames=[{"dialogue_block": [_line("cast_1", "No.")]}],
        )
        flag = next(f for f in coverage_flags(report) if f["code"] == "dialogue_dropped")
        self.assertEqual(flag["severity"], "error")
        self.assertIn("1 of 2", flag["message"])

    def test_over_placement_is_reported_too(self):
        report = coverage_report(
            by_scene={
                "scene_001": {
                    "beats": [{"id": "b1", "events": [{"id": "e1", "dialogue_block": [_line("cast_1", "Six years.")]}]}]
                }
            },
            frames=[
                {"dialogue_block": [_line("cast_1", "Six years.")]},
                {"dialogue_block": [_line("cast_1", "Six years.")]},
            ],
        )
        flag = next(f for f in coverage_flags(report) if f["code"] == "dialogue_over_placed")
        self.assertEqual(flag["severity"], "warning")

    def test_scene_authored_lines_are_counted_across_both_shapes(self):
        self.assertEqual(
            sum(scene_lines([{"dialogue_block": [_line("cast_1", "A.")]}]).values()), 1
        )
        self.assertEqual(sum(scene_lines([{"dialogue": [_line("cast_1", "A.")]}]).values()), 1)
        # units carry lines too, now that a scene may declare its own moments
        self.assertEqual(
            sum(scene_lines([{"units": [{"dialogue": [_line("cast_1", "A.")]}]}]).values()), 1
        )

    def test_panel_lines_separates_lettered_from_stranded(self):
        on_panels, above = panel_lines(
            [{"dialogue": [_line("cast_1", "stranded")], "panels": [{"dialogue": [_line("cast_1", "lettered")]}]}]
        )
        self.assertEqual(sum(on_panels.values()), 1)
        self.assertEqual(sum(above.values()), 1)

    def test_a_silent_piece_reports_nothing(self):
        report = coverage_report(by_scene={}, frames=[])
        self.assertEqual(coverage_flags(report), [])


if __name__ == "__main__":
    unittest.main()
