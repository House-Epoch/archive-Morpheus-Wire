"""Page geometry — the arithmetic a printed issue is read against.

Page 1 is seen alone; after that pages arrive in spreads and a turn happens only
after a recto. That decides whether a reveal is withheld or seen beside its own
setup.

The pagination *pass* this file used to cover is gone: it numbered pages after
the beats existed, so it could only report that a turn had landed on the wrong
side. Pages are authored with their own numbers now, so the call knows the side
while it composes — see `tests/test_pages.py`.
"""

import unittest

from storyatom.graph.layout import FLAT_RUN, flat_runs, page_side, spread_of
from storyatom.policy import resolve_policy


class PageGeometryTests(unittest.TestCase):
    def test_odd_pages_are_rectos(self):
        self.assertEqual([page_side(p) for p in (1, 2, 3, 4)], ["recto", "verso", "recto", "verso"])

    def test_page_one_is_seen_alone(self):
        self.assertIsNone(spread_of(1))

    def test_spreads_pair_verso_with_the_recto_after_it(self):
        self.assertEqual(spread_of(2), (2, 3))
        self.assertEqual(spread_of(3), (2, 3))
        self.assertEqual(spread_of(4), (4, 5))


class FlatRunTests(unittest.TestCase):
    """A run of identical pages reads as a storyboard, not a comic."""

    def test_a_run_of_identical_pages_is_found(self):
        self.assertEqual(
            flat_runs([3, 3, 3, 3, 5]),
            [{"from_page": 1, "to_page": 4, "panels": 3}],
        )

    def test_two_pages_at_one_count_is_a_repeat_not_a_grid(self):
        self.assertEqual(flat_runs([3, 3, 5, 2]), [])

    def test_the_threshold_is_three(self):
        self.assertEqual(FLAT_RUN, 3)
        self.assertTrue(flat_runs([4, 4, 4]))

    def test_runs_are_read_across_sequence_boundaries(self):
        """The reader does not see sequence boundaries, only consecutive pages."""
        self.assertTrue(flat_runs([4, 4, 4, 2]))

    def test_an_empty_issue_has_no_runs(self):
        self.assertEqual(flat_runs([]), [])


class ComicPipelineShapeTests(unittest.TestCase):
    def test_comic_authors_pages_rather_than_paginating_afterwards(self):
        plan = resolve_policy("balanced", "comic").scope.phase_plan
        self.assertIn("scenes", plan)
        self.assertIn("pages", plan)
        self.assertNotIn("layout", plan)
        self.assertNotIn("beats", plan)
        self.assertNotIn("frames", plan)


if __name__ == "__main__":
    unittest.main()
