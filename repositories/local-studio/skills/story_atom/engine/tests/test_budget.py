"""The budget derivation is arithmetic, so it is tested as arithmetic.

Nothing here mocks anything or reaches a store. If one of these fails, a number
a person was shown was wrong, which is the only way this module can fail.
"""

from __future__ import annotations

import unittest

from storyatom.budget import (
    BEAT_SHARE,
    EMPHASIS_SHARE,
    EVENTS_PER_STORY_EVENT,
    Budget,
    derive,
)


class TheChain(unittest.TestCase):
    def test_the_frames_land_on_the_budget(self) -> None:
        """The whole promise: three quarters in beats, a third earning a second."""
        for f in (60, 100, 150, 200, 300, 400, 600, 800, 1200):
            with self.subTest(frame_budget=f):
                b = derive(f)
                self.assertLessEqual(abs(b.frames_expected - f), 2, f"budget {f}")

    def test_the_authors_case(self) -> None:
        """150 frames -> 112 beats, ~28 story events, ~150 frames."""
        b = derive(150)
        self.assertEqual(b.beats_total, 112)
        self.assertEqual(b.story_events, 28)
        self.assertAlmostEqual(b.frames_expected, 150, delta=2)

    def test_it_predicts_what_the_story_flow_grain_actually_produced(self) -> None:
        """Three live runs of the new chrono grain made 22, 27 and 18 events.

        A 150-frame budget derives 28. Chrono is not capped to that figure — the
        motion of a story is what it is — but if the arithmetic and the observed
        grain disagreed wildly, one of them would be wrong.
        """
        self.assertLessEqual(abs(derive(150).story_events - 22), 12)

    def test_it_reproduces_the_live_runs_beat_count(self) -> None:
        """19 scenes at a 150-frame budget gives ~6 beats each, ~114 total.

        The live run made 19 scenes and 107 beats without any budget at all, so
        the constants describe what the system already does rather than
        imposing a shape on it.
        """
        b = derive(150)
        self.assertAlmostEqual(b.beats_per_scene(19), 6.0, delta=0.5)
        self.assertAlmostEqual(b.beats_total, 107, delta=10)

    def test_beats_are_three_quarters_and_events_are_a_quarter_of_those(self) -> None:
        for f in (200, 400, 800):
            with self.subTest(frame_budget=f):
                b = derive(f)
                self.assertAlmostEqual(b.beats_total / f, BEAT_SHARE, delta=0.01)
                self.assertAlmostEqual(
                    b.beats_total / b.story_events, EVENTS_PER_STORY_EVENT, delta=0.1
                )


class ThePerSceneAllowance(unittest.TestCase):
    def test_it_divides_by_the_scenes_that_were_actually_made(self) -> None:
        b = derive(400)
        self.assertAlmostEqual(b.beats_per_scene(10), 30.0, delta=0.5)
        self.assertAlmostEqual(b.beats_per_scene(4), 75.0, delta=0.5)

    def test_no_scenes_is_no_allowance_not_a_crash(self) -> None:
        """Wave 5 can be reached with wave 4 having produced nothing."""
        for scenes in (0, -1):
            with self.subTest(scenes=scenes):
                self.assertEqual(derive(400).beats_per_scene(scenes), 0.0)
        self.assertEqual(derive(0).beats_per_scene(10), 0.0)

    def test_more_scenes_means_fewer_beats_each(self) -> None:
        b = derive(400)
        last = b.beats_per_scene(1)
        for s in range(2, 60):
            now = b.beats_per_scene(s)
            self.assertLess(now, last, f"{s} scenes")
            last = now


class TheEdges(unittest.TestCase):
    def test_no_budget_is_all_zeroes(self) -> None:
        for f in (0, -1, -400):
            with self.subTest(frame_budget=f):
                b = derive(f)
                self.assertEqual(
                    (b.beats_total, b.story_events, b.frames_expected), (0, 0, 0)
                )
                self.assertEqual(b.rows_per_beat(1503), 0.0)

    def test_a_tiny_budget_still_yields_a_piece(self) -> None:
        for f in (1, 2, 3, 4, 5):
            with self.subTest(frame_budget=f):
                b = derive(f)
                self.assertGreaterEqual(b.beats_total, 1)
                self.assertGreaterEqual(b.story_events, 1)

    def test_it_is_monotonic(self) -> None:
        """A larger budget never buys less of anything. Property, not sample."""
        last = derive(1)
        for f in range(2, 2001):
            b = derive(f)
            self.assertGreaterEqual(b.beats_total, last.beats_total, f"beats at {f}")
            self.assertGreaterEqual(b.story_events, last.story_events, f"events at {f}")
            last = b

    def test_nonsense_constants_refuse(self) -> None:
        with self.assertRaises(ValueError):
            derive(400, beat_share=0)
        with self.assertRaises(ValueError):
            derive(400, beat_share=1.5)
        with self.assertRaises(ValueError):
            derive(400, emphasis_share=-0.5)
        with self.assertRaises(ValueError):
            derive(400, events_per_story_event=0)


class TheConstants(unittest.TestCase):
    def test_they_are_what_the_author_specified(self) -> None:
        """Pinned so a change is a deliberate edit with a test to update."""
        self.assertEqual(BEAT_SHARE, 0.75)
        self.assertAlmostEqual(EMPHASIS_SHARE, 1 / 3)
        self.assertEqual(EVENTS_PER_STORY_EVENT, 4)

    def test_the_two_shares_are_the_same_fact_from_both_ends(self) -> None:
        """3/4 in beats and 1/3 of those earning a second returns the budget."""
        self.assertAlmostEqual(BEAT_SHARE * (1 + EMPHASIS_SHARE), 1.0, places=6)

    def test_it_is_frozen(self) -> None:
        with self.assertRaises(Exception):
            derive(400).beats_total = 5  # type: ignore[misc]

    def test_as_dict_states_the_constants_it_used(self) -> None:
        d = derive(150).as_dict()
        self.assertEqual(d["frame_budget"], 150)
        self.assertEqual(d["beats_total"], 112)
        self.assertEqual(d["story_events"], 28)
        self.assertEqual(d["events_per_story_event"], EVENTS_PER_STORY_EVENT)
        self.assertIsInstance(derive(150), Budget)


if __name__ == "__main__":
    unittest.main()
